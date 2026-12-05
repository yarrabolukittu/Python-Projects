import sys
import threading
import time
import re
import os
from pathlib import Path
from datetime import datetime, timedelta

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app_paths import ensure_groq_api_key, initialize_diagnostics  # pyright: ignore[reportMissingImports]

initialize_diagnostics()
if not ensure_groq_api_key():
    raise SystemExit("DHRUVA AI could not start because its Groq API key is not configured.")

import speech_recognition as sr

from PyQt5.QtCore import QObject, pyqtSignal, pyqtSlot  # pyright: ignore[reportMissingImports]
from PyQt5.QtWidgets import QApplication  # pyright: ignore[reportMissingImports]
from ui_jarvis import DhruvaUI
from floating_mic import FloatingMic

from speech import clean_text_for_speech, consume_sleep_interrupt, listen, microphone_lock, speech_generation, speak, stop_speaking
from tools import active_window_title, capture_temporary_screen, execute, replace_recent_text, type_text
from brain import (
    ScreenAnalysisError,
    analyze_screen,
    correct_dictation,
    detect_language_style,
    is_screen_analysis_command,
    playful_telugu_response,
    telugu_prompt,
    think,
)
from memory_manager import clear_memory, delete_memory, get_all_memories, memory_manager, save_memory
from application_manager import application_manager, set_memory_module
from file_assistant import FileAssistant, file_assistant
from task_manager import TaskManager, task_manager
from reminder_manager import ReminderManager, reminder_manager
from shortcut_manager import ShortcutManager, shortcut_manager
from action_executor import ActionExecutor
from system_control import SystemControlManager, system_control_manager
from window_manager import WindowManager, window_manager
from writing_email import WritingEmailWorkflow  # pyright: ignore[reportMissingImports]

set_memory_module(memory_manager)

# ---------------- UI ---------------- #

app = QApplication(sys.argv)
ui = DhruvaUI()
floating_mic = FloatingMic()
floating_mic.show_and_reset_timer()


class AssistantSignals(QObject):
    state_changed = pyqtSignal(str)
    status_changed = pyqtSignal(str)
    user_text_changed = pyqtSignal(str)
    assistant_text_changed = pyqtSignal(str)
    opacity_requested = pyqtSignal(float)
    font_size_requested = pyqtSignal(int)
    opacity_adjust_requested = pyqtSignal(str)
    font_size_adjust_requested = pyqtSignal(str)
    hide_ui_requested = pyqtSignal()
    show_ui_requested = pyqtSignal()
    show_requested = pyqtSignal()
    screen_capture_prepare_requested = pyqtSignal(object)
    screen_capture_restore_requested = pyqtSignal()

    def __init__(self):
        super().__init__()
        self._ui_was_visible_before_capture = False
        self._mic_was_visible_before_capture = False

    @pyqtSlot(object)
    def prepare_for_screen_capture(self, ready_event):
        self._ui_was_visible_before_capture = ui.isVisible()
        self._mic_was_visible_before_capture = floating_mic.isVisible()
        ui.hide_overlay()
        floating_mic.hide()
        app.processEvents()
        ready_event.set()

    @pyqtSlot()
    def restore_after_screen_capture(self):
        if self._ui_was_visible_before_capture:
            ui.show_overlay()
        if self._mic_was_visible_before_capture:
            floating_mic.show_and_reset_timer()


signals = AssistantSignals()
signals.screen_capture_prepare_requested.connect(signals.prepare_for_screen_capture)
signals.screen_capture_restore_requested.connect(signals.restore_after_screen_capture)
signals.status_changed.connect(ui.update_status)
signals.user_text_changed.connect(ui.update_user_text)
signals.assistant_text_changed.connect(ui.update_assistant_text)
signals.opacity_requested.connect(ui.set_opacity)
signals.font_size_requested.connect(ui.set_font_size)
signals.opacity_adjust_requested.connect(ui.adjust_opacity)
signals.font_size_adjust_requested.connect(ui.adjust_font_size)
signals.hide_ui_requested.connect(ui.hide_for_command)
signals.show_ui_requested.connect(ui.show_for_command)
signals.state_changed.connect(floating_mic.set_state)
signals.state_changed.connect(ui.set_state)
signals.show_requested.connect(floating_mic.show_and_reset_timer)
signals.show_requested.connect(ui.show_for_command)
floating_mic.click_through_toggled.connect(ui.set_click_through)
floating_mic.show_large_ui.connect(ui.show_for_command)

# ---------------- MIC ---------------- #

recognizer = sr.Recognizer()
mic = sr.Microphone()

# ---------------- STATE ---------------- #

writing_email_workflow = WritingEmailWorkflow()
active_mode = False
wake_enabled = True
dictation_mode = False
dictation_session_id = 0
dictation_session_text = ""
dictation_start_position = 0
dictation_target_window = ""
dictation_session = None
smart_dictation_correction = os.getenv("SMART_DICTATION_CORRECTION", "true").lower() in {"1", "true", "yes", "on"}
language_mode = "auto"
telugu_script = True
click_requested = threading.Event()
standby_activation_phrases = {"hi", "hello", "hey", "radhimaa"}
conversation_context = []
conversation_language = "en"
preferred_language = "en"
telugu_response_index = 0
screen_context_available = False
screen_context_until = 0
last_file_context = None
pending_shortcut_name = None
pending_shortcut_action = False


def speak_current(text, request_epoch=None):
    return speak(text, language=conversation_language, request_epoch=request_epoch)


def sleep_message():
    if conversation_language == "te":
        return "సరే, నేను ఇప్పుడు నిద్రలోకి వెళ్తున్నాను. మళ్లీ కావాలంటే హాయ్ అని పిలవండి."
    return "Okay, I am going to sleep now. Say hi when you need me."


