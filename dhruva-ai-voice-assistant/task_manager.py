import os
import re
import sqlite3
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from app_paths import app_data_path


class TaskManager:
    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or str(app_data_path("tasks.db"))
        os.makedirs(os.path.dirname(self.db_path) or ".", exist_ok=True)
        self._init_db()

    def _connect(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    due_date TEXT,
                    due_time TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    status TEXT NOT NULL DEFAULT 'pending',
                    recurring TEXT DEFAULT 'none'
                )
                """
            )
            conn.commit()

    def _parse_time_string(self, time_text: str) -> Optional[str]:
        if not time_text:
            return None
        match = re.search(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", time_text.strip().lower())
        if not match:
            return None
        hour = int(match.group(1))
        minute = int(match.group(2) or 0)
        meridiem = match.group(3)
        if meridiem:
            if meridiem == "pm" and hour < 12:
                hour += 12
            if meridiem == "am" and hour == 12:
                hour = 0
        if hour > 23 or minute > 59:
            return None
        return f"{hour:02d}:{minute:02d}"

    def parse_due_date(self, text: str) -> Tuple[Optional[str], Optional[str]]:
        value = (text or "").strip()
        if not value:
            return None, None
        lowered = value.lower()
        now = datetime.now()
        if "in " in lowered and "minute" in lowered:
            match = re.search(r"in\s+(\d+)\s*minute", lowered)
            if match:
                delta = timedelta(minutes=int(match.group(1)))
                due = now + delta
                return due.date().isoformat(), due.strftime("%H:%M")
        if "tomorrow" in lowered:
            due = now + timedelta(days=1)
            time_text = self._parse_time_string(value)
            if time_text:
                return due.date().isoformat(), time_text
            return due.date().isoformat(), "09:00"
        if "today" in lowered:
            time_text = self._parse_time_string(value)
            if time_text:
                return now.date().isoformat(), time_text
            return now.date().isoformat(), "09:00"
        if "friday" in lowered:
            due = now
            days_ahead = (4 - due.weekday()) % 7
            if days_ahead == 0:
                days_ahead = 7
            due += timedelta(days=days_ahead)
            time_text = self._parse_time_string(value)
            if time_text:
                return due.date().isoformat(), time_text
            return due.date().isoformat(), "09:00"
        if "monday" in lowered or "tuesday" in lowered or "wednesday" in lowered or "thursday" in lowered or "saturday" in lowered or "sunday" in lowered:
            days = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
            day_name = next((name for name in days if name in lowered), None)
            if day_name:
                due = now
                target_index = days.index(day_name)
                days_ahead = (target_index - now.weekday()) % 7
                if days_ahead == 0:
                    days_ahead = 7
                due = due + timedelta(days=days_ahead)
                time_text = self._parse_time_string(value)
                if time_text:
                    return due.date().isoformat(), time_text
                return due.date().isoformat(), "09:00"
        time_text = self._parse_time_string(value)
        if time_text:
            return now.date().isoformat(), time_text
        return None, None

    def add_task(self, title: str, description: str = "", due_date: Optional[str] = None, due_time: Optional[str] = None):
        cleaned = (title or "").strip()
        if not cleaned:
            return None
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO tasks(title, description, due_date, due_time, status) VALUES(?, ?, ?, ?, 'pending')",
                (cleaned, description or "", due_date, due_time),
            )
            row = conn.execute(
                "SELECT * FROM tasks WHERE title = ? ORDER BY id DESC LIMIT 1",
                (cleaned,),
            ).fetchone()
            if row is None:
                return None
            return dict(row)

    def add_task_from_text(self, command: str) -> Optional[Dict[str, Any]]:
        text = (command or "").strip()
        if not text:
            return None
        title = text
        for prefix in ("add task:", "add ", "create task:", "task "):
            if text.lower().startswith(prefix):
                title = text[len(prefix):].strip()
                break
        for prefix in ("remind me to ", "remind me "):
            if text.lower().startswith(prefix):
                title = text[len(prefix):].strip()
                break
        due_date, due_time = self.parse_due_date(text)
        if title.lower().startswith("add "):
            title = title[4:].strip()
        return self.add_task(title, due_date=due_date, due_time=due_time)

    def get_task(self, task_id: int) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if row is None:
            return None
        return dict(row)

    def list_tasks(self, status: Optional[str] = None, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        query = "SELECT * FROM tasks"
        params: List[Any] = []
        if status:
            query += " WHERE status = ?"
            params.append(status)
        query += " ORDER BY created_at DESC"
        if limit:
            query += " LIMIT ?"
            params.append(int(limit))
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [dict(row) for row in rows]

    def complete_task(self, task_id: int) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            conn.execute("UPDATE tasks SET status = 'completed' WHERE id = ?", (task_id,))
            conn.commit()
        return self.get_task(task_id)

    def delete_task(self, task_id: int) -> bool:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
            conn.commit()
        return cursor.rowcount > 0

    def delete_completed_tasks(self) -> int:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM tasks WHERE status = 'completed'")
            conn.commit()
        return cursor.rowcount

    def find_task(self, title_query: str) -> Optional[Dict[str, Any]]:
        needle = (title_query or "").strip().lower()
        if not needle:
            return None
        for task in self.list_tasks(status=None):
            if needle in task["title"].lower() or needle in (task["description"] or "").lower():
                return task
        return None

    def complete_task_by_title(self, title: str) -> Optional[Dict[str, Any]]:
        task = self.find_task(title)
        if task is None:
            return None
        return self.complete_task(task["id"])

    def today_tasks(self) -> List[Dict[str, Any]]:
        today = datetime.now().date().isoformat()
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM tasks WHERE status = 'pending' AND (due_date = ? OR due_date IS NULL) ORDER BY created_at DESC",
                (today,),
            ).fetchall()
        return [dict(row) for row in rows]

    def pending_tasks(self) -> List[Dict[str, Any]]:
        return self.list_tasks(status="pending")

    def clear_all(self) -> bool:
        with self._connect() as conn:
            conn.execute("DELETE FROM tasks")
            conn.commit()
        return True


task_manager = TaskManager()
