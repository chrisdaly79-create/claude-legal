"""Persistent memory: SQLite-backed, category-separated, provenance-stamped."""
from __future__ import annotations

import json
import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

_SCHEMA = """
CREATE TABLE IF NOT EXISTS memory_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category TEXT NOT NULL,           -- preference | project_fact | task | lesson | tool_capability |
                                       -- failed_approach | successful_approach | entity
    key TEXT,
    value TEXT NOT NULL,
    metadata TEXT NOT NULL DEFAULT '{}',
    created_at REAL NOT NULL,
    provenance TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_memory_category ON memory_items(category);
"""

_CATEGORIES = {
    "preference", "project_fact", "task", "lesson", "tool_capability",
    "failed_approach", "successful_approach", "entity",
}


@dataclass
class MemoryItem:
    id: int
    category: str
    key: str
    value: str
    metadata: dict
    created_at: float
    provenance: str

    @property
    def text(self) -> str:
        return f"{self.key}: {self.value}" if self.key else self.value


class MemoryStore:
    def __init__(self, db_path: str):
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(db_path)
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def remember(
        self, category: str, value: str, *, key: str = "", metadata: Optional[dict] = None, provenance: str = ""
    ) -> int:
        if category not in _CATEGORIES:
            raise ValueError(f"unknown memory category: {category!r} (expected one of {sorted(_CATEGORIES)})")
        cur = self._conn.execute(
            "INSERT INTO memory_items (category, key, value, metadata, created_at, provenance) VALUES (?, ?, ?, ?, ?, ?)",
            (category, key, value, json.dumps(metadata or {}), time.time(), provenance),
        )
        self._conn.commit()
        return cur.lastrowid

    def forget(self, item_id: int) -> bool:
        cur = self._conn.execute("DELETE FROM memory_items WHERE id = ?", (item_id,))
        self._conn.commit()
        return cur.rowcount > 0

    def all(self, category: Optional[str] = None) -> list[MemoryItem]:
        if category:
            rows = self._conn.execute(
                "SELECT id, category, key, value, metadata, created_at, provenance FROM memory_items WHERE category = ? ORDER BY created_at DESC",
                (category,),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT id, category, key, value, metadata, created_at, provenance FROM memory_items ORDER BY created_at DESC"
            ).fetchall()
        return [
            MemoryItem(id=r[0], category=r[1], key=r[2] or "", value=r[3], metadata=json.loads(r[4]), created_at=r[5], provenance=r[6])
            for r in rows
        ]

    def count(self) -> int:
        return self._conn.execute("SELECT COUNT(*) FROM memory_items").fetchone()[0]

    # ── Failure-memory convenience API ──────────────────────────────────
    def record_failure(self, strategy_name: str, reason_selected: str, error: str, root_cause: str = "", correction: str = "") -> int:
        return self.remember(
            "failed_approach",
            value=json.dumps({
                "strategy": strategy_name, "reason_selected": reason_selected,
                "error": error, "root_cause": root_cause, "correction": correction,
            }),
            key=strategy_name,
            provenance="executor",
        )

    def record_success(self, strategy_name: str, summary: str) -> int:
        return self.remember("successful_approach", value=summary, key=strategy_name, provenance="executor")

    def past_failures_for(self, strategy_name: str) -> list[MemoryItem]:
        return [m for m in self.all("failed_approach") if m.key == strategy_name]