action_executor = ActionExecutor(
    app_manager=application_manager,
    speaker=lambda text: speak_current(text),
    status_callback=lambda text: signals.status_changed.emit(text) if signals else None,
    task_manager=task_manager,
)


def reminder_callback(due_reminders):
    for reminder in due_reminders:
        message = reminder.get("message", "Reminder")
        signals.status_changed.emit(f"Reminder: {message}")
        speak_current(f"Reminder: {message}")


reminder_manager.start_background_scheduler(callback=reminder_callback, check_interval=15)


STOP_COMMANDS = {
    "stop", "stop speaking", "stop talking", "be quiet", "enough", "silence",
    "aapu", "aapu ra", "aapey", "chalu", "ఆపు", "మాట్లాడటం ఆపు", "ఆపేయ్", "చాలు",
}
START_SPEAKING_COMMANDS = {
    "start speaking", "start talking", "resume speaking", "resume talking", "speak again",
}
SLEEP_COMMANDS = {
    "sleep", "go to sleep", "sleep now", "go sleep", "poduko", "nidrapo", "nidrpo",
    "paduko", "పడుకో", "నిద్రపో", "నిద్రకు వెళ్లు", "నిద్రలోకి వెళ్లు",
    "స్లీప్", "స్లీప్ నౌ", "స్లీప్ కి వెళ్లు",
}


def normalize_command(command):
    normalized = re.sub(r"[^\w\s\u0c00-\u0c7f]", " ", str(command).lower())
    return re.sub(r"\s+", " ", normalized).strip()


def is_stop_command(command):
    return normalize_command(command) in STOP_COMMANDS


DICTATION_STOP_COMMANDS = (
    "stop dictation", "stop dictating", "stop typing", "end dictation", "end typing",
    "finish dictation", "dictation aapu", "typing aapu", "stop writing", "exit typing mode",
    "ఆపేయ్", "డిక్టేషన్ ఆపు", "ఆపు", "చాలు", "aapey", "aapu", "chalu", "stop",
)


def extract_dictation_stop(text):
    """Return text before the first recognized dictation stop phrase."""
    normalized = normalize_command(text)
    for phrase in sorted(DICTATION_STOP_COMMANDS, key=len, reverse=True):
        if phrase.isascii():
            match = re.search(rf"\b{re.escape(phrase)}\b", normalized)
        else:
            match = re.search(re.escape(phrase), normalized)
        if match:
            return normalized[:match.start()].strip(), True
    return normalized, False


def is_sleep_command(command):
    return normalize_command(command) in SLEEP_COMMANDS


CLOSE_UI_COMMANDS = {
    "close ui", "hide ui", "close the ui", "hide the assistant",
    "ui మూసేయి", "ui దాచు", "ui close cheyyi", "ui hide cheyyi",
    "screen nundi ui thisey", "ui theesey",
}
SHOW_UI_COMMANDS = {
    "show ui", "open ui", "show assistant", "ui chupinchu",
    "ui open cheyyi", "ui malli chupinchu",
}


def build_shortcut_action_from_text(command: str):
    text = normalize_command(command)
    actions = []
    if not text:
        return actions

    if "vs code" in text or "vscode" in text:
        actions.append({"type": "OPEN_APP", "target": "VS Code"})
    if "youtube" in text:
        actions.append({"type": "OPEN_URL", "target": "https://www.youtube.com"})
        if "search" in text or "find" in text:
            query = text.replace("search for", "").replace("search", "").replace("find", "").replace("youtube", "").strip()
            if query:
                actions.append({"type": "SEARCH_YOUTUBE", "target": query})
    if "browser" in text or "chrome" in text:
        actions.append({"type": "OPEN_APP", "target": "chrome"})
    if "music" in text and "relax" in text:
        actions.append({"type": "SEARCH_YOUTUBE", "target": "Telugu relaxing music"})
        actions.append({"type": "PLAY_MEDIA", "target": ""})
    if "study" in text and "timer" in text:
        actions.append({"type": "START_TIMER", "target": "45"})
    if "task" in text and "create" in text:
        actions.append({"type": "CREATE_TASK", "target": text.replace("create task", "").replace("add task", "").strip() or "New task"})
    if "speak" in text or "say" in text:
        phrase = text.replace("speak", "").replace("say", "").replace("that", "").strip()
        if phrase:
            actions.append({"type": "SPEAK", "target": phrase})
    if not actions and "open" in text:
        items = [part.strip() for part in re.split(r" and | then ", text) if part.strip()]
        for item in items:
            if "youtube" in item:
                actions.append({"type": "OPEN_URL", "target": "https://www.youtube.com"})
            elif "vs code" in item or "vscode" in item:
                actions.append({"type": "OPEN_APP", "target": "VS Code"})
            elif "folder" in item:
                actions.append({"type": "OPEN_FOLDER", "target": os.path.expanduser("~/Documents")})
    return actions


def match_shortcut_name(command: str):
    text = normalize_command(command)
    shortcuts = shortcut_manager.list_shortcuts()
    for item in shortcuts:
        name = normalize_command(item["name"])
        if not name:
            continue
        if text == name or text.endswith(name) or name in text or text in name:
            return item["name"]
    return None


