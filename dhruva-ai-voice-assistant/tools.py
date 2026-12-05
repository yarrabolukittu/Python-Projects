import webbrowser
import subprocess
import os
import json
import logging
import smtplib
import ssl
import time
import pyautogui
import requests
import re
import tempfile
from email.message import EmailMessage
from urllib.parse import quote_plus
from app_paths import app_data_path, configured_email_credentials
from application_manager import application_manager

YOUTUBE_SCROLL_CLICKS = 12
YOUTUBE_FIRST_RESULT_TABS = 8


def type_text(text):
    """Paste text into the currently focused input without changing focus."""
    import pyperclip

    previous_clipboard = pyperclip.paste()
    try:
        pyperclip.copy(text)
        pyautogui.hotkey("ctrl", "v")
        return True
    except Exception as error:
        print("Typing error:", error)
        return False
    finally:
        try:
            pyperclip.copy(previous_clipboard)
        except Exception:
            pass

def replace_recent_text(character_count, replacement):
    """Replace only the known number of characters immediately before the caret."""
    if character_count <= 0:
        return False
    try:
        pyautogui.keyDown("shift")
        pyautogui.press("left", presses=character_count, interval=0.001)
        pyautogui.keyUp("shift")
        pyautogui.press("backspace")
        return type_text(replacement)
    except Exception as error:
        try:
            pyautogui.keyUp("shift")
        except Exception:
            pass
        print("Text replacement error:", error)
        return False


def focus_window(title):
    import ctypes

    deadline = time.time() + 5
    while time.time() < deadline:
        hwnd = ctypes.windll.user32.FindWindowW(None, title)
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 5)
            ctypes.windll.user32.SetForegroundWindow(hwnd)
            return True
        time.sleep(0.1)
    return False


def close_active_application(application=None):
    """Close a named app or the focused window using its normal close action."""
    import ctypes
    import subprocess

    if application:
        process_names = {
            "chrome": "chrome",
            "notepad": "notepad",
            "vscode": "Code",
            "vs code": "Code",
            "calculator": "CalculatorApp",
        }
        process_name = process_names.get(application)
        if not process_name:
            return False
        result = subprocess.run(
            ["taskkill", "/IM", process_name + ".exe"],
            capture_output=True,
            text=True,
        )
        return result.returncode == 0

    hwnd = ctypes.windll.user32.GetForegroundWindow()
    if not hwnd:
        return False
    ctypes.windll.user32.PostMessageW(hwnd, 0x0010, 0, 0)
    return True


def close_current_tab():
    try:
        pyautogui.hotkey("ctrl", "w")
        return True
    except Exception as error:
        print("Tab close error:", error)
        return False


def active_window_title():
    import ctypes

    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    length = user32.GetWindowTextLengthW(hwnd)
    title = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, title, length + 1)
    return title.value


def is_youtube_active():
    return "youtube" in active_window_title().lower()


def activate_youtube_window():
    import ctypes

    user32 = ctypes.windll.user32
    if is_youtube_active():
        return True

    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def find_window(hwnd, _):
        length = user32.GetWindowTextLengthW(hwnd)
        title = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, title, length + 1)
        if user32.IsWindowVisible(hwnd) and "youtube" in title.value.lower():
            found.append(hwnd)
            return False
        return True

    user32.EnumWindows(find_window, 0)
    if not found:
        return False
    user32.ShowWindow(found[0], 5)
    user32.SetForegroundWindow(found[0])
    time.sleep(0.15)
    return True


def scroll_active_page(direction):
    try:
        if not activate_youtube_window():
            return False
        pyautogui.scroll(YOUTUBE_SCROLL_CLICKS if direction == "up" else -YOUTUBE_SCROLL_CLICKS)
        return True
    except Exception as error:
        print("Scroll error:", error)
        return False


def youtube_key(key, *modifiers):
    if not activate_youtube_window():
        return False
    try:
        if modifiers:
            pyautogui.hotkey(*modifiers, key)
        else:
            pyautogui.press(key)
        return True
    except Exception as error:
        print("YouTube control error:", error)
        return False


def play_youtube_video(video_number=1):
    if video_number < 1 or not activate_youtube_window():
        return False
    try:
        pyautogui.press("home")
        for _ in range(YOUTUBE_FIRST_RESULT_TABS + video_number - 1):
            pyautogui.press("tab")
        pyautogui.press("enter")
        return True
    except Exception as error:
        print("First video error:", error)
        return False


def play_first_youtube_video():
    return play_youtube_video(1)

# ---------------- CONTACT STORAGE ---------------- #

CONTACT_FILE = str(app_data_path("contacts.json"))

