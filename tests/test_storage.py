from __future__ import annotations

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest

from storage import HistoryStore


def test_history_is_isolated_between_browser_sessions(tmp_path):
    store = HistoryStore(str(tmp_path / "history.db"))
    result = {"tree": [{"title": "private to session A"}]}

    store.save("session-a", "Problem A", "", "fake/model", result)
    store.save("session-b", "Problem B", "", "fake/model", {"tree": []})

    assert [item["problem"] for item in store.list_recent("session-a")] == ["Problem A"]
    assert [item["problem"] for item in store.list_recent("session-b")] == ["Problem B"]
    assert store.list_recent("session-c") == []


def test_quota_is_enforced_per_session_and_window(tmp_path):
    store = HistoryStore(str(tmp_path / "history.db"))

    assert store.consume_quota("session-a", limit=2)
    assert store.consume_quota("session-a", limit=2)
    assert not store.consume_quota("session-a", limit=2)
    assert store.consume_quota("session-b", limit=2)


def test_existing_database_is_migrated_without_exposing_legacy_rows(tmp_path):
    db_path = tmp_path / "legacy.db"
    with sqlite3.connect(db_path) as connection:
        connection.execute(
            """
            CREATE TABLE explorations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                problem TEXT NOT NULL,
                context TEXT NOT NULL,
                model TEXT NOT NULL,
                result_json TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            INSERT INTO explorations
                (created_at, problem, context, model, result_json)
            VALUES ('2026-01-01T00:00:00+00:00', 'Old record', '', 'old/model', '{}')
            """
        )

    store = HistoryStore(str(db_path))

    assert store.list_recent("new-session") == []
    with sqlite3.connect(db_path) as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(explorations)")}
    assert "owner_id" in columns


def test_history_requires_a_session_owner(tmp_path):
    store = HistoryStore(str(tmp_path / "history.db"))
    with pytest.raises(ValueError):
        store.list_recent("")


def test_quota_prunes_events_older_than_maximum_supported_window(tmp_path):
    db_path = tmp_path / "history.db"
    store = HistoryStore(str(db_path))
    now = datetime.now(timezone.utc)
    old = (now - timedelta(days=2)).isoformat(timespec="seconds")
    recent = (now - timedelta(minutes=30)).isoformat(timespec="seconds")

    with sqlite3.connect(db_path) as connection:
        connection.execute(
            "INSERT INTO usage_events (owner_id, created_at) VALUES (?, ?)",
            ("session-a", old),
        )
        connection.execute(
            "INSERT INTO usage_events (owner_id, created_at) VALUES (?, ?)",
            ("session-a", recent),
        )

    assert store.consume_quota("session-a", limit=3)

    with sqlite3.connect(db_path) as connection:
        timestamps = [
            row[0]
            for row in connection.execute(
                "SELECT created_at FROM usage_events WHERE owner_id = ? ORDER BY created_at",
                ("session-a",),
            )
        ]

    assert old not in timestamps
    assert recent in timestamps
    assert len(timestamps) == 2


def test_concurrent_quota_reservations_never_exceed_limit(tmp_path):
    store = HistoryStore(str(tmp_path / "history.db"))

    def reserve() -> bool:
        return store.consume_quota("shared-session", limit=3)

    with ThreadPoolExecutor(max_workers=8) as executor:
        outcomes = list(executor.map(lambda _: reserve(), range(8)))

    assert sum(outcomes) == 3


def test_store_methods_close_each_sqlite_connection(tmp_path, monkeypatch):
    store = HistoryStore(str(tmp_path / "history.db"))
    opened = []

    class TrackingConnection(sqlite3.Connection):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.was_closed = False

        def close(self):
            self.was_closed = True
            super().close()

    def tracked_connect():
        connection = sqlite3.connect(
            store.db_path,
            timeout=10,
            factory=TrackingConnection,
        )
        connection.execute("PRAGMA busy_timeout = 10000")
        opened.append(connection)
        return connection

    monkeypatch.setattr(store, "_connect", tracked_connect)

    store.save("session-a", "A", "", "fake/model", {})
    store.list_recent("session-a")
    store.consume_quota("session-a")

    assert len(opened) == 3
    assert all(connection.was_closed for connection in opened)


def test_oidc_subject_is_hashed_to_a_stable_document_key():
    from cloud_storage import stable_owner_id

    first = stable_owner_id("provider-subject-123")
    second = stable_owner_id("provider-subject-123")

    assert first == second
    assert len(first) == 64
    assert "provider-subject-123" not in first


def test_oidc_subject_must_not_be_empty():
    from cloud_storage import stable_owner_id

    with pytest.raises(ValueError):
        stable_owner_id("")