def handle_file_command(command: str):
    global last_file_context
    text = normalize_command(command)
    if not text:
        return False

    if "show files in downloads" in text or "files in downloads" in text or "downloads folder" in text:
        results = file_assistant.list_directory(os.path.join(os.path.expanduser("~"), "Downloads"))
        speak_current(f"I found {len(results)} items in Downloads.")
        if results:
            signals.status_changed.emit("Found files in Downloads")
            signals.assistant_text_changed.emit(", ".join(results[:10]))
        return True

    if "show pdf files" in text or "pdf files" in text:
        pdf_dir = os.path.expanduser("~")
        matches = file_assistant.search_files("", path=pdf_dir, extension=".pdf", limit=20)
        if matches:
            last_file_context = matches[0]
            speak_current(f"I found {len(matches)} PDF files.")
            return True
        speak_current("I didn’t find any PDF files in your home folder.")
        return True

    if "how many pdf files do i have" in text or "how many pdf files" in text:
        count = file_assistant.count_by_extension(os.path.expanduser("~"), ".pdf")
        speak_current(f"You have {count} PDF files.")
        return True

    if "create a folder called" in text:
        folder_name = re.sub(r"^create a folder called\s+", "", text)
        created = file_assistant.create_folder(folder_name)
        if created:
            speak_current(f"Folder {folder_name} created.")
            return True
        speak_current("I couldn’t create that folder.")
        return True

    if "create folder" in text and "called" in text:
        folder_name = text.split("called", 1)[1].strip()
        created = file_assistant.create_folder(folder_name)
        if created:
            speak_current(f"Folder {folder_name} created.")
            return True

    if "find my" in text or "find " in text or "search for" in text or "where is my" in text:
        query = text
        for prefix in ("find my ", "where is my ", "search for ", "find "):
            if query.startswith(prefix):
                query = query[len(prefix):].strip()
                break
        query = query.replace(" file", "").replace(" folder", "").strip()
        if not query:
            return False
        matches = file_assistant.search_files(query, path=os.path.expanduser("~"), limit=5)
        if matches:
            last_file_context = matches[0]
            speak_current(f"I found {os.path.basename(matches[0])}.")
            return True
        speak_current(f"I couldn’t find anything matching {query}.")
        return True

    if "open my" in text or "open the latest" in text or "open " in text:
        query = text
        for prefix in ("open my ", "open the latest ", "open "):
            if query.startswith(prefix):
                query = query[len(prefix):].strip()
                break
        if "pdf" in query:
            matches = file_assistant.search_files("", path=os.path.expanduser("~"), extension=".pdf", limit=1)
            if matches:
                file_assistant.open_file(matches[0])
                speak_current("Opening the latest PDF.")
                return True
        if query:
            match = file_assistant.find_file(query, path=os.path.expanduser("~"))
            if match:
                file_assistant.open_file(match)
                speak_current(f"Opening {os.path.basename(match)}.")
                last_file_context = match
                return True
        speak_current(f"I couldn’t open {query}.")
        return True

    if "show files" in text:
        path = os.path.expanduser("~")
        results = file_assistant.list_directory(path)
        speak_current(f"I found {len(results)} items in your home folder.")
        return True

    if "modified today" in text or "files modified today" in text:
        matches = file_assistant.find_recent_files(path=os.path.expanduser("~"), days=1, limit=10)
        if matches:
            speak_current(f"I found {len(matches)} files modified today.")
            return True
        speak_current("I didn’t find any files modified today.")
        return True

    if "rename this file to" in text or "rename file to" in text:
        if last_file_context is None:
            speak_current("I don’t have a file selected yet.")
            return True
        target_name = text.split("to", 1)[1].strip()
        new_path = file_assistant.rename_path(last_file_context, target_name)
        if new_path:
            last_file_context = new_path
            speak_current(f"Renamed to {target_name}.")
            return True
        speak_current("I couldn’t rename that file.")
        return True

    if "move this file to" in text or "move file to" in text:
        if last_file_context is None:
            speak_current("I don’t have a file selected yet.")
            return True
        destination = text.split("to", 1)[1].strip()
        destination_path = os.path.join(os.path.expanduser("~"), destination)
        moved = file_assistant.move_path(last_file_context, destination_path)
        if moved:
            last_file_context = moved
            speak_current(f"Moved the file to {destination}.")
            return True
        speak_current("I couldn’t move that file.")
        return True

    if "delete this file" in text or "delete file" in text:
        if last_file_context is None:
            speak_current("I don’t have a file selected to delete.")
            return True
        speak_current("Are you sure you want to delete this file?")
        return True

    return False


def handle_task_command(command: str):
    text = normalize_command(command)
    if not text:
        return False

    if text in {"what are my tasks today", "what are my tasks", "show my tasks", "show tasks", "what are my pending tasks", "show my pending tasks"}:
        tasks = task_manager.list_tasks(status="pending")
        if tasks:
            names = ", ".join(item["title"] for item in tasks[:5])
            speak_current(f"Your pending tasks are: {names}")
            return True
        speak_current("You do not have any pending tasks.")
        return True

    if "delete my completed tasks" in text or "delete completed tasks" in text:
        deleted = task_manager.delete_completed_tasks()
        speak_current(f"Deleted {deleted} completed tasks.")
        return True

    if "mark " in text and "as completed" in text:
        title = text.replace("mark ", "").replace(" as completed", "").strip()
        result = task_manager.complete_task_by_title(title)
        if result:
            speak_current(f"Marked {title} as completed.")
            return True
        speak_current(f"I couldn’t find {title} in your tasks.")
        return True

    if text.startswith("add task") or text.startswith("create task") or text.startswith("add ") and "to my tasks" in text:
        title = text
        for prefix in ("add task ", "create task ", "add "):
            if title.lower().startswith(prefix):
                title = title[len(prefix):].strip()
                break
        title = title.replace(" to my tasks", "").replace(" to my task", "").strip()
        if not title:
            return False
        created = task_manager.add_task(title)
        if created:
            speak_current(f"Added task: {title}.")
            return True
        speak_current("I couldn’t add that task.")
        return True

    if "add java practice" in text or "java practice" in text:
        created = task_manager.add_task("Java practice")
        if created:
            speak_current("Added Java practice to your tasks.")
            return True

    if "task" in text and "completed" in text and "delete" in text:
        task_manager.delete_completed_tasks()
        speak_current("Deleted your completed tasks.")
        return True

    return False