def load_contacts():
    try:
        with open(CONTACT_FILE, "r") as f:
            return json.load(f)
    except:
        return {}

def save_contacts(contacts):
    with open(CONTACT_FILE, "w") as f:
        json.dump(contacts, f, indent=4)


# ---------------- WRITE LETTER ---------------- #

def write_to_notepad(text):
    if not isinstance(text, str) or not text:
        raise ValueError("There is no letter text to insert into Notepad.")

    import pyperclip

    from window_manager import window_manager

    if not application_manager.open_app("notepad"):
        raise RuntimeError("I couldn't open Notepad.")

    deadline = time.monotonic() + 10
    focused = False
    while time.monotonic() < deadline:
        try:
            focused = window_manager.focus_window("notepad")
            active_handle = window_manager.get_active_window_handle()
            focused = (
                focused
                and active_handle is not None
                and window_manager._window_app_name(active_handle) == "notepad"
            )
        except Exception as error:
            print(f"[NOTEPAD] Could not focus Notepad ({type(error).__name__}).")
            focused = False

        if focused:
            break
        time.sleep(0.1)

    if not focused:
        raise RuntimeError("Notepad could not be focused; no text was inserted.")

    try:
        previous_clipboard = pyperclip.paste()
    except Exception as error:
        raise RuntimeError("I couldn't access the clipboard; no text was inserted.") from error

    try:
        pyautogui.hotkey("ctrl", "n")
        time.sleep(0.15)
        active_handle = window_manager.get_active_window_handle()
        if (
            active_handle is None
            or window_manager._window_app_name(active_handle) != "notepad"
        ):
            raise RuntimeError("Notepad lost focus; no text was inserted.")

        pyperclip.copy(text)
        pyautogui.hotkey("ctrl", "v")
        time.sleep(0.15)
        active_handle = window_manager.get_active_window_handle()
        if (
            active_handle is None
            or window_manager._window_app_name(active_handle) != "notepad"
        ):
            raise RuntimeError("Notepad lost focus during insertion.")

        verification_marker = "DHRUVA_NOTEPAD_READBACK_PENDING"
        pyperclip.copy(verification_marker)
        pyautogui.hotkey("ctrl", "a")
        pyautogui.hotkey("ctrl", "c")
        expected_text = text.replace("\r\n", "\n")
        verification_deadline = time.monotonic() + 3
        inserted_text = verification_marker
        while time.monotonic() < verification_deadline:
            inserted_text = pyperclip.paste()
            if inserted_text != verification_marker:
                break
            time.sleep(0.05)
        if inserted_text.replace("\r\n", "\n") != expected_text:
            raise RuntimeError("Notepad did not confirm the complete letter insertion.")
        pyautogui.press("right")
        return True
    except Exception as error:
        if isinstance(error, RuntimeError):
            raise
        raise RuntimeError(
            f"I couldn't insert the letter into Notepad ({type(error).__name__})."
        ) from error
    finally:
        try:
            pyperclip.copy(previous_clipboard)
        except Exception as error:
            print(f"[NOTEPAD] Could not restore the clipboard ({type(error).__name__}).")


# ---------------- SCREENSHOT ---------------- #

def take_screenshot():

    path = os.path.join(os.path.expanduser("~"), "Desktop", "dhruva_screenshot.png")

    img = pyautogui.screenshot()
    img.save(path)

    return "Screenshot saved on desktop"


def capture_temporary_screen():
    """Capture and validate the full desktop, including all available monitors."""
    print("[SCREEN QA] Capturing desktop")
    temporary_path = None
    try:
        from PIL import Image, ImageGrab

        image = ImageGrab.grab(all_screens=True)
        width, height = image.size
        if width <= 0 or height <= 0:
            raise ValueError(f"Screenshot has invalid dimensions: {image.size}")
        temporary_file = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
        temporary_path = temporary_file.name
        temporary_file.close()
        image.save(temporary_path, format="PNG")
        with Image.open(temporary_path) as saved_image:
            saved_image.verify()
        if os.path.getsize(temporary_path) <= 0:
            raise ValueError("Screenshot file is empty")
        print("[SCREEN QA] Screenshot captured successfully")
        print(f"[SCREEN QA] Screenshot dimensions: {width}x{height}")
        return temporary_path
    except Exception as error:
        if temporary_path and os.path.exists(temporary_path):
            try:
                os.unlink(temporary_path)
            except OSError as cleanup_error:
                print("[SCREEN QA] Screenshot cleanup failed:", repr(cleanup_error))
        print("[SCREEN QA] Screenshot capture failed:", type(error).__name__, repr(error))
        raise RuntimeError(f"Desktop screenshot capture failed: {error}") from error


