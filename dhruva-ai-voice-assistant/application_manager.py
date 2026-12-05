import os
import re
import shutil
import subprocess
import sys
import webbrowser
from typing import Iterable, List, Optional, Tuple

try:
    import win32com.client  # type: ignore
except Exception:  # pragma: no cover - not needed on non-Windows install
    win32com = None


DEFAULT_MY_APPS = ["chrome", "vs code", "notepad", "file explorer"]


class ApplicationManager:
    APPLICATIONS = {
        "chrome": [
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        ],
        "edge": [],
        "microsoft edge": [],
        "google chrome": [
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        ],
        "vs code": [
            r"C:\Program Files\Microsoft VS Code\Code.exe",
            r"C:\Program Files (x86)\Microsoft VS Code\Code.exe",
        ],
        "visual studio code": [
            r"C:\Program Files\Microsoft VS Code\Code.exe",
            r"C:\Program Files (x86)\Microsoft VS Code\Code.exe",
        ],
        "vscode": [
            r"C:\Program Files\Microsoft VS Code\Code.exe",
            r"C:\Program Files (x86)\Microsoft VS Code\Code.exe",
        ],
        "notepad": [r"C:\Windows\System32\notepad.exe"],
        "calculator": [r"C:\Windows\System32\calc.exe"],
        "file explorer": [r"C:\Windows\explorer.exe"],
        "word": [
            r"C:\Program Files\Microsoft Office\root\Office16\WINWORD.EXE",
            r"C:\Program Files (x86)\Microsoft Office\root\Office16\WINWORD.EXE",
        ],
        "excel": [
            r"C:\Program Files\Microsoft Office\root\Office16\EXCEL.EXE",
            r"C:\Program Files (x86)\Microsoft Office\root\Office16\EXCEL.EXE",
        ],
        "powerpoint": [
            r"C:\Program Files\Microsoft Office\root\Office16\POWERPNT.EXE",
            r"C:\Program Files (x86)\Microsoft Office\root\Office16\POWERPNT.EXE",
        ],
        "spotify": [
            r"C:\Users\%USERNAME%\AppData\Roaming\Spotify\Spotify.exe",
            r"C:\Program Files\Spotify\Spotify.exe",
            r"C:\Program Files (x86)\Spotify\Spotify.exe",
        ],
        "youtube": ["https://www.youtube.com/"],
    }

    def __init__(self, memory_module=None):
        self.memory = memory_module
        self.my_apps = self._load_my_apps()

    def _load_my_apps(self) -> List[str]:
        if self.memory is None:
            return list(DEFAULT_MY_APPS)
        for key in ("my_apps", "daily_apps", "workspace_apps"):
            value = self.memory.get_memory(key)
            if value:
                return self.normalize_app_names(value)
        return list(DEFAULT_MY_APPS)

    def normalize_app_names(self, apps: Iterable[str]) -> List[str]:
        normalized = []
        seen = set()
        for app in apps:
            candidate = str(app).strip().lower()
            if not candidate:
                continue
            candidate = candidate.replace("google chrome", "chrome")
            candidate = candidate.replace("visual studio code", "vs code")
            candidate = candidate.replace("microsoft edge", "chrome")
            if candidate not in seen:
                normalized.append(candidate)
                seen.add(candidate)
        return normalized

    def resolve_app_alias(self, name: str) -> Optional[str]:
        if not name:
            return None
        cleaned = self._canonicalize_name(name)
        if not cleaned:
            return None
        lookup = {self._canonicalize_name(key): key for key in self.APPLICATIONS}
        if cleaned in lookup:
            return lookup[cleaned]
        for key, paths in self.APPLICATIONS.items():
            if cleaned == self._canonicalize_name(key):
                return key
        for key in self.APPLICATIONS:
            if cleaned in self._canonicalize_name(key).split():
                return key
        return None

    def _canonicalize_name(self, name: str) -> str:
        text = str(name or "").lower()
        text = text.replace("launch", "").replace("start", "").replace("open", "")
        text = re.sub(r"[^a-z0-9\s]", " ", text)
        text = re.sub(r"\s+", " ", text).strip()
        return text

    def is_running(self, app_name: str) -> bool:
        canonical = self.resolve_app_alias(app_name)
        if not canonical:
            return False
        process_names = {
            "chrome": ("chrome.exe",),
            "google chrome": ("chrome.exe",),
            "edge": ("msedge.exe",),
            "microsoft edge": ("msedge.exe",),
            "vs code": ("code.exe",),
            "visual studio code": ("code.exe",),
            "vscode": ("code.exe",),
            "notepad": ("notepad.exe",),
            "calculator": ("calculator.exe", "calc.exe"),
            "file explorer": ("explorer.exe",),
            "word": ("winword.exe",),
            "excel": ("excel.exe",),
            "powerpoint": ("powerpnt.exe",),
            "spotify": ("spotify.exe",),
        }
        names = process_names.get(canonical, ())
        if not names:
            return False
        try:
            result = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, check=False)
            output = result.stdout.lower()
            return any(name.lower() in output for name in names)
        except Exception as exc:
            print(f"[APP ERROR] {exc}")
            return False

    def find_app_path(self, app_name: str) -> Optional[str]:
        canonical = self.resolve_app_alias(app_name)
        if not canonical:
            return None
        candidates = self.APPLICATIONS.get(canonical, [])
        for path in candidates:
            if path.startswith("http://") or path.startswith("https://"):
                return path
            expanded = os.path.expandvars(path)
            if os.path.exists(expanded):
                return expanded
            if "~" in expanded:
                alt = os.path.expanduser(expanded)
                if os.path.exists(alt):
                    return alt
        if canonical == "chrome":
            found = shutil.which("chrome") or shutil.which("google-chrome") or shutil.which("msedge")
            if found:
                return found
        if canonical in {"edge", "microsoft edge"}:
            return shutil.which("msedge")
        if canonical in {"vs code", "visual studio code", "vscode"}:
            found = shutil.which("code")
            if found:
                return found
        return None

    def open_app(self, app_name: str) -> bool:
        canonical = self.resolve_app_alias(app_name)
        if not canonical:
            print(f"[APP ERROR] Unknown application: {app_name}")
            return False
        print(f"[APP] Requested application: {canonical}")
        if self.is_running(canonical):
            print(f"[APP] Already running: {canonical}")
            return True
        path = self.find_app_path(canonical)
        if not path:
            print(f"[APP ERROR] Application not found: {canonical}")
            return False
        print(f"[APP] Application found: {canonical}")
        try:
            if path.startswith("http://") or path.startswith("https://"):
                if not webbrowser.open(path):
                    print(f"[APP ERROR] Browser could not open: {path}")
                    return False
            else:
                subprocess.Popen([path])
            print(f"[APP] Launch successful: {canonical}")
            return True
        except Exception as exc:
            print(f"[APP ERROR] {exc}")
            return False

    def open_my_apps(self) -> List[str]:
        opened = []
        for app_name in self.my_apps:
            if self.open_app(app_name):
                opened.append(app_name)
        return opened

    def start_workspace(self) -> List[str]:
        print("[APP] Opening workspace")
        return self.open_my_apps()

    def set_my_apps(self, apps: Iterable[str]) -> List[str]:
        self.my_apps = self.normalize_app_names(apps)
        if self.memory is not None:
            self.memory.save_memory("my_apps", self.my_apps)
        return self.my_apps


application_manager = ApplicationManager(memory_module=None)

def set_memory_module(memory_module):
    global application_manager
    application_manager = ApplicationManager(memory_module=memory_module)
    return application_manager


def resolve_app_alias(name: str) -> Optional[str]:
    return application_manager.resolve_app_alias(name)


def open_app(app_name: str) -> bool:
    return application_manager.open_app(app_name)


def open_my_apps() -> List[str]:
    return application_manager.open_my_apps()


def start_workspace() -> List[str]:
    return application_manager.start_workspace()


def get_my_apps() -> List[str]:
    return list(application_manager.my_apps)