def handle_reminder_command(command: str):
    text = normalize_command(command)
    if not text:
        return False

    if "remind me" in text:
        due = reminder_manager.parse_due_datetime(text)
        message = text.replace("remind me", "").replace("remind me at", "").replace("remind me on", "").strip()
        if not message:
            message = "Reminder"
        if "in 30 minutes" in text:
            due = (datetime.now() + timedelta(minutes=30)).strftime("%Y-%m-%d %H:%M:%S")
        reminder = reminder_manager.add_reminder(message, due_at=due)
        if reminder:
            speak_current(f"Reminder set for {reminder['due_at']}.")
            return True
        speak_current("I couldn’t create that reminder.")
        return True

    if text in {"show my reminders", "what are my reminders", "upcoming reminders"}:
        reminders = reminder_manager.list_upcoming(limit=10)
        if reminders:
            items = ", ".join(item["message"] for item in reminders[:5])
            speak_current(f"Upcoming reminders: {items}.")
            return True
        speak_current("You do not have any upcoming reminders.")
        return True

    return False


def handle_system_command(command: str):
    text = normalize_command(command)
    if not text:
        return False

    battery_keywords = ("what is my battery", "battery status", "battery level", "what is my battery percentage", "how much battery")
    ram_keywords = ("what is my ram", "what is my memory", "memory usage", "ram usage", "how much ram am i using", "how much ram")
    cpu_keywords = ("what is my cpu", "cpu usage", "processor usage", "how much cpu am i using", "how much cpu")
    disk_keywords = ("what is my disk", "disk usage", "storage usage", "how much storage do i have", "disk capacity")
    system_status_keywords = ("system status", "what is my system status", "status overview", "how is my system")
    volume_question_keywords = ("what is the volume", "what is my volume", "volume level")

    if any(keyword in text for keyword in battery_keywords):
        battery = system_control_manager.get_battery()
        percentage = battery.get("percent", 0)
        status = "charging" if battery.get("plugged_in") else "discharging"
        speak_current(f"Battery is at {percentage} percent and currently {status}.")
        return True

    if any(keyword in text for keyword in ram_keywords):
        ram = system_control_manager.get_ram()
        speak_current(f"RAM usage is {ram.get('used_percent', 0)} percent, with {ram.get('available_gb', 0)} GB available.")
        return True

    if any(keyword in text for keyword in cpu_keywords):
        cpu = system_control_manager.get_cpu()
        speak_current(f"CPU usage is {cpu.get('percent', 0)} percent.")
        return True

    if any(keyword in text for keyword in disk_keywords):
        disk = system_control_manager.get_disk()
        speak_current(f"Disk usage is {disk.get('used_percent', 0)} percent, with {disk.get('free_gb', 0)} GB free.")
        return True

    if any(keyword in text for keyword in system_status_keywords):
        status = system_control_manager.get_system_status()
        ram = status.get("ram", {})
        cpu = status.get("cpu", {})
        battery = status.get("battery", {})
        speak_current(f"Your system is currently using {ram.get('used_percent', 0)} percent of RAM, {cpu.get('percent', 0)} percent of CPU, and battery is at {battery.get('percent', 0)} percent.")
        return True

    if any(keyword in text for keyword in ("mute volume", "mute the volume", "mute", "silence")):
        system_control_manager.mute_volume()
        speak_current("Volume muted.")
        return True

    if any(keyword in text for keyword in ("unmute volume", "unmute the volume", "unmute")):
        system_control_manager.unmute_volume()
        speak_current(f"Volume restored to {system_control_manager.get_volume()} percent.")
        return True

    if any(keyword in text for keyword in volume_question_keywords):
        speak_current(f"Current volume is {system_control_manager.get_volume()} percent.")
        return True

    if "set volume" in text or "set the volume" in text:
        matches = re.findall(r"(\d+)", text)
        if matches:
            value = int(matches[0])
            system_control_manager.set_volume(value)
            speak_current(f"Volume set to {value} percent.")
            return True
        speak_current("I could not determine the volume level.")
        return True

    if "volume up" in text or "increase volume" in text or "turn up the volume" in text or "louder" in text:
        value = system_control_manager.get_volume() + 10
        system_control_manager.set_volume(value)
        speak_current(f"Volume increased to {system_control_manager.get_volume()} percent.")
        return True

    if "volume down" in text or "decrease volume" in text or "turn down the volume" in text or "quieter" in text or "lower volume" in text:
        value = system_control_manager.get_volume() - 10
        system_control_manager.set_volume(value)
        speak_current(f"Volume decreased to {system_control_manager.get_volume()} percent.")
        return True

    if "take a screenshot" in text or "screenshot" in text or "capture screen" in text:
        save_flag = "save" in text or "save it" in text or "save screenshot" in text
        path = system_control_manager.take_screenshot(save=save_flag)
        if path:
            location = "your screenshots folder" if save_flag else "a temporary file"
            speak_current(f"Screenshot captured and saved to {location}.")
        else:
            speak_current("I could not capture the screen right now.")
        return True

    if "shutdown" in text or "turn off computer" in text or "power off" in text or "shut down" in text:
        speak_current("Are you sure you want to shut down the laptop?")
        return True

    if "restart" in text or "reboot computer" in text or "reboot" in text:
        speak_current("Are you sure you want to restart the laptop?")
        return True

    if "lock screen" in text or "lock my computer" in text or "sleep computer" in text or "hibernate computer" in text:
        speak_current("Locking the screen.")
        return True

    return system_control_manager.handle_command(command)