# ---------------- WHATSAPP (CTRL+F FIXED) ---------------- #

def send_whatsapp_contact(name, message):
    
    import subprocess
    import pyautogui
    import time

    try:
        print("Opening WhatsApp Desktop...")

        subprocess.Popen(
            "explorer.exe shell:appsFolder\\5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App"
        )

        time.sleep(10)

        # 🔍 Search
        pyautogui.hotkey("ctrl", "f")
        time.sleep(2)

        pyautogui.write(name)
        time.sleep(3)

        pyautogui.press("enter")
        time.sleep(3)

        # 🔥 EXIT SEARCH
        pyautogui.press("esc")
        time.sleep(1)

        # 🔥 MOVE TO MESSAGE BOX USING TAB (KEY FIX)
        for _ in range(5):
            pyautogui.press("tab")
            time.sleep(0.3)

        # 💬 TYPE MESSAGE
        pyautogui.write(message)
        time.sleep(1)

        pyautogui.press("enter")

        return f"Message sent to {name}"

    except Exception as e:
        print("WhatsApp error:", e)
        return "WhatsApp failed"

# ---------------- EMAIL ---------------- #

def _valid_email_address(address):
    return bool(
        isinstance(address, str)
        and re.fullmatch(
            r"[A-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?"
            r"(?:\.[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?)+",
            address.strip(),
            re.IGNORECASE,
        )
    )


def send_email_with_status(receiver, subject, message):
    if not _valid_email_address(receiver):
        return False, "That recipient email address is not valid."
    if not isinstance(subject, str) or not subject.strip() or "\r" in subject or "\n" in subject:
        return False, "The email subject is invalid."
    if not isinstance(message, str) or not message.strip():
        return False, "The email body is empty."

    sender, password = configured_email_credentials()
    if not sender or not password:
        logging.error("[EMAIL] Sender credentials are not configured.")
        return (
            False,
            "Email was not sent. Configure EMAIL_SENDER and EMAIL_APP_PASSWORD in "
            "%APPDATA%\\DHRUVA AI\\config.env. For Gmail, use an app password.",
        )
    if not _valid_email_address(sender):
        return False, "Email was not sent because EMAIL_SENDER is not a valid email address."

    email_message = EmailMessage()
    try:
        email_message["From"] = sender
        email_message["To"] = receiver.strip()
        email_message["Subject"] = subject.strip()
        email_message.set_content(message.strip())
    except (TypeError, ValueError):
        return False, "Email was not sent because the message headers are invalid."

    try:
        with smtplib.SMTP("smtp.gmail.com", 587, timeout=20) as server:
            server.starttls(context=ssl.create_default_context())
            server.login(sender, password)
            refused = server.send_message(email_message)
        if refused:
            logging.error("[EMAIL] SMTP server refused the recipient.")
            return False, "The email provider refused the recipient address."
        return True, "Email sent."
    except smtplib.SMTPAuthenticationError:
        logging.error("[EMAIL] SMTP authentication failed.")
        return False, "Email was not sent. The provider rejected the email credentials."
    except smtplib.SMTPRecipientsRefused:
        logging.error("[EMAIL] SMTP server refused the recipient.")
        return False, "The email provider refused the recipient address."
    except (OSError, smtplib.SMTPException) as error:
        logging.error("[EMAIL] Delivery failed (%s).", type(error).__name__)
        return False, "Email was not sent because the email provider or network failed."


def send_email(receiver, subject, message):
    sent, _status = send_email_with_status(receiver, subject, message)
    return sent


# ---------------- COMMAND EXECUTION ---------------- #

