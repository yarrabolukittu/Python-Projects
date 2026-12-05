import json
import os
import re
import sqlite3
from typing import Any, Iterable, List, Optional, Tuple

from app_paths import app_data_path


class MemoryManager:
    """Persistent in-memory storage for user facts and preferences."""

    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or str(app_data_path("memory.db"))
        os.makedirs(os.path.dirname(self.db_path) or ".", exist_ok=True)
        self._init_db()

    def _connect(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        try:
            with self._connect() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS memories (
                        key TEXT PRIMARY KEY,
                        value TEXT NOT NULL,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                conn.commit()
            print("[MEMORY] Database ready")
        except Exception as exc:  # pragma: no cover - safety for runtime
            print(f"[MEMORY ERROR] {exc}")

    def _serialize(self, value: Any) -> str:
        return json.dumps(value, ensure_ascii=False)

    def _deserialize(self, value: str) -> Any:
        try:
            return json.loads(value)
        except (TypeError, ValueError):
            return value

    def save_memory(self, key: str, value: Any) -> bool:
        if not key or not str(key).strip():
            return False
        try:
            print("[MEMORY] Saving memory")
            with self._connect() as conn:
                conn.execute(
                    "INSERT INTO memories(key, value) VALUES(?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (str(key).strip(), self._serialize(value)),
                )
                conn.commit()
            print("[MEMORY] Memory saved successfully")
            return True
        except Exception as exc:
            print(f"[MEMORY ERROR] {exc}")
            return False

    def get_memory(self, key: str) -> Any:
        if not key:
            return None
        try:
            with self._connect() as conn:
                row = conn.execute("SELECT value FROM memories WHERE key = ?", (str(key).strip(),)).fetchone()
            if row is None:
                return None
            print("[MEMORY] Memory retrieved")
            return self._deserialize(row["value"])
        except Exception as exc:
            print(f"[MEMORY ERROR] {exc}")
            return None

    def search_memory(self, query: str) -> List[Tuple[str, Any]]:
        query_text = str(query or "").strip().lower()
        if not query_text:
            return []
        try:
            print("[MEMORY] Searching memory")
            with self._connect() as conn:
                rows = conn.execute("SELECT key, value FROM memories").fetchall()
        except Exception as exc:
            print(f"[MEMORY ERROR] {exc}")
            return []

        tokens = set(re.findall(r"[a-z0-9]+", query_text))
        matches: List[Tuple[str, Any]] = []
        for row in rows:
            key = row["key"]
            value = self._deserialize(row["value"])
            haystack = f"{key} {json.dumps(value, ensure_ascii=False, default=str)}".lower()
            score = 0
            for token in tokens:
                if len(token) < 3:
                    continue
                if token in haystack:
                    score += 1
            if score:
                matches.append((key, value))
        return sorted(matches, key=lambda item: (-len(str(item[0]).split()), item[0]))

    def delete_memory(self, key: str) -> bool:
        if not key:
            return False
        try:
            with self._connect() as conn:
                conn.execute("DELETE FROM memories WHERE key = ?", (str(key).strip(),))
                conn.commit()
            print(f"[MEMORY] Deleted {key}")
            return True
        except Exception as exc:
            print(f"[MEMORY ERROR] {exc}")
            return False

    def clear_memory(self) -> bool:
        try:
            with self._connect() as conn:
                conn.execute("DELETE FROM memories")
                conn.commit()
            print("[MEMORY] Memory cleared")
            return True
        except Exception as exc:
            print(f"[MEMORY ERROR] {exc}")
            return False

    def get_all_memories(self) -> List[Tuple[str, Any]]:
        try:
            with self._connect() as conn:
                rows = conn.execute("SELECT key, value FROM memories ORDER BY key").fetchall()
            return [(row["key"], self._deserialize(row["value"])) for row in rows]
        except Exception as exc:
            print(f"[MEMORY ERROR] {exc}")
            return []

    def retrieve_relevant_memories(self, query: str, limit: int = 5) -> List[Tuple[str, Any]]:
        if not query:
            return []
        matches = self.search_memory(query)
        return matches[:limit]

    def save_formatted_fact(self, command: str) -> bool:
        text = str(command or "").strip()
        if not text:
            return False

        patterns = [
            (r"(?:remember that|remember this|save that|save this)\s+(.+)$", "memory"),
            (r"(?:my name is|i am called|call me|i am)\s+([a-zA-Z0-9 .'-]+)", "user_name"),
            (r"(?:i prefer|prefer|i like|i want)\s+(?:english|telugu)\s+(?:responses?|language)", "preferred_language"),
            (r"(?:i use|i work in|i work with)\s+(.+)", "user_workflow"),
            (r"(?:project is about|my project is|this project is)\s+(.+)", "project_info"),
            (r"(?:remember that|remember this|save that|save this)\s+(.+?)\s+(?:is|are)\s+my\s+daily\s+apps?\b", "daily_apps"),
            (r"(?:remember that|remember this|save that|save this)\s+(.+?)\s+(?:are|is)\s+my\s+apps?\b", "my_apps"),
        ]

        for pattern, key in patterns:
            match = re.search(pattern, text, flags=re.IGNORECASE)
            if match:
                value = match.group(1).strip()
                if key == "memory":
                    self.save_memory("explicit_memory", value)
                    return True
                if key == "user_name":
                    self.save_memory("user_name", value)
                    return True
                if key == "preferred_language":
                    lang = "en" if "english" in value.lower() else "te"
                    self.save_memory("preferred_language", lang)
                    return True
                if key == "user_workflow":
                    self.save_memory("user_workflow", value)
                    return True
                if key == "project_info":
                    self.save_memory("project_info", value)
                    return True
                if key in {"daily_apps", "my_apps"}:
                    parsed = self._extract_app_names(value)
                    if parsed:
                        self.save_memory(key, parsed)
                        return True
                self.save_memory(key, value)
                return True

        if re.search(r"\b(my name is|i am called|call me|i am)\b", text, flags=re.IGNORECASE):
            value = re.search(r"(?:my name is|i am called|call me|i am)\s+(.+)$", text, flags=re.IGNORECASE)
            if value:
                self.save_memory("user_name", value.group(1).strip())
                return True

        if "use vs code" in text.lower() or "i use vscode" in text.lower() or "vs code" in text.lower():
            self.save_memory("user_workflow", "Uses VS Code")
            return True

        return False

    def _extract_app_names(self, value: str) -> List[str]:
        parts = re.split(r",|\band\b", str(value).strip(), flags=re.IGNORECASE)
        cleaned = []
        seen = set()
        for part in parts:
            normalized = re.sub(r"[^a-zA-Z0-9\s]", "", part).strip().lower()
            if not normalized:
                continue
            normalized = normalized.replace("google ", "")
            normalized = normalized.replace("visual studio code", "vs code")
            normalized = normalized.replace("microsoft edge", "chrome")
            if normalized not in seen:
                cleaned.append(normalized)
                seen.add(normalized)
        return cleaned


memory_manager = MemoryManager()


def save_memory(key: str, value: Any) -> bool:
    return memory_manager.save_memory(key, value)


def get_memory(key: str) -> Any:
    return memory_manager.get_memory(key)


def search_memory(query: str) -> List[Tuple[str, Any]]:
    return memory_manager.search_memory(query)


def delete_memory(key: str) -> bool:
    return memory_manager.delete_memory(key)


def clear_memory() -> bool:
    return memory_manager.clear_memory()


def get_all_memories() -> List[Tuple[str, Any]]:
    return memory_manager.get_all_memories()


def build_memory_context(query: str, limit: int = 3) -> str:
    relevant = memory_manager.retrieve_relevant_memories(query, limit)
    if not relevant:
        return ""
    context_lines = []
    for key, value in relevant:
        if key in {"password", "api_key", "token", "auth_token", "financial_info"}:
            continue
        context_lines.append(f"Memory:{key} = {json.dumps(value, ensure_ascii=False, default=str)}")
    return "\n".join(context_lines)