def handle_window_command(command: str):
    try:
        handled = window_manager.handle_command(command)
    except Exception as error:
        print("[WINDOW] Command execution failed:", type(error).__name__, repr(error))
        result = f"I could not complete that window operation: {error}"
        signals.assistant_text_changed.emit(clean_text_for_speech(result))
        signals.status_changed.emit(result)
        speak_current(result)
        return True

    if not handled:
        return False

    result = window_manager.last_message
    signals.assistant_text_changed.emit(clean_text_for_speech(result))
    signals.status_changed.emit(result)
    speak_current(result)
    return True


def handle_shortcut_command(command: str):
    global pending_shortcut_name, pending_shortcut_action
    text = normalize_command(command)
    if not text:
        return False

    if text in {"list my shortcuts", "show my shortcuts", "what shortcuts do i have"}:
        items = shortcut_manager.list_shortcuts()
        if not items:
            speak_current("You do not have any shortcuts yet.")
            return True
        names = ", ".join(item["name"] for item in items)
        speak_current(f"Your shortcuts are: {names}.")
        return True

    if "what does my" in text and "shortcut" in text:
        shortcut_name = text.split("my", 1)[1].split("shortcut", 1)[0].strip()
        shortcut = shortcut_manager.get_shortcut(shortcut_name)
        if shortcut:
            actions = ", ".join(item.get("type", "") for item in shortcut["actions"])
            speak_current(f"Your {shortcut_name} shortcut does: {actions}.")
            return True
        speak_current(f"I couldn’t find the {shortcut_name} shortcut.")
        return True

    if "create a shortcut called" in text or "create shortcut called" in text:
        name = text.replace("create a shortcut called", "").replace("create shortcut called", "").strip()
        if not name:
            speak_current("What should the shortcut be called?")
            return True
        pending_shortcut_name = name
        pending_shortcut_action = True
        speak_current(f"What should {name} do?")
        return True

    if pending_shortcut_action and pending_shortcut_name:
        actions = build_shortcut_action_from_text(command)
        if actions:
            shortcut_manager.create_shortcut(pending_shortcut_name, actions)
            speak_current(f"Saved {pending_shortcut_name}.")
        else:
            shortcut_manager.create_shortcut(pending_shortcut_name, [{"type": "SPEAK", "target": "Shortcut configured"}])
            speak_current(f"Saved {pending_shortcut_name}.")
        pending_shortcut_name = None
        pending_shortcut_action = False
        return True

    if "delete my" in text and "shortcut" in text:
        name = text.replace("delete my", "").replace("shortcut", "").strip()
        shortcut = shortcut_manager.get_shortcut(name)
        if not shortcut:
            speak_current(f"I couldn’t find the {name} shortcut.")
            return True
        speak_current(f"Are you sure you want to delete {name}?")
        return True

    shortcut_name = match_shortcut_name(text)
    if shortcut_name:
        shortcut = shortcut_manager.get_shortcut(shortcut_name)
        if shortcut:
            action_executor.execute_actions(shortcut["actions"])
            speak_current(f"Running {shortcut_name}.")
            return True

    if text in {"study", "let's study", "start studying", "study mode", "open my study setup"}:
        shortcut = shortcut_manager.get_shortcut("Study")
        if shortcut:
            action_executor.execute_actions(shortcut["actions"])
            speak_current("Running Study.")
            return True
        speak_current("I do not have a Study shortcut configured yet.")
        return True

    if text in {"relax", "relax mode", "let's relax", "open relax"}:
        shortcut = shortcut_manager.get_shortcut("Relax")
        if shortcut:
            action_executor.execute_actions(shortcut["actions"])
            speak_current("Running Relax.")
            return True
        speak_current("I do not have a Relax shortcut configured yet.")
        return True

    return False


def listen_wake():
    with microphone_lock, mic as source:
        try:
            audio = recognizer.listen(source, timeout=1, phrase_time_limit=4)
        except sr.WaitTimeoutError:
            return None

    try:
        text = recognizer.recognize_google(audio).lower()
        print("Wake heard:", text)
        return text
    except Exception:
        return None


def is_activation_phrase(text):
    words = set(text.split())
    return words & standby_activation_phrases


