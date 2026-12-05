import logging
import os
import shutil
import sys
import threading
import traceback
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv, set_key


APP_NAME = "DHRUVA AI"
_ERROR_LOG_HANDLE = None
_DIAGNOSTICS_INITIALIZED = False


def application_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def resource_path(relative_path: str) -> Path:
    bundle_root = Path(getattr(sys, "_MEIPASS", application_root()))
    return bundle_root / relative_path


def app_data_dir() -> Path:
    appdata = os.environ.get("APPDATA")
    root = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
    directory = root / APP_NAME
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def app_data_path(filename: str, migrate_from_source: bool = True) -> Path:
    destination = app_data_dir() / filename
    if destination.exists() or not migrate_from_source or getattr(sys, "frozen", False):
        return destination

    source_file = application_root() / filename
    if source_file.is_file():
        shutil.copy2(source_file, destination)
        print(f"[DATA] Migrated {filename} to the current user's application data folder.")
    return destination


def configuration_path() -> Path:
    return app_data_dir() / "config.env"


def load_configuration() -> None:
    config_file = configuration_path()
    if config_file.is_file():
        load_dotenv(config_file, override=False)

    if not getattr(sys, "frozen", False):
        development_env = application_root() / ".env"
        if development_env.is_file():
            load_dotenv(development_env, override=False)


def initialize_diagnostics() -> Path:
    global _DIAGNOSTICS_INITIALIZED, _ERROR_LOG_HANDLE
    error_log = app_data_dir() / "logs" / "errors.log"
    error_log.parent.mkdir(parents=True, exist_ok=True)
    if _DIAGNOSTICS_INITIALIZED:
        return error_log

    _ERROR_LOG_HANDLE = error_log.open("a", encoding="utf-8")
    logging.basicConfig(
        filename=error_log,
        level=logging.ERROR,
        format="%(asctime)s %(levelname)s %(message)s",
        encoding="utf-8",
    )
    original_exception_hook = sys.excepthook

    def log_uncaught_exception(exc_type, exc_value, exc_traceback):
        traceback.print_exception(exc_type, exc_value, exc_traceback, file=_ERROR_LOG_HANDLE)
        _ERROR_LOG_HANDLE.flush()
        original_exception_hook(exc_type, exc_value, exc_traceback)

    sys.excepthook = log_uncaught_exception

    if hasattr(threading, "excepthook"):
        original_thread_hook = threading.excepthook

        def log_uncaught_thread_exception(args):
            traceback.print_exception(
                args.exc_type, args.exc_value, args.exc_traceback, file=_ERROR_LOG_HANDLE
            )
            _ERROR_LOG_HANDLE.flush()
            original_thread_hook(args)

        threading.excepthook = log_uncaught_thread_exception

    _DIAGNOSTICS_INITIALIZED = True
    return error_log


def ensure_groq_api_key() -> bool:
    load_configuration()
    if os.environ.get("GROQ_API_KEY", "").strip():
        return True

    try:
        import tkinter as tk
        from tkinter import messagebox, simpledialog
    except ImportError as error:
        logging.exception("Could not load the first-run configuration dialog.")
        print(f"[CONFIG ERROR] The Groq API key is not configured: {error}")
        return False

    try:
        root = tk.Tk()
        root.withdraw()
    except Exception:
        logging.exception("Could not open the first-run configuration dialog.")
        print("DHRUVA AI needs a Groq API key. Set GROQ_API_KEY in config.env and try again.")
        return False

    try:
        messagebox.showinfo(
            "DHRUVA AI setup",
            "DHRUVA AI needs your own Groq API key for AI responses. "
            "The key is saved privately in your Windows user profile.",
            parent=root,
        )
        api_key = simpledialog.askstring(
            "Configure Groq",
            "Enter your Groq API key (input is hidden):",
            show="*",
            parent=root,
        )
        if not api_key or not api_key.strip():
            messagebox.showwarning(
                "DHRUVA AI setup",
                "No API key was saved. DHRUVA AI will close; run it again to configure the key.",
                parent=root,
            )
            return False

        config_file = configuration_path()
        set_key(str(config_file), "GROQ_API_KEY", api_key.strip(), quote_mode="always")
        os.environ["GROQ_API_KEY"] = api_key.strip()
        messagebox.showinfo(
            "DHRUVA AI setup",
            "Your Groq API key was saved. It is not included in the application package.",
            parent=root,
        )
        return True
    except Exception as error:
        logging.exception("Could not save the DHRUVA AI configuration.")
        messagebox.showerror(
            "DHRUVA AI setup error",
            f"The API key could not be saved: {error}",
            parent=root,
        )
        return False
    finally:
        root.destroy()


def configured_email_credentials() -> tuple[Optional[str], Optional[str]]:
    load_configuration()
    sender = os.environ.get("EMAIL_SENDER", "").strip() or None
    password = os.environ.get("EMAIL_APP_PASSWORD", "").strip() or None
    return sender, password
