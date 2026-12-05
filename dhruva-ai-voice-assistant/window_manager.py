import os
import re
import time
from typing import Dict, List, Optional, Tuple


class WindowManager:
    _APP_ALIASES = {
        "chrome": ("chrome",),
        "google chrome": ("chrome",),
        "vs code": ("code",),
        "vscode": ("code",),
        "visual studio code": ("code",),
        "notepad": ("notepad",),
        "browser": ("chrome", "msedge", "firefox"),
    }
    _SHELL_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "DV2ControlHost"}
    _ACTION_PATTERNS = (
        ("MINIMIZE_ALL", r"^(?:minimize all windows|hide all windows)$"),
        ("SHOW_DESKTOP", r"^(?:show|display) (?:my )?desktop$"),
        ("LIST", r"^(?:show|list)(?: my)? (?:open )?windows$"),
        ("LIST", r"^what windows are open$"),
        ("LIST_APP", r"^show my (.+?) windows$"),
        ("MINIMIZE_ACTIVE", r"^(?:minimize|hide)(?: the)? (?:(?:this|current|active)(?: application)? )?(?:window)?$"),
        ("MINIMIZE_ACTIVE", r"^(?:minimize|hide) this$"),
        ("MINIMIZE_ACTIVE", r"^hide (?:this|the current|the active) window$"),
        ("MINIMIZE_ACTIVE", r"^make (?:this|the current) window small$"),
        ("MINIMIZE_APP", r"^minimize (?:the )?(.+?)(?: window)?$"),
        ("MINIMIZE_APP", r"^hide (?:the )?(.+?)(?: window)?$"),
        ("MINIMIZE_APP", r"^put (?:the )?(.+?) in (?:the )?background$"),
        ("MAXIMIZE_ACTIVE", r"^maximize(?: the)? (?:(?:this|current|active)(?: application)? )?(?:window)?$"),
        ("MAXIMIZE_ACTIVE", r"^maximize this$"),
        ("MAXIMIZE_APP", r"^maximize (?:the )?(.+?)(?: window)?$"),
        ("RESTORE_ACTIVE", r"^restore(?: the)? (?:(?:this|current|active)(?: application)? )?(?:window)?$"),
        ("RESTORE_ACTIVE", r"^restore this$"),
        ("RESTORE_APP", r"^restore (?:the )?(.+?)(?: window)?$"),
        ("CLOSE_ACTIVE", r"^close(?: the)? (?:(?:this|current|active)(?: application)? )?(?:window)?$"),
        ("CLOSE_ACTIVE", r"^close this$"),
        ("CLOSE_APP", r"^close (?:the )?(.+?)(?: window)?$"),
        ("FOCUS_APP", r"^bring up (?:the )?(.+?)$"),
        ("FOCUS_APP", r"^(?:switch(?: over)? to|bring (?:the )?|focus on)(?: the )?(.+?)(?: forward)?$"),
        ("FOCUS_APP", r"^bring (.+?) forward$"),
    )

    def __init__(self, win32gui=None, win32con=None, shell_dispatch=None, win32process=None):
        if win32gui is None or win32con is None or win32process is None:
            import win32con as native_win32con
            import win32gui as native_win32gui
            import win32process as native_win32process

            win32gui = win32gui or native_win32gui
            win32con = win32con or native_win32con
            win32process = win32process or native_win32process
        self.user32 = win32gui
        self.win32con = win32con
        self.win32process = win32process
        self._shell_dispatch = shell_dispatch
        self.last_message = ""

    @staticmethod
    def _normalize(command: str) -> str:
        if command is None:
            return ""
        text = str(command).lower().replace("’", "'")
        text = re.sub(r"[^\w\s\u0c00-\u0c7f]", " ", text)
        text = re.sub(r"\b(?:please|could you|would you)\b", " ", text)
        return re.sub(r"\s+", " ", text).strip()

    @staticmethod
    def _normalize_app(value: str) -> str:
        return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", value.lower())).strip()

    @classmethod
    def parse_window_query(cls, command: str) -> Optional[Tuple[str, Optional[str]]]:
        text = cls._normalize(command)
        if not text:
            return None
        for action, pattern in cls._ACTION_PATTERNS:
            match = re.fullmatch(pattern, text)
            if match:
                target = match.group(1).strip() if match.lastindex else None
                if target and target in {"this", "current", "active", "current window"}:
                    target = None
                    action = action.replace("_APP", "_ACTIVE")
                return action, target
        return None

    def _is_window_valid(self, hwnd: int) -> bool:
        try:
            return bool(hwnd) and bool(self.user32.IsWindow(hwnd))
        except Exception as error:
            print("[WINDOW] Handle validation failed:", repr(error))
            return False

    def _is_eligible_window(self, hwnd: int) -> bool:
        if not self._is_window_valid(hwnd):
            return False
        try:
            if not self.user32.IsWindowVisible(hwnd):
                return False
            if self.user32.GetWindow(hwnd, self.win32con.GW_OWNER):
                return False
            title = self.user32.GetWindowText(hwnd).strip()
            if not title or self.user32.GetClassName(hwnd) in self._SHELL_CLASSES:
                return False
            extended_style = self.user32.GetWindowLong(hwnd, self.win32con.GWL_EXSTYLE)
            if extended_style & self.win32con.WS_EX_TOOLWINDOW:
                return False
            _, process_id = self.win32process.GetWindowThreadProcessId(hwnd)
            return process_id != os.getpid()
        except Exception as error:
            print(f"[WINDOW] Could not inspect window {hwnd!r}:", repr(error))
            return False

    def _enum_windows(self) -> List[int]:
        handles = []

        def callback(hwnd, _):
            if self._is_eligible_window(hwnd):
                handles.append(hwnd)
            return True

        try:
            self.user32.EnumWindows(callback, None)
        except Exception as error:
            print("[WINDOW] EnumWindows failed:", repr(error))
            raise
        return handles

    def _window_title(self, hwnd: int) -> str:
        if not self._is_window_valid(hwnd):
            return ""
        try:
            return self.user32.GetWindowText(hwnd).strip()
        except Exception as error:
            print(f"[WINDOW] Could not read title for {hwnd!r}:", repr(error))
            return ""

    def _window_app_name(self, hwnd: int) -> str:
        if not self._is_window_valid(hwnd):
            return ""
        process_handle = None
        try:
            import win32api

            _, process_id = self.win32process.GetWindowThreadProcessId(hwnd)
            access = self.win32con.PROCESS_QUERY_INFORMATION | self.win32con.PROCESS_VM_READ
            process_handle = win32api.OpenProcess(access, False, process_id)
            image_path = self.win32process.GetModuleFileNameEx(process_handle, 0)
            return os.path.splitext(os.path.basename(image_path))[0].lower()
        except Exception as error:
            print(f"[WINDOW] Could not resolve process for {hwnd!r}:", repr(error))
            return ""
        finally:
            if process_handle is not None:
                try:
                    import win32api

                    win32api.CloseHandle(process_handle)
                except Exception as error:
                    print(f"[WINDOW] Could not close process handle for {hwnd!r}:", repr(error))

    def _window_details(self, hwnd: int) -> Dict[str, object]:
        return {
            "hwnd": hwnd,
            "title": self._window_title(hwnd),
            "process": self._window_app_name(hwnd),
        }

    def _is_maximized(self, hwnd: int) -> bool:
        placement = self.user32.GetWindowPlacement(hwnd)
        return placement[1] == self.win32con.SW_SHOWMAXIMIZED

    def list_windows(self, app_name: Optional[str] = None) -> List[str]:
        handles = self._enum_windows()
        query = self._normalize_app(app_name) if app_name else None
        titles = []
        for hwnd in handles:
            details = self._window_details(hwnd)
            title = str(details["title"])
            process_name = str(details["process"])
            if query and not self._matches(query, title, process_name):
                continue
            if title:
                titles.append(title)
        return titles

    def get_active_window_handle(self) -> Optional[int]:
        try:
            hwnd = self.user32.GetForegroundWindow()
            if hwnd and self._is_eligible_window(hwnd):
                return hwnd
            return None
        except Exception as error:
            print("[WINDOW] GetForegroundWindow failed:", repr(error))
            return None

    def get_active_window(self) -> str:
        hwnd = self.get_active_window_handle()
        return self._window_title(hwnd) if hwnd else ""

    @classmethod
    def _matches(cls, query: str, title: str, process_name: str) -> bool:
        normalized_query = cls._normalize_app(query)
        title_text = cls._normalize_app(title)
        process_text = cls._normalize_app(process_name)
        aliases = cls._APP_ALIASES.get(normalized_query)
        if aliases:
            return any(
                process_text == alias or alias in title_text
                for alias in aliases
            )
        return normalized_query in title_text or normalized_query == process_text

    def _find_candidates(self, query: str) -> List[int]:
        return [
            hwnd
            for hwnd in self._enum_windows()
            if self._matches(
                query,
                self._window_title(hwnd),
                self._window_app_name(hwnd),
            )
        ]

    def _select_window(self, query: str) -> Tuple[Optional[int], Optional[str]]:
        candidates = self._find_candidates(query)
        if not candidates:
            return None, f"I could not find an open window for {query}."
        active = self.get_active_window_handle()
        if active in candidates:
            return active, None
        if len(candidates) == 1:
            return candidates[0], None
        titles = [self._window_title(hwnd) for hwnd in candidates]
        return None, "I found multiple matching windows: " + "; ".join(titles) + ". Which one do you mean?"

    def _active_target(self) -> Tuple[Optional[int], Optional[str]]:
        hwnd = self.get_active_window_handle()
        if hwnd is None:
            return None, "I could not identify an active application window."
        print(f"[WINDOW] Active window handle: {hwnd}")
        print(f"[WINDOW] Active window title: {self._window_title(hwnd)}")
        return hwnd, None

    def _show_and_verify(self, hwnd: int, command: int, state: str) -> bool:
        if not self._is_window_valid(hwnd):
            print(f"[WINDOW] Window {hwnd!r} closed before the operation.")
            return False
        try:
            self.user32.ShowWindow(hwnd, command)
            deadline = time.monotonic() + 0.5
            while time.monotonic() < deadline:
                if not self._is_window_valid(hwnd):
                    return False
                if state == "minimized" and self.user32.IsIconic(hwnd):
                    return True
                if state == "maximized" and self._is_maximized(hwnd):
                    return True
                if state == "restored" and not self.user32.IsIconic(hwnd):
                    return True
                time.sleep(0.02)
            return False
        except Exception as error:
            print(f"[WINDOW] {state.title()} operation failed for {hwnd!r}:", repr(error))
            return False

    def minimize_window(self, query: str) -> bool:
        hwnd, message = self._select_window(query)
        if message:
            self.last_message = message
            return False
        return self._minimize_handle(hwnd)

    def _minimize_handle(self, hwnd: int) -> bool:
        print("[WINDOW] Executing minimize operation")
        success = self._show_and_verify(hwnd, self.win32con.SW_MINIMIZE, "minimized")
        self.last_message = (
            f"Minimized {self._window_title(hwnd) or 'the selected window'}."
            if success else "I could not verify that the selected window was minimized."
        )
        print("[WINDOW] Operation", "completed" if success else "failed")
        return success

    def maximize_window(self, query: str) -> bool:
        hwnd, message = self._select_window(query)
        if message:
            self.last_message = message
            return False
        print("[WINDOW] Executing maximize operation")
        success = self._show_and_verify(hwnd, self.win32con.SW_MAXIMIZE, "maximized")
        self.last_message = (
            f"Maximized {self._window_title(hwnd) or 'the selected window'}."
            if success else "I could not verify that the selected window was maximized."
        )
        print("[WINDOW] Operation", "completed" if success else "failed")
        return success

    def restore_window(self, query: str) -> bool:
        hwnd, message = self._select_window(query)
        if message:
            self.last_message = message
            return False
        print("[WINDOW] Executing restore operation")
        success = self._show_and_verify(hwnd, self.win32con.SW_RESTORE, "restored")
        self.last_message = (
            f"Restored {self._window_title(hwnd) or 'the selected window'}."
            if success else "I could not verify that the selected window was restored."
        )
        print("[WINDOW] Operation", "completed" if success else "failed")
        return success

    def focus_window(self, query: str) -> bool:
        hwnd, message = self._select_window(query)
        if message:
            self.last_message = message
            return False
        if not self._is_window_valid(hwnd):
            self.last_message = "The selected window closed before I could switch to it."
            return False
        try:
            if self.user32.IsIconic(hwnd):
                self.user32.ShowWindow(hwnd, self.win32con.SW_RESTORE)
            if not self._is_window_valid(hwnd):
                self.last_message = "The selected window closed before I could switch to it."
                return False
            print("[WINDOW] Executing focus operation")
            self.user32.SetForegroundWindow(hwnd)
            success = self.user32.GetForegroundWindow() == hwnd
            self.last_message = (
                f"Switched to {self._window_title(hwnd)}."
                if success else "Windows prevented switching focus to that window."
            )
            print("[WINDOW] Operation", "completed" if success else "failed")
            return success
        except Exception as error:
            print(f"[WINDOW] Focus operation failed for {hwnd!r}:", repr(error))
            self.last_message = f"I could not switch to that window: {error}"
            return False

    def close_window(self, query: str) -> bool:
        hwnd, message = self._select_window(query)
        if message:
            self.last_message = message
            return False
        return self._close_handle(hwnd)

    def _close_handle(self, hwnd: int) -> bool:
        if not self._is_window_valid(hwnd):
            self.last_message = "The selected window closed before I could send the close request."
            return False
        try:
            print("[WINDOW] Executing graceful close request")
            self.user32.PostMessage(hwnd, self.win32con.WM_CLOSE, 0, 0)
            self.last_message = f"Sent a close request to {self._window_title(hwnd)}."
            print("[WINDOW] Close request posted successfully")
            return True
        except Exception as error:
            print(f"[WINDOW] Close request failed for {hwnd!r}:", repr(error))
            self.last_message = f"I could not close that window: {error}"
            return False

    def minimize_all_windows(self) -> bool:
        handles = self._enum_windows()
        failures = []
        for hwnd in handles:
            if not self._minimize_handle(hwnd):
                failures.append(hwnd)
        self.last_message = (
            f"Minimized {len(handles) - len(failures)} application window(s)."
            if not failures else
            f"Minimized {len(handles) - len(failures)} of {len(handles)} eligible windows."
        )
        return bool(handles) and not failures

    def show_desktop(self) -> bool:
        try:
            if self._shell_dispatch is None:
                import win32com.client

                self._shell_dispatch = win32com.client.Dispatch("Shell.Application")
            self._shell_dispatch.MinimizeAll()
            self.last_message = "Showing the desktop."
            return True
        except Exception as error:
            print("[WINDOW] Show Desktop failed:", repr(error))
            self.last_message = f"I could not show the desktop: {error}"
            return False

    def handle_command(self, command: str) -> bool:
        print("[WINDOW] Voice command received:", command)
        normalized = self._normalize(command)
        print("[WINDOW] Normalized command:", normalized)
        parsed = self.parse_window_query(command)
        if not parsed:
            return False
        action, target = parsed
        print("[WINDOW] Intent detected:", action)

        if action == "LIST":
            windows = self.list_windows()
            self.last_message = (
                "Open windows are: " + ", ".join(windows[:10])
                if windows else "I do not see any eligible application windows."
            )
            return True
        if action == "LIST_APP":
            windows = self.list_windows(target)
            self.last_message = (
                f"Matching windows are: {', '.join(windows[:10])}"
                if windows else f"I could not find an open window for {target}."
            )
            return True
        if action == "MINIMIZE_ALL":
            succeeded = self.minimize_all_windows()
            print("[WINDOW] Minimize all", "completed" if succeeded else "failed")
            return True
        if action == "SHOW_DESKTOP":
            self.show_desktop()
            return True

        if action.endswith("_ACTIVE"):
            hwnd, message = self._active_target()
            if message:
                self.last_message = message
                print(f"[WINDOW] {action} operation failed:", message)
                return True
            if self.user32.GetForegroundWindow() != hwnd or not self._is_eligible_window(hwnd):
                self.last_message = "The active window changed before I could act. Please try again."
                print("[WINDOW] Active target changed before operation")
                print(f"[WINDOW] {action} operation failed")
                return True
            title = self._window_title(hwnd)
            print(f"[WINDOW] Executing {action} operation")
            method = {
                "MINIMIZE_ACTIVE": lambda: self._minimize_handle(hwnd),
                "MAXIMIZE_ACTIVE": lambda: self._show_and_verify(
                    hwnd, self.win32con.SW_MAXIMIZE, "maximized"
                ),
                "RESTORE_ACTIVE": lambda: self._show_and_verify(
                    hwnd, self.win32con.SW_RESTORE, "restored"
                ),
                "CLOSE_ACTIVE": lambda: self._close_handle(hwnd),
            }[action]
            success = method()
            if action == "MAXIMIZE_ACTIVE":
                self.last_message = (
                    f"Maximized {title}." if success
                    else "I could not verify that the active window was maximized."
                )
            elif action == "RESTORE_ACTIVE":
                self.last_message = (
                    f"Restored {title}." if success
                    else "I could not verify that the active window was restored."
                )
            print("[WINDOW] Operation", "completed" if success else "failed")
            return True

        if action.endswith("_APP") and target:
            method = {
                "MINIMIZE_APP": self.minimize_window,
                "MAXIMIZE_APP": self.maximize_window,
                "RESTORE_APP": self.restore_window,
                "CLOSE_APP": self.close_window,
                "FOCUS_APP": self.focus_window,
            }[action]
            success = method(target)
            print("[WINDOW] Operation", "completed" if success else "failed")
            return True
        return False


window_manager = WindowManager()