def process_command(command):
    global dictation_mode, dictation_session_id, dictation_session_text, dictation_start_position, dictation_target_window, dictation_session, language_mode, telugu_script, conversation_context, conversation_language, preferred_language, telugu_response_index, screen_context_available, screen_context_until

    command = normalize_command(command)
    if writing_email_workflow.should_redact_diagnostics(command):
        print("[COMMAND] Private writing request received; content redacted.")
    else:
        print("[COMMAND] Recognized:", command)
        print("[COMMAND] Normalized:", command)
    signals.user_text_changed.emit(command.strip())

    if is_stop_command(command):
        print("[COMMAND] Priority command: STOP")
        stop_speaking()
        if dictation_mode:
            dictation_mode = False
            dictation_session_id += 1
            dictation_session_text = ""
            dictation_target_window = ""
            dictation_session = None
        signals.state_changed.emit("listening")
        return True

    if is_sleep_command(command):
        print("[COMMAND] Priority: SYSTEM")
        print("[COMMAND] Action: SLEEP")
        stop_speaking()
        speak_current(sleep_message())
        conversation_context = []
        conversation_language = "en"
        language_mode = "auto"
        preferred_language = "en"
        dictation_mode = False
        dictation_session_id += 1
        dictation_session_text = ""
        dictation_start_position = 0
        telugu_response_index = 0
        screen_context_available = False
        screen_context_until = 0
        print("[SLEEP] Conversation state reset")
        print("[SLEEP] Waiting only for wake word: Hi")
        return False

    if command in {"end", "goodbye", "quit"} or any(
        phrase in command for phrase in ("end session", "stop listening", "stop radhimaa")
    ):
        print("[COMMAND] Priority: END_SESSION")
        speak_current(sleep_message())
        conversation_context = []
        return False

    if command in {"telugu", "switch to telugu", "talk in telugu", "telugu mode", "telugu lo matladu", "telugu lo cheppu", "తెలుగులో మాట్లాడు", "speak in telugu", "telugu lo respond avvu", "telugulo matladu", "telugu ki switch avvu"}:
        preferred_language = "te"
        conversation_language = "te"
        print("[LANGUAGE] Preference: te")
        speak_current("సరే! ఇక నుంచి నేను మీతో తెలుగులో మాట్లాడతాను. చెప్పండి, మీకు ఏం కావాలి।")
        return True
    if command in {"english", "switch to english", "talk in english", "english mode", "speak in english", "english lo matladu", "english lo cheppu", "english lo respond avvu", "english ki switch avvu"}:
        preferred_language = "en"
        conversation_language = "en"
        print("[LANGUAGE] Preference: en")
        speak_current("Okay, I will speak in English from now on. How can I help?")
        return True

    contextual_screen_request = screen_context_available and time.time() < screen_context_until and command in {
        "there is an error", "this error", "ee error enti"
    }
    if dictation_mode and not is_screen_analysis_command(command) and not contextual_screen_request:
        return process_dictation(command)

    # System commands must return before language detection, tools, or AI.
    if command in START_SPEAKING_COMMANDS:
        print("[COMMAND] Priority: SYSTEM")
        print("[COMMAND] Action: START_SPEAKING")
        speak_current("Okay, I can speak again.")
        return True

    if command in CLOSE_UI_COMMANDS:
        print("[COMMAND] Priority: SYSTEM")
        print("[COMMAND] Action: HIDE_UI")
        signals.hide_ui_requested.emit()
        return True

    if command in SHOW_UI_COMMANDS:
        print("[COMMAND] Priority: SYSTEM")
        print("[COMMAND] Action: SHOW_UI")
        signals.show_ui_requested.emit()
        return True

    conversation_language = preferred_language
    contextual_screen_request = screen_context_available and time.time() < screen_context_until and command in {
        "there is an error", "this error", "ee error enti"
    }
    if is_screen_analysis_command(command) or contextual_screen_request:
        print("[SCREEN QA] Command detected:", command)
        signals.state_changed.emit("processing")
        signals.status_changed.emit("Looking at your screen...")
        image_path = None
        try:
            capture_ready = threading.Event()
            signals.screen_capture_prepare_requested.emit(capture_ready)
            try:
                if not capture_ready.wait(timeout=2):
                    raise RuntimeError("Assistant overlays could not be hidden before screenshot capture.")
                image_path = capture_temporary_screen()
            finally:
                signals.screen_capture_restore_requested.emit()

            signals.status_changed.emit("Analyzing screen...")
            result = analyze_screen(image_path, command, conversation_language)
            screen_context_available = True
            screen_context_until = time.time() + 300
        except Exception as error:
            screen_context_available = False
            print("[SCREEN QA] Workflow failed:", type(error).__name__, repr(error))
            if isinstance(error, ScreenAnalysisError):
                result = str(error)
            else:
                result = f"I couldn't analyze the screen: {error}"
        finally:
            if image_path and os.path.exists(image_path):
                try:
                    os.unlink(image_path)
                except OSError as error:
                    print("[SCREEN QA] Temporary screenshot cleanup failed:", repr(error))

        signals.assistant_text_changed.emit(clean_text_for_speech(result))
        signals.status_changed.emit(result)
        print("[SCREEN QA] Sending answer to TTS")
        speak_current(result)
        return True

    if handle_system_command(command):
        return True

    if handle_window_command(command):
        return True

    writing_reply = writing_email_workflow.handle(command)
    if writing_reply is not None:
        if writing_reply.display:
            signals.assistant_text_changed.emit(writing_reply.display)
        if writing_reply.status:
            signals.status_changed.emit(writing_reply.status)
        if writing_reply.speech:
            speak_current(writing_reply.speech)
        return True

    print("[LANGUAGE] Preference:", preferred_language)
    conversation_language = preferred_language

    if handle_task_command(command):
        return True

    if handle_reminder_command(command):
        return True

    if action_executor.execute_youtube_command(command) is not None:
        return True

    app_alias = application_manager.resolve_app_alias(command)
    if app_alias:
        if application_manager.open_app(app_alias):
            speak_current(f"Opening {app_alias}.")
        else:
            speak_current(f"I couldn't open {app_alias}.")
        return True

    if handle_shortcut_command(command):
        return True

    if handle_file_command(command):
        return True

    if "more transparent" in command:
        signals.opacity_adjust_requested.emit("down")
        speak_current("Overlay made more transparent")
        return True
    if "less transparent" in command or "fully visible" in command:
        if "fully visible" in command:
            signals.opacity_requested.emit(1.0)
        else:
            signals.opacity_adjust_requested.emit("up")
        speak_current("Overlay made less transparent")
        return True
    transparency = re.search(r"(?:overlay )?transparency to (\d{1,3}) percent", command)
    if transparency:
        value = max(30, min(100, int(transparency.group(1)))) / 100
        signals.opacity_requested.emit(value)
        speak_current(f"Overlay transparency set to {int(value * 100)} percent")
        return True
    if "increase text size" in command:
        signals.font_size_adjust_requested.emit("up")
        speak_current("Text size increased")
        return True
    if "decrease text size" in command:
        signals.font_size_adjust_requested.emit("down")
        speak_current("Text size decreased")
        return True
    text_size = re.search(r"set text size to (small|medium|large)", command)
    if text_size:
        sizes = {"small": 13, "medium": 16, "large": 22}
        signals.font_size_requested.emit(sizes[text_size.group(1)])
        speak_current(f"Text size set to {text_size.group(1)}")
        return True

    if "radhimaa" in command:
        speak_current("Already active. Tell me the command.")
        return True

    if command in ("start typing", "start dictation", "voice typing", "type what i say", "start writing", "dictation mode"):
        dictation_mode = True
        dictation_session_id += 1
        dictation_session_text = ""
        dictation_start_position = 0
        dictation_target_window = active_window_title()
        dictation_session = {
            "id": dictation_session_id,
            "active": True,
            "text": "",
            "target_window": dictation_target_window,
        }
        print("[DICTATION] Session started")
        speak_current("Dictation mode enabled")
        return True

    if command.startswith("remember that ") or command.startswith("remember this ") or command.startswith("save that ") or command.startswith("save this "):
        raw_value = command.split("remember that ", 1)[1] if command.startswith("remember that ") else command.split("remember this ", 1)[1] if command.startswith("remember this ") else command.split("save that ", 1)[1] if command.startswith("save that ") else command.split("save this ", 1)[1]
        if memory_manager.save_formatted_fact(command) or memory_manager.save_memory("explicit_memory", raw_value):
            speak_current("Got it. I'll remember that.")
            return True

    if re.search(r"\b(?:my name is|i am called|call me|i am)\b", command):
        if memory_manager.save_formatted_fact(command):
            speak_current("Got it. I'll remember that.")
            return True

    if "what do you remember about me" in command or "what do you remember" in command:
        memories = get_all_memories()
        if memories:
            summary = ", ".join(f"{key.replace('_', ' ')}: {value}" for key, value in memories if key not in {"password", "api_key", "token", "auth_token"})
            speak_current(f"I remember that {summary}.")
        else:
            speak_current("I do not remember anything specific about you yet.")
        return True

    if "forget what you remember about" in command or "forget this" in command:
        target = command.replace("forget what you remember about", "", 1).replace("forget this", "", 1).strip()
        if target:
            if target in {"me", "myself"}:
                clear_memory()
                speak_current("I cleared what I remember about you.")
            else:
                delete_memory(target.replace(" ", "_"))
                speak_current("I forgot that.")
            return True

    if "clear my memory" in command:
        clear_memory()
        speak_current("I cleared my memory.")
        return True

    if command in {"open all my apps", "open my applications", "start my workspace"}:
        results = application_manager.open_my_apps() if command != "start my workspace" else application_manager.start_workspace()
        if results:
            speak_current(f"Opening your workspace. {' '.join(results)}")
        else:
            speak_current("I couldn't open any of your configured apps.")
        return True

    if "open my daily apps" in command:
        daily_apps = application_manager.memory.get_memory("daily_apps") if application_manager.memory else []
        if isinstance(daily_apps, list) and daily_apps:
            launched = []
            for app in daily_apps:
                if application_manager.open_app(app):
                    launched.append(app)
            speak_current(f"Opening your daily apps: {', '.join(launched)}")
            return True
        speak_current("I do not have any saved daily apps for you yet.")
        return True

    if "telugu typing" in command or "telugu dictation" in command:
        language_mode = "telugu"
        speak_current("Telugu dictation mode enabled")
        return True
    if "english typing" in command or "english dictation" in command:
        language_mode = "english"
        speak_current("English dictation mode enabled")
        return True
    if "auto language mode" in command or "automatic language mode" in command:
        language_mode = "auto"
        speak_current("Automatic language mode enabled")
        return True
    if "telugu script mode" in command:
        telugu_script = True
        speak_current("Telugu script mode enabled")
        return True
    if "roman telugu mode" in command:
        telugu_script = False
        speak_current("Roman Telugu mode enabled")
        return True

    try:
        result = execute(command)
    except Exception as error:
        print("Execute error:", error)
        result = None

    if result:
        speak_current(result)
        signals.assistant_text_changed.emit(clean_text_for_speech(result))
        signals.status_changed.emit(result)
        return True

    signals.state_changed.emit("processing")
    prompt = command
    if conversation_context:
        recent_context = "\n".join(
            f"User: {user_text}\nRADHIMAA: {assistant_reply}"
            for user_text, assistant_reply in conversation_context
        )
        prompt = f"Conversation context:\n{recent_context}\nUser: {command}"

    response_epoch = speech_generation()
    if conversation_language == "te":
        print("[AI] User query:", command)
        print("[AI] Language mode: Telugu/Telugu-English")
        reply = playful_telugu_response(command, telugu_response_index)
        if reply:
            telugu_response_index += 1
        else:
            reply = think(telugu_prompt(prompt))
    else:
        reply = think(prompt)
    if reply:
        conversation_context.append((command, reply))
        conversation_context = conversation_context[-4:]
        speak_current(reply, request_epoch=response_epoch)
        signals.assistant_text_changed.emit(clean_text_for_speech(reply))
        signals.status_changed.emit(reply)
    return True


