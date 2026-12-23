from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class HistoryStore:
    def __init__(self, db_path: str = "data/explorations.db"):
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS explorations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    problem TEXT NOT NULL,
                    context TEXT NOT NULL,
                    model TEXT NOT NULL,
                    result_json TEXT NOT NULL
                )
            """)

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

    def save(self, problem: str, context: str, model: str, result: dict[str, Any]) -> int:
        with self._connect() as connection:
            cursor = connection.execute(
                "INSERT INTO explorations (created_at, problem, context, model, result_json) VALUES (?, ?, ?, ?, ?)",
                (datetime.now(timezone.utc).isoformat(timespec="seconds"), problem, context, model,
                 json.dumps(result, ensure_ascii=False)))
            return int(cursor.lastrowid)

    def list_recent(self, limit: int = 30) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT id, created_at, problem, context, model, result_json FROM explorations ORDER BY id DESC LIMIT ?",
                (max(1, min(limit, 100)),)).fetchall()
        return [{"id": row[0], "created_at": row[1], "problem": row[2], "context": row[3],
                 "model": row[4], "result": json.loads(row[5])} for row in rows]
