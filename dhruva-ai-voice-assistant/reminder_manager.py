import os
import re
import sqlite3
import threading
import time
from datetime import datetime, timedelta
from typing import Callable, List, Optional

from app_paths import app_data_path


class ReminderManager:
    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or str(app_data_path("reminders.db"))
        os.makedirs(os.path.dirname(self.db_path) or ".", exist_ok=True)
        self._init_db()
        self._scheduler_lock = threading.Lock()
        self._scheduler_thread = None
        self._stop_event = threading.Event()

    def _connect(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS reminders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    message TEXT NOT NULL,
                    due_at TEXT NOT NULL,
                    recurring TEXT DEFAULT 'none',
                    status TEXT NOT NULL DEFAULT 'pending',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            conn.commit()

    def _parse_time_value(self, time_text: str) -> Optional[str]:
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

    def parse_due_datetime(self, text: str) -> Optional[str]:
        value = (text or "").strip()
        if not value:
            return None
        lowered = value.lower()
        now = datetime.now()
        if "in " in lowered and "minute" in lowered:
            match = re.search(r"in\s+(\d+)\s*minute", lowered)
            if match:
                due = now + timedelta(minutes=int(match.group(1)))
                return due.strftime("%Y-%m-%d %H:%M:%S")
        if "tomorrow" in lowered:
            due = now + timedelta(days=1)
            time_text = self._parse_time_value(value)
            if time_text:
                due = due.replace(hour=int(time_text.split(":")[0]), minute=int(time_text.split(":")[1]), second=0, microsecond=0)
            return due.strftime("%Y-%m-%d %H:%M:%S")
        if "today" in lowered:
            due = now
            time_text = self._parse_time_value(value)
            if time_text:
                due = due.replace(hour=int(time_text.split(":")[0]), minute=int(time_text.split(":")[1]), second=0, microsecond=0)
            return due.strftime("%Y-%m-%d %H:%M:%S")
        if "friday" in lowered:
            due = now
            days_ahead = (4 - due.weekday()) % 7
            if days_ahead == 0:
                days_ahead = 7
            due = due + timedelta(days=days_ahead)
            time_text = self._parse_time_value(value)
            if time_text:
                due = due.replace(hour=int(time_text.split(":")[0]), minute=int(time_text.split(":")[1]), second=0, microsecond=0)
            return due.strftime("%Y-%m-%d %H:%M:%S")
        time_text = self._parse_time_value(value)
        if time_text:
            due = now.replace(hour=int(time_text.split(":")[0]), minute=int(time_text.split(":")[1]), second=0, microsecond=0)
            if due <= now:
                due += timedelta(days=1)
            return due.strftime("%Y-%m-%d %H:%M:%S")
        return None

    def add_reminder(self, message: str, due_at: Optional[str] = None, recurring: str = "none") -> Optional[dict]:
        text = (message or "").strip()
        if not text:
            return None
        dt = due_at or self.parse_due_datetime(text)
        if not dt:
            dt = (datetime.now() + timedelta(minutes=5)).strftime("%Y-%m-%d %H:%M:%S")
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO reminders(message, due_at, recurring, status) VALUES(?, ?, ?, 'pending')",
                (text, dt, recurring),
            )
            row = conn.execute(
                "SELECT * FROM reminders WHERE message = ? ORDER BY id DESC LIMIT 1",
                (text,),
            ).fetchone()
            if row is None:
                return None
            return dict(row)

    def get_reminder(self, reminder_id: int):
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM reminders WHERE id = ?", (reminder_id,)).fetchone()
        if row is None:
            return None
        return dict(row)

    def list_upcoming(self, limit: int = 20):
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM reminders WHERE status = 'pending' ORDER BY due_at ASC LIMIT ?",
                (int(limit),),
            ).fetchall()
        return [dict(row) for row in rows]

    def check_due(self, now: Optional[datetime] = None):
        timestamp = (now or datetime.now()).strftime("%Y-%m-%d %H:%M:%S")
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM reminders WHERE status = 'pending' AND due_at <= ? ORDER BY due_at ASC",
                (timestamp,),
            ).fetchall()
        due = [dict(row) for row in rows]
        if due:
            ids = [item["id"] for item in due]
            conn.execute(
                "UPDATE reminders SET status = 'fired' WHERE id IN (%s)" % (", ".join("?" for _ in ids)),
                tuple(ids),
            )
            conn.commit()
        return due

    def delete_reminder(self, reminder_id: int) -> bool:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM reminders WHERE id = ?", (reminder_id,))
            conn.commit()
        return cursor.rowcount > 0

    def start_background_scheduler(self, callback: Optional[Callable[[List[dict]], None]] = None, check_interval: int = 15):
        if self._scheduler_thread and self._scheduler_thread.is_alive():
            return self._scheduler_thread
        self._stop_event.clear()

        def worker():
            while not self._stop_event.is_set():
                due = self.check_due()
                if due and callback:
                    callback(due)
                time.sleep(check_interval)

        self._scheduler_thread = threading.Thread(target=worker, daemon=True)
        self._scheduler_thread.start()
        return self._scheduler_thread

    def stop_background_scheduler(self):
        self._stop_event.set()


reminder_manager = ReminderManager()
