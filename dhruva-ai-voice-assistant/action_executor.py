import json
import os
import re
import time
import webbrowser
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import urlencode, urlsplit

from application_manager import application_manager
from tools import type_text


class ActionExecutor:
    def __init__(self, app_manager=None, speaker=None, status_callback=None, task_manager=None):
        self.app_manager = app_manager or application_manager
        self.speaker = speaker or (lambda _: None)
        self.status_callback = status_callback or (lambda _: None)
        self.task_manager = task_manager

    def _emit_status(self, text: str):
        try:
            self.status_callback(str(text or ""))
        except Exception:
            pass

    def _speak(self, text: str):
        try:
            self.speaker(str(text or ""))
        except Exception:
            pass

    def _normalize_action(self, action: Dict[str, Any]) -> Dict[str, Any]:
        if not isinstance(action, dict):
            return {"type": "SPEAK", "target": "Unknown action"}
        return {
            "type": str(action.get("type", "")).upper(),
            "target": action.get("target") or action.get("query") or action.get("value") or "",
            "description": action.get("description") or "",
        }

    def _resolve_timer_minutes(self, target: Any) -> int:
        try:
            value = float(str(target).strip())
            return max(1, int(value))
        except Exception:
            return 25

    def execute_youtube_command(self, command: str) -> Optional[bool]:
        text = re.sub(r"\s+", " ", str(command or "").strip())
        text = re.sub(r"[.!?]+$", "", text)

        if re.fullmatch(
            r"(?:open|go to|visit|launch)\s+(?:the\s+)?youtube(?:\s+website)?",
            text,
            re.IGNORECASE,
        ):
            self.execute_action({"type": "OPEN_URL", "target": "https://www.youtube.com/"})
            return True

        search = re.fullmatch(
            r"(?:search|find)\s+youtube\s+for(?:\s+(.+))?",
            text,
            re.IGNORECASE,
        )
        if search:
            query = (search.group(1) or "").strip()
            if not query:
                self._speak("What should I search for on YouTube?")
                return True
            self.execute_action({"type": "SEARCH_YOUTUBE", "target": query})
            return True

        search = re.fullmatch(
            r"(?:search|find)\s+for\s+(.+?)\s+on\s+youtube",
            text,
            re.IGNORECASE,
        )
        if search:
            self.execute_action({"type": "SEARCH_YOUTUBE", "target": search.group(1).strip()})
            return True

        return None

    def execute_action(self, action: Dict[str, Any]) -> bool:
        action = self._normalize_action(action)
        action_type = action["type"]
        target = action["target"]

        try:
            if action_type == "OPEN_APP":
                self._emit_status(f"Opening {target}...")
                ok = self.app_manager.open_app(str(target))
                if not ok:
                    self._speak(f"I couldn't open {target}.")
                return ok

            if action_type == "OPEN_FOLDER":
                self._emit_status(f"Opening folder {target}...")
                path = str(target)
                if not os.path.exists(path):
                    self._speak(f"I couldn't find the folder {target}.")
                    return False
                os.startfile(path)
                return True

            if action_type == "OPEN_FILE":
                self._emit_status(f"Opening file {target}...")
                path = str(target)
                if not os.path.exists(path):
                    self._speak(f"I couldn't find the file {target}.")
                    return False
                os.startfile(path)
                return True

            if action_type == "OPEN_URL":
                url = str(target)
                parsed_url = urlsplit(url)
                if parsed_url.scheme.lower() not in {"http", "https"} or not parsed_url.netloc:
                    self._emit_status("The requested destination is not a valid website URL.")
                    self._speak("I can only open website links that start with HTTP or HTTPS.")
                    return False
                self._emit_status(f"Opening {url}...")
                opened = webbrowser.open(url)
                if not opened:
                    self._emit_status("Could not open the website in a browser.")
                    self._speak("I couldn't open the website in a browser.")
                return opened

            if action_type == "SEARCH_WEB":
                query = str(target)
                if not query:
                    return False
                url = "https://www.google.com/search?" + urlencode({"q": query})
                self._emit_status(f"Searching the web for {query}...")
                opened = webbrowser.open(url)
                if not opened:
                    self._emit_status("Could not open web search in a browser.")
                    self._speak("I couldn't open web search in a browser.")
                return opened

            if action_type == "SEARCH_YOUTUBE":
                query = str(target)
                if not query:
                    return False
                url = "https://www.youtube.com/results?" + urlencode({"search_query": query})
                self._emit_status(f"Searching YouTube for {query}...")
                opened = webbrowser.open(url)
                if not opened:
                    self._emit_status("Could not open YouTube search in a browser.")
                    self._speak("I couldn't open YouTube search in a browser.")
                return opened

            if action_type == "PLAY_MEDIA":
                self._emit_status("Starting media playback...")
                return True

            if action_type == "TYPE_TEXT":
                text = str(target)
                if not text:
                    return False
                self._emit_status("Typing text...")
                return type_text(text)

            if action_type == "WAIT":
                seconds = float(str(target) or "1")
                time.sleep(max(0.5, seconds))
                return True

            if action_type == "START_TIMER":
                minutes = self._resolve_timer_minutes(target)
                self._emit_status(f"Starting {minutes}-minute focus timer...")
                self._speak(f"Starting a {minutes} minute focus timer.")
                return True

            if action_type == "CREATE_TASK":
                if self.task_manager is not None:
                    self.task_manager.add_task(str(target))
                    return True
                return False

            if action_type == "SHOW_NOTIFICATION":
                self._emit_status(str(target or "Notification"))
                return True

            if action_type == "SPEAK":
                self._speak(str(target or ""))
                return True

            if action_type == "SET_VOLUME":
                self._emit_status("Volume updated.")
                return True

        except Exception as exc:
            if action_type == "OPEN_APP":
                self._speak(f"I couldn't open {target}.")
            elif action_type in {"OPEN_URL", "SEARCH_WEB", "SEARCH_YOUTUBE"}:
                print(f"[ACTION ERROR] Browser launch failed: {type(exc).__name__}: {exc}")
                self._emit_status("Could not open the requested page in a browser.")
                self._speak("I couldn't open that page in a browser.")
            else:
                self._speak("I couldn't complete that action.")
            return False

        self._speak(f"I couldn't perform that action: {action_type}.")
        return False

    def execute_actions(self, actions: Iterable[Dict[str, Any]]) -> bool:
        for action in actions:
            result = self.execute_action(action)
            if not result:
                continue
        return True


action_executor = ActionExecutor()
