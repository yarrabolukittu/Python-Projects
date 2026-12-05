import json
import os
import sqlite3
from typing import Any, Dict, List, Optional

from app_paths import app_data_path


class ShortcutManager:
    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or str(app_data_path("shortcuts.db"))
        os.makedirs(os.path.dirname(self.db_path) or ".", exist_ok=True)
        self._init_db()
        self._ensure_default_shortcuts()

    def _connect(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS shortcuts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    actions TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            conn.commit()

    def _normalize_name(self, name: str) -> str:
        if not name:
            return ""
        cleaned = name.strip()
        if not cleaned:
            return ""
        return cleaned

    def create_shortcut(self, name: str, actions: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        normalized = self._normalize_name(name)
        if not normalized:
            return None
        payload = json.dumps(actions, ensure_ascii=False)
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO shortcuts(name, actions) VALUES(?, ?) ON CONFLICT(name) DO UPDATE SET actions = excluded.actions, updated_at = CURRENT_TIMESTAMP",
                (normalized, payload),
            )
            conn.commit()
        return self.get_shortcut(normalized)

    def update_shortcut(self, name: str, actions: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        return self.create_shortcut(name, actions)

    def get_shortcut(self, name: str) -> Optional[Dict[str, Any]]:
        normalized = self._normalize_name(name)
        if not normalized:
            return None
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM shortcuts WHERE LOWER(name) = LOWER(?)", (normalized,)).fetchone()
        if row is None:
            return None
        return {"id": row["id"], "name": row["name"], "actions": json.loads(row["actions"]), "created_at": row["created_at"], "updated_at": row["updated_at"]}

    def list_shortcuts(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM shortcuts ORDER BY name ASC").fetchall()
        return [{"id": row["id"], "name": row["name"], "actions": json.loads(row["actions"])} for row in rows]

    def delete_shortcut(self, name: str) -> bool:
        normalized = self._normalize_name(name)
        if not normalized:
            return False
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM shortcuts WHERE LOWER(name) = LOWER(?)", (normalized,))
            conn.commit()
        return cursor.rowcount > 0

    def _ensure_default_shortcuts(self):
        if self.list_shortcuts():
            return
        self.create_shortcut(
            "Study",
            [
                {"type": "OPEN_APP", "target": "VS Code"},
                {"type": "OPEN_URL", "target": "https://www.youtube.com/results?search_query=Python%20DSA"},
                {"type": "START_TIMER", "target": "45"},
            ],
        )
        self.create_shortcut(
            "Relax",
            [
                {"type": "OPEN_URL", "target": "https://www.youtube.com/results?search_query=Telugu%20relaxing%20music"},
                {"type": "SPEAK", "target": "Relaxation mode started with Telugu music."},
            ],
        )

    def execute_shortcut(self, name: str, executor=None) -> bool:
        shortcut = self.get_shortcut(name)
        if shortcut is None:
            return False
        actions = shortcut.get("actions") or []
        if not actions:
            return False
        if executor is None:
            return True
        return executor.execute_actions(actions)


shortcut_manager = ShortcutManager()