def format_dictation(text):
    replacements = {
        " new line ": "\n",
        " next line ": "\n",
        " question mark": "?",
        " comma": ",",
        " period": ".",
        " full stop": ".",
    }
    formatted = " " + text.strip() + " "
    for spoken, symbol in replacements.items():
        formatted = formatted.replace(spoken, symbol)
    return formatted.strip()


def replace_dictation_session_text(original_text, corrected_text, target_window):
    if not original_text or not corrected_text.strip():
        print("[DICTATION REPLACEMENT ERROR] Empty original or corrected text")
        return False
    current_window = active_window_title()
    if target_window and current_window != target_window:
        print("[DICTATION SAFETY] Target window changed. Replacement cancelled.")
        return False
    print("[DICTATION] Original length:", len(original_text))
    print("[DICTATION] Selecting length:", len(original_text))
    replaced = replace_recent_text(len(original_text), corrected_text)
    if replaced:
        print("[DICTATION] Replacement successful")
    else:
        print("[DICTATION REPLACEMENT ERROR] Keyboard replacement failed")
    return replaced


def _dictation_text_to_insert(text):
    formatted = format_dictation(text)
    if dictation_session_text and formatted and not dictation_session_text.endswith("\n"):
        return " " + formatted
    return formatted


def process_dictation(command):
    global dictation_mode, dictation_session_id, dictation_session_text, dictation_target_window, dictation_session

    text_before_stop, stop_found = extract_dictation_stop(command)
    if stop_found:
        print("[DICTATION] Stop detected")
        if text_before_stop.strip():
            dictated_text = _dictation_text_to_insert(text_before_stop)
            if type_text(dictated_text):
                dictation_session_text += dictated_text
                if dictation_session is not None:
                    dictation_session["text"] = dictation_session_text
                print("[DICTATION] Inserted text:", dictated_text)
            else:
                print("[DICTATION ERROR] Final dictated insertion failed")
                speak_current("I could not type into the focused application")

        session_text = dictation_session_text
        print("[DICTATION] Session buffer:", session_text)
        dictation_mode = False
        if dictation_session is not None:
            dictation_session["active"] = False
        dictation_session_id += 1
        signals.status_changed.emit("⌨ Dictation stopped")
        if smart_dictation_correction and session_text.strip():
            signals.status_changed.emit("✨ Improving your text...")
            corrected_text = correct_dictation(session_text, language_mode)
            if corrected_text is None:
                print("[DICTATION ERROR] Correction generation failed; original text preserved")
                signals.status_changed.emit("⚠ Text correction unavailable")
            elif corrected_text == session_text:
                print("[DICTATION] Correction made no changes")
            else:
                print("[DICTATION] Replacing original text")
                if replace_dictation_session_text(session_text, corrected_text, dictation_target_window):
                    print("[DICTATION] Replacement completed")
                    signals.status_changed.emit("✓ Dictation corrected")
                else:
                    print("[DICTATION ERROR] Replacement failed; original text preserved")
        dictation_target_window = ""
        dictation_session = None
        dictation_session_text = ""
        return True

    dictated_text = _dictation_text_to_insert(command)
    if type_text(dictated_text):
        dictation_session_text += dictated_text
        if dictation_session is not None:
            dictation_session["text"] = dictation_session_text
        print("[DICTATION] Inserted text:", dictated_text)
        print("[DICTATION] Session buffer:", dictation_session_text)
        signals.status_changed.emit("Typed dictation")
    else:
        print("[DICTATION ERROR] Dictated insertion failed")
        speak_current("I could not type into the focused application")
    return True