def execute(command):

    command = command.lower()
    command_key = re.sub(r"[^a-z0-9\s]", "", command)
    command_key = re.sub(r"\s+", " ", command_key).strip()

    if re.search(
        r"^\s*(?:(?:please|can you|could you|i want you to|i need you to)\s+)*"
        r"(?:write|draft|compose|send)\b.*\b(?:email|mail)\b",
        command_key,
    ):
        return "I will prepare an email draft for your review before anything is sent."

    if command_key in ("scroll down", "go down", "scroll lower"):
        return "Scrolled down" if scroll_active_page("down") else "Could not scroll down"

    if command_key in ("scroll up", "go up", "scroll higher"):
        return "Scrolled up" if scroll_active_page("up") else "Could not scroll up"

    ordinal_words = {
        "first": 1,
        "second": 2,
        "third": 3,
        "fourth": 4,
        "fifth": 5,
        "sixth": 6,
        "seventh": 7,
        "eighth": 8,
        "ninth": 9,
        "tenth": 10,
    }
    numbered_video = re.fullmatch(r"play (\d+)(?:st|nd|rd|th)?(?: video)?", command_key)
    if numbered_video:
        video_number = int(numbered_video.group(1))
    else:
        worded_video = re.fullmatch(r"play (first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth)(?: video)?", command_key)
        video_number = ordinal_words.get(worded_video.group(1)) if worded_video else None

    if video_number is not None:
        if not activate_youtube_window():
            return "YouTube is not the active page"
        return f"Playing video {video_number}" if play_youtube_video(video_number) else f"Could not play video {video_number}"

    if command_key in ("open first video", "play the first one"):
        if not is_youtube_active():
            return "YouTube is not the active page"
        return "Playing the first video" if play_first_youtube_video() else "Could not play the first video"

    if command_key in ("play", "resume", "resume video", "play video"):
        return "Resuming video" if youtube_key("k") else "YouTube is not the active page"

    if command_key in (
        "pause",
        "pause video",
        "pause the video",
        "pause song",
        "pause the song",
        "pause music",
        "pause the music",
        "pause playback",
        "stop video",
    ):
        return "Pausing video" if youtube_key("k") else "YouTube is not the active page"

    if command in ("volume up", "increase volume", "louder"):
        pyautogui.press("volumeup")
        return "Volume increased"

    if command in ("volume down", "decrease volume", "lower volume"):
        pyautogui.press("volumedown")
        return "Volume decreased"

    if command in ("mute", "mute volume"):
        pyautogui.press("volumemute")
        return "Volume muted"

    if command in ("unmute", "unmute volume"):
        pyautogui.press("volumemute")
        return "Volume unmuted"

    youtube_controls = {
        "next video": ("n", "shift"),
        "previous video": ("p", "shift"),
        "fullscreen": ("f",),
        "exit fullscreen": ("esc",),
        "skip forward": ("right",),
        "go back": ("left",),
    }
    if command_key in youtube_controls:
        keys = youtube_controls[command_key]
        return "YouTube control executed" if youtube_key(keys[0], *keys[1:]) else "YouTube is not the active page"

    if "close this tab" in command or "close current tab" in command or "close the tab" in command or "close previous tab" in command:
        return "Tab closed" if close_current_tab() else "Could not close the tab"

    if command.startswith("close "):
        target = command.replace("close ", "", 1).strip()
        if target == "this app":
            return "Application close requested" if close_active_application() else "Could not close the application"
        if target in ("chrome", "notepad", "vscode", "vs code", "calculator"):
            return f"Closed {target}" if close_active_application(target) else f"Could not close {target}"

    # WRITE LETTER
    if re.search(
        r"\b(?:write|draft|compose|prepare|create)\b.*"
        r"\b(?:letter|application|complaint|appeal)\b",
        command,
    ):
        return "WRITE_LETTER"

    # OPEN APPS
    if "open youtube" in command:
        if application_manager.open_app("youtube"):
            return "Opening YouTube"
        return "I couldn't open YouTube in a browser."

    if "open chrome" in command:
        subprocess.Popen("start chrome", shell=True)
        return "Opening Chrome"

    if "open notepad" in command:
        subprocess.Popen("notepad")
        return "Opening Notepad"

    if "open vscode" in command:
        subprocess.Popen("code", shell=True)
        return "Opening VS Code"

    if "open calculator" in command:
        subprocess.Popen("calc")
        return "Opening Calculator"

    # GOOGLE SEARCH
    if "search" in command or "google" in command:

        query = command.replace("search", "").replace("google", "").strip()

        if not query:
            return "What should I search?"

        webbrowser.open(f"https://www.google.com/search?q={query}")
        return f"Searching {query}"

    # PLAY YOUTUBE
    if "play" in command:

        try:
            query = command.replace("play", "").strip()

            if not query:
                return "What should I play?"

            html = requests.get(
                "https://www.youtube.com/results?search_query=" + quote_plus(query)
            ).text

            video = re.search(r"watch\?v=(\S{11})", html)

            if not video:
                return "Could not find video"

            url = "https://www.youtube.com/watch?v=" + video.group(1)

            webbrowser.open(url)

            return f"Playing {query}"

        except Exception as e:
            print("YouTube error:", e)
            return "Unable to play video"

    # SCREENSHOT
    if "screenshot" in command:
        return take_screenshot()

    # WHATSAPP
    if "send whatsapp" in command:

        try:
            parts = command.split()

            if len(parts) < 5:
                return "Say: send whatsapp to name message"

            name = parts[3]
            message = " ".join(parts[4:])

            return send_whatsapp_contact(name, message)

        except Exception as e:
            print("WhatsApp error:", e)
            return "WhatsApp failed"

    return None