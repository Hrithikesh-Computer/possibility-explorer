from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


class HistoryStore:
    """SQLite history with browser-session isolation and per-session request quotas."""

    def __init__(self, db_path: str = "data/explorations.db"):
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS explorations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    owner_id TEXT NOT NULL DEFAULT 'legacy',
                    problem TEXT NOT NULL,
                    context TEXT NOT NULL,
                    model TEXT NOT NULL,
                    result_json TEXT NOT NULL
                )
                """
            )
            columns = {
                row[1] for row in connection.execute("PRAGMA table_info(explorations)")
            }
            if "owner_id" not in columns:
                connection.execute(
                    "ALTER TABLE explorations ADD COLUMN owner_id TEXT NOT NULL DEFAULT 'legacy'"
                )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_explorations_owner_id_id "
                "ON explorations(owner_id, id DESC)"
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS usage_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    owner_id TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_usage_owner_created "
                "ON usage_events(owner_id, created_at)"
            )

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path, timeout=10)
        connection.execute("PRAGMA busy_timeout = 10000")
        return connection

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        """Commit successful work, roll back failures, and always close the handle."""
        connection = self._connect()
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def save(
        self,
        owner_id: str,
        problem: str,
        context: str,
        model: str,
        result: dict[str, Any],
    ) -> int:
        if not owner_id:
            raise ValueError("A session owner is required.")
        with self._connection() as connection:
            cursor = connection.execute(
                """
                INSERT INTO explorations
                    (created_at, owner_id, problem, context, model, result_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    owner_id,
                    problem,
                    context,
                    model,
                    json.dumps(result, ensure_ascii=False),
                ),
            )
            return int(cursor.lastrowid)

    def list_recent(self, owner_id: str, limit: int = 30) -> list[dict[str, Any]]:
        if not owner_id:
            raise ValueError("A session owner is required.")
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT id, created_at, problem, context, model, result_json
                FROM explorations
                WHERE owner_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (owner_id, max(1, min(limit, 100))),
            ).fetchall()
        return [
            {
                "id": row[0],
                "created_at": row[1],
                "problem": row[2],
                "context": row[3],
                "model": row[4],
                "result": json.loads(row[5]),
            }
            for row in rows
        ]

    def consume_quota(
        self,
        owner_id: str,
        limit: int = 5,
        window_seconds: int = 3600,
    ) -> bool:
        """Atomically reserve one model-backed exploration in a rolling time window."""
        if not owner_id:
            raise ValueError("A session owner is required.")
        bounded_limit = max(1, min(int(limit), 100))
        bounded_window = max(60, min(int(window_seconds), 86400))
        now = datetime.now(timezone.utc)
        cutoff = (now - timedelta(seconds=bounded_window)).isoformat(timespec="seconds")
        retention_cutoff = (now - timedelta(days=1)).isoformat(timespec="seconds")
        created_at = now.isoformat(timespec="seconds")
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            # Keep enough history for the largest supported quota window while
            # preventing this operational table from growing forever.
            connection.execute(
                "DELETE FROM usage_events WHERE created_at < ?",
                (retention_cutoff,),
            )
            count = connection.execute(
                """
                SELECT COUNT(*) FROM usage_events
                WHERE owner_id = ? AND created_at >= ?
                """,
                (owner_id, cutoff),
            ).fetchone()[0]
            if count >= bounded_limit:
                return False
            connection.execute(
                "INSERT INTO usage_events (owner_id, created_at) VALUES (?, ?)",
                (owner_id, created_at),
            )
            return True
