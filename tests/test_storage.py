from __future__ import annotations

import sqlite3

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
