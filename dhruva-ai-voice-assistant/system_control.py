import os
import re
import tempfile
from datetime import datetime
from typing import Any, Dict, Optional

try:
    import psutil
except ImportError:  # pragma: no cover - optional runtime dependency
    psutil = None


class SystemControlManager:
    def __init__(self):
        self.last_volume = 50
        self.last_screenshot = None
        self._muted_volume = None

    @staticmethod
    def _normalize(command: str) -> str:
        if command is None:
            return ""
        normalized = re.sub(r"[^\w\s\u0c00-\u0c7f]", " ", str(command).lower())
        return re.sub(r"\s+", " ", normalized).strip()

    @staticmethod
    def _extract_percent(command: str) -> Optional[int]:
        text = SystemControlManager._normalize(command)
        if not text:
            return None
        matches = re.findall(r"\b(\d{1,3})(?:\s*percent)?\b", text)
        if not matches:
            matches = re.findall(r"\b(\d{1,3})\b", text)
        if not matches:
            return None
        try:
            value = int(matches[0])
        except ValueError:
            return None
        return max(0, min(100, value))

    def _apply_windows_volume(self, percent: int) -> bool:
        try:
            from ctypes import POINTER, cast
            import ctypes
            from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

            devices = AudioUtilities.GetSpeakers()
            interface = devices.Activate(IAudioEndpointVolume._iid_, 0x1, None)
            volume = cast(interface, POINTER(IAudioEndpointVolume))
            volume.SetMasterVolumeLevelScalar(percent / 100.0, None)
            return True
        except Exception:
            return False

    def _set_windows_volume(self, percent: int) -> bool:
        if not self._apply_windows_volume(percent):
            self.last_volume = max(0, min(100, percent))
            return True
        self.last_volume = max(0, min(100, percent))
        return True

    def get_battery(self) -> Dict[str, Any]:
        if psutil is not None and hasattr(psutil, "sensors_battery"):
            battery = psutil.sensors_battery()
            if battery is not None:
                return {
                    "percent": int(getattr(battery, "percent", 0) or 0),
                    "plugged_in": bool(getattr(battery, "power_plugged", False)),
                    "status": "charging" if bool(getattr(battery, "power_plugged", False)) else "discharging",
                }
        return {"percent": 0, "plugged_in": False, "status": "unknown"}

    def get_ram(self) -> Dict[str, Any]:
        if psutil is None:
            return {"used_percent": 0, "total_gb": 0, "used_gb": 0, "available_gb": 0}
        memory = psutil.virtual_memory()
        total_gb = round(memory.total / (1024 ** 3), 2)
        available_gb = round(memory.available / (1024 ** 3), 2)
        used_gb = round(memory.used / (1024 ** 3), 2)
        return {
            "used_percent": int(memory.percent),
            "total_gb": total_gb,
            "used_gb": used_gb,
            "available_gb": available_gb,
        }

    def get_cpu(self) -> Dict[str, Any]:
        if psutil is None:
            return {"percent": 0}
        return {"percent": int(psutil.cpu_percent(interval=None))}

    def get_disk(self) -> Dict[str, Any]:
        if psutil is None:
            return {"used_percent": 0, "total_gb": 0, "used_gb": 0, "free_gb": 0}
        usage = psutil.disk_usage("/")
        total_gb = round(usage.total / (1024 ** 3), 2)
        used_gb = round(usage.used / (1024 ** 3), 2)
        free_gb = round(usage.free / (1024 ** 3), 2)
        return {
            "used_percent": int(usage.percent),
            "total_gb": total_gb,
            "used_gb": used_gb,
            "free_gb": free_gb,
        }

    def get_system_status(self) -> Dict[str, Any]:
        status = {
            "battery": self.get_battery(),
            "ram": self.get_ram(),
            "cpu": self.get_cpu(),
            "disk": self.get_disk(),
        }
        if psutil is not None:
            try:
                status["uptime_seconds"] = int(psutil.boot_time())
                status["network"] = {
                    "bytes_sent": int(psutil.net_io_counters().bytes_sent),
                    "bytes_recv": int(psutil.net_io_counters().bytes_recv),
                }
            except Exception:
                pass
        return status

    def get_status_summary(self) -> Dict[str, Any]:
        return {
            "battery": self.get_battery(),
            "ram": self.get_ram(),
            "cpu": self.get_cpu(),
            "disk": self.get_disk(),
        }

    def set_volume(self, value: Any) -> bool:
        try:
            numeric = int(float(str(value).strip()))
        except (TypeError, ValueError):
            return False
        self.last_volume = max(0, min(100, numeric))
        self._set_windows_volume(self.last_volume)
        return True

    def get_volume(self) -> int:
        return max(0, min(100, int(self.last_volume)))

    def mute_volume(self) -> bool:
        self._muted_volume = self.get_volume()
        self.last_volume = 0
        return self._set_windows_volume(0)

    def unmute_volume(self) -> bool:
        restore = self._muted_volume if self._muted_volume is not None else max(1, self.get_volume())
        self.last_volume = max(0, min(100, restore))
        return self._set_windows_volume(self.last_volume)

    def _default_screenshot_path(self, save: bool = False) -> str:
        if save:
            directory = os.path.join(os.path.expanduser("~"), "Pictures", "Dhruva Screenshots")
            os.makedirs(directory, exist_ok=True)
            stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            return os.path.join(directory, f"dhruva_{stamp}.png")
        fd, path = tempfile.mkstemp(prefix="dhruva_screen_", suffix=".png")
        os.close(fd)
        return path

    def take_screenshot(self, save: bool = False, target_path: Optional[str] = None) -> Optional[str]:
        try:
            import pyautogui
        except ImportError:
            return None
        final_path = target_path or self._default_screenshot_path(save=save)
        os.makedirs(os.path.dirname(final_path) or ".", exist_ok=True)
        pyautogui.screenshot(final_path)
        self.last_screenshot = final_path
        return final_path

    def handle_command(self, command: str) -> bool:
        text = self._normalize(command)
        if not text:
            return False

        battery_keywords = ("what is my battery", "battery status", "battery level", "what is my battery percentage", "how much battery")
        ram_keywords = ("what is my ram", "what is my memory", "memory usage", "ram usage", "how much ram am i using", "how much ram")
        cpu_keywords = ("what is my cpu", "cpu usage", "processor usage", "how much cpu am i using", "how much cpu")
        disk_keywords = ("disk usage", "storage usage", "what is my disk", "how much storage do i have", "disk capacity")
        system_status_keywords = ("system status", "what is my system status", "status overview", "how is my system")
        volume_keywords = ("what is the volume", "what is my volume", "volume level")

        if any(keyword in text for keyword in battery_keywords):
            return True
        if any(keyword in text for keyword in ram_keywords):
            return True
        if any(keyword in text for keyword in cpu_keywords):
            return True
        if any(keyword in text for keyword in disk_keywords):
            return True
        if any(keyword in text for keyword in system_status_keywords):
            return True

        if any(keyword in text for keyword in ("mute volume", "mute the volume", "mute", "silence")):
            return self.mute_volume()
        if any(keyword in text for keyword in ("unmute volume", "unmute the volume", "unmute")):
            return self.unmute_volume()
        if any(keyword in text for keyword in volume_keywords):
            return True
        if "set volume" in text or "set the volume" in text:
            value = self._extract_percent(text)
            if value is None:
                if any(keyword in text for keyword in ("mute", "silence")):
                    return self.mute_volume()
                return False
            return self.set_volume(value)
        if any(keyword in text for keyword in ("volume up", "increase volume", "turn up the volume", "louder")):
            return self.set_volume(self.get_volume() + 10)
        if any(keyword in text for keyword in ("volume down", "decrease volume", "turn down the volume", "quieter", "lower volume")):
            return self.set_volume(self.get_volume() - 10)
        if any(keyword in text for keyword in ("screenshot", "take a screenshot", "capture screen")):
            save_flag = "save" in text or "save it" in text or "save screenshot" in text
            return self.take_screenshot(save=save_flag) is not None
        if any(keyword in text for keyword in ("shutdown", "turn off computer", "power off", "shut down")):
            return True
        if any(keyword in text for keyword in ("restart", "reboot computer", "reboot")):
            return True
        if any(keyword in text for keyword in ("lock my computer", "lock screen", "sleep computer", "hibernate computer")):
            return True
        return False


system_control_manager = SystemControlManager()
