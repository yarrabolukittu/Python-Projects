import os
import re
import shutil
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Tuple


class FileAssistant:
    def __init__(self, base_dir: Optional[str] = None):
        self.base_dir = os.path.abspath(base_dir or os.path.expanduser("~"))
        os.makedirs(self.base_dir, exist_ok=True)

    def _safe_path(self, path: str) -> str:
        if not path:
            return self.base_dir
        if os.path.isabs(path):
            return os.path.abspath(path)
        return os.path.abspath(os.path.join(self.base_dir, path))

    def _normalize_query(self, query: str) -> str:
        return re.sub(r"\s+", " ", str(query or "")).strip().lower()

    def list_directory(self, path: str, include_hidden: bool = False) -> List[str]:
        target = self._safe_path(path)
        if not os.path.exists(target):
            return []
        items: List[str] = []
        for name in sorted(os.listdir(target)):
            if not include_hidden and name.startswith("."):
                continue
            items.append(name)
        return items

    def search_files(self, query: str, path: Optional[str] = None, extension: Optional[str] = None, limit: int = 20) -> List[str]:
        target_dir = self._safe_path(path) if path else self.base_dir
        needle = self._normalize_query(query)
        if not os.path.isdir(target_dir):
            return []
        matches: List[str] = []
        for root, _, files in os.walk(target_dir):
            for name in files:
                if extension and not name.lower().endswith(extension.lower()):
                    continue
                if not needle or needle in self._normalize_query(name):
                    matches.append(os.path.join(root, name))
                    if len(matches) >= limit:
                        return matches
        for root, dirs, _ in os.walk(target_dir):
            for dirname in dirs:
                if not needle or needle in self._normalize_query(dirname):
                    matches.append(os.path.join(root, dirname))
                    if len(matches) >= limit:
                        return matches
        return matches[:limit]

    def find_file(self, query: str, path: Optional[str] = None) -> Optional[str]:
        matches = self.search_files(query, path=path, limit=1)
        return matches[0] if matches else None

    def open_path(self, target: str) -> bool:
        path = self._safe_path(target)
        if not os.path.exists(path):
            return False
        try:
            if os.path.isdir(path):
                os.startfile(path)
            else:
                os.startfile(path)
            return True
        except Exception:
            return False

    def open_file(self, target: str) -> bool:
        return self.open_path(target)

    def open_folder(self, target: str) -> bool:
        return self.open_path(target)

    def create_folder(self, name: str, parent: Optional[str] = None) -> Optional[str]:
        folder_name = str(name or "").strip()
        if not folder_name:
            return None
        target_dir = self._safe_path(parent) if parent else self.base_dir
        final_path = os.path.join(target_dir, folder_name)
        try:
            os.makedirs(final_path, exist_ok=True)
            return final_path
        except OSError:
            return None

    def create_file(self, relative_path: str, content: str = "") -> Optional[str]:
        target = self._safe_path(relative_path)
        parent = os.path.dirname(target)
        if parent and not os.path.exists(parent):
            os.makedirs(parent, exist_ok=True)
        try:
            with open(target, "w", encoding="utf-8") as handle:
                handle.write(content)
            return target
        except OSError:
            return None

    def rename_path(self, source: str, destination: str) -> Optional[str]:
        source_path = self._safe_path(source)
        if not os.path.exists(source_path):
            return None
        dest_path = self._safe_path(destination)
        parent = os.path.dirname(dest_path)
        if parent and not os.path.exists(parent):
            os.makedirs(parent, exist_ok=True)
        try:
            os.rename(source_path, dest_path)
            return dest_path
        except OSError:
            return None

    def move_path(self, source: str, destination: str) -> Optional[str]:
        source_path = self._safe_path(source)
        if not os.path.exists(source_path):
            return None
        dest_path = self._safe_path(destination)
        if os.path.isdir(dest_path):
            dest_path = os.path.join(dest_path, os.path.basename(source_path))
        parent = os.path.dirname(dest_path)
        if parent and not os.path.exists(parent):
            os.makedirs(parent, exist_ok=True)
        try:
            shutil.move(source_path, dest_path)
            return dest_path
        except OSError:
            return None

    def copy_path(self, source: str, destination: str) -> Optional[str]:
        source_path = self._safe_path(source)
        if not os.path.exists(source_path):
            return None
        dest_path = self._safe_path(destination)
        if os.path.isdir(dest_path):
            dest_path = os.path.join(dest_path, os.path.basename(source_path))
        parent = os.path.dirname(dest_path)
        if parent and not os.path.exists(parent):
            os.makedirs(parent, exist_ok=True)
        try:
            if os.path.isdir(source_path):
                shutil.copytree(source_path, dest_path)
            else:
                shutil.copy2(source_path, dest_path)
            return dest_path
        except OSError:
            return None

    def get_file_info(self, target: str) -> Optional[Dict[str, Any]]:
        path = self._safe_path(target)
        if not os.path.exists(path):
            return None
        stat = os.stat(path)
        name = os.path.basename(path)
        return {
            "name": name,
            "path": path,
            "type": "folder" if os.path.isdir(path) else "file",
            "size": stat.st_size,
            "modified_at": datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds"),
        }

    def count_by_extension(self, path: str, extension: Optional[str] = None) -> int:
        target = self._safe_path(path)
        if not os.path.isdir(target):
            return 0
        ext = (extension or "").strip().lower()
        count = 0
        for root, _, files in os.walk(target):
            for name in files:
                if not ext or name.lower().endswith(ext.lower()):
                    count += 1
        return count

    def find_recent_files(self, path: Optional[str] = None, days: int = 1, limit: int = 20) -> List[str]:
        target_dir = self._safe_path(path) if path else self.base_dir
        if not os.path.isdir(target_dir):
            return []
        now = datetime.now().timestamp()
        recent: List[Tuple[float, str]] = []
        for root, _, files in os.walk(target_dir):
            for name in files:
                full_path = os.path.join(root, name)
                try:
                    age_days = (now - os.path.getmtime(full_path)) / 86400
                except OSError:
                    continue
                if age_days <= max(days, 1):
                    recent.append((os.path.getmtime(full_path), full_path))
        recent.sort(key=lambda item: item[0], reverse=True)
        return [path for _, path in recent[:limit]]

    def delete_path(self, path: str, confirmed: bool = False) -> bool:
        if not confirmed:
            return False
        target = self._safe_path(path)
        if not os.path.exists(target):
            return False
        try:
            if os.path.isdir(target) and not os.path.islink(target):
                shutil.rmtree(target)
            else:
                os.remove(target)
            return True
        except OSError:
            return False


file_assistant = FileAssistant()