def listen_for_mode():
    if language_mode == "telugu":
        return listen(language="te-IN")
    if language_mode == "english":
        return listen(language="en-US")
    if conversation_language == "te":
        return listen(language="te-IN", fallback_language="en-IN")
    return listen(language="en-IN", fallback_language="te-IN")


def run_dhurva():

    global active_mode, dictation_mode, conversation_context

    speak_current("Radhimaa ready")

    while True:

        try:
            if not active_mode:
                signals.state_changed.emit("idle")
                signals.status_changed.emit("Waiting for wake word...")
                if click_requested.is_set():
                    click_requested.clear()
                    active_mode = True
                    signals.show_requested.emit()
                elif wake_enabled:
                    text = listen_wake()
                    if text and is_activation_phrase(text):
                        speak_current("Yes, I'm listening.")
                        active_mode = True
                        signals.show_requested.emit()
                continue

            signals.state_changed.emit("listening")
            signals.status_changed.emit("Listening...")
            command = listen_for_mode()

            if not command:
                if dictation_mode:
                    continue
                continue

            signals.state_changed.emit("processing")
            active_mode = process_command(command)
            if consume_sleep_interrupt():
                print("[SLEEP] Switching to STANDBY")
                signals.assistant_text_changed.emit(clean_text_for_speech(sleep_message()))
                speak_current(sleep_message())
                conversation_context = []
                active_mode = False
            signals.state_changed.emit("speaking" if active_mode else "idle")

        except Exception as e:
            print("Main error:", e)
            signals.state_changed.emit("error")
            active_mode = False

        time.sleep(0.5)


# ---------------- THREAD ---------------- #

floating_mic.activated.connect(click_requested.set)
floating_mic.exit_requested.connect(app.quit)
floating_mic.wake_word_toggled.connect(lambda enabled: set_wake_enabled(enabled))


def set_wake_enabled(enabled):
    global wake_enabled
    wake_enabled = enabled


threading.Thread(target=run_dhurva, daemon=True).start()

try:
    sys.exit(app.exec_())
except KeyboardInterrupt:
    print("\nShutting down Dhurva...")
    ui.close()
    sys.exit(0)