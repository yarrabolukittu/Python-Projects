# Dhruva AI Voice Assistant

![Python](https://img.shields.io/badge/Python-3.11-3776AB?style=flat-square&logo=python&logoColor=white)
![PyQt5](https://img.shields.io/badge/PyQt5-HUD%20Overlay-41CD52?style=flat-square)
![Groq](https://img.shields.io/badge/Groq-LLM%20%26%20Vision-F55036?style=flat-square)

## Project Overview
**Dhruva AI** is a desktop AI voice assistant for Windows featuring a translucent **PyQt5** HUD overlay, floating microphone widget, offline/online speech recognition (`Vosk` / `SpeechRecognition`), natural text-to-speech (`pyttsx3` / `edge-tts`), **Groq LLM** intent & screen vision analysis, and persistent SQLite storage for memory, tasks, reminders, and shortcuts.

## Problem Statement
Everyday desktop workflows—managing windows, reminders, files, emails, and quick screen lookups—often require switching between multiple apps and menus. A voice-first desktop assistant streamlines these tasks through natural speech and structured OS automation.

## Project Objectives
- Provide hands-free voice command execution and wake-word activation.
- Combine fast LLM reasoning and screen-context analysis (`Groq`) with local OS actions.
- Persist user memories, tasks, reminders, and custom shortcuts locally in SQLite.
- Keep all API keys and SMTP credentials strictly outside source control via environment configuration.

## Technologies Used
- **Language:** Python 3.11
- **Desktop GUI:** PyQt5 (`DhruvaUI` overlay & `FloatingMic` widget)
- **LLM & Vision:** Groq Python SDK (`GROQ_API_KEY`, `GROQ_MODEL`, `SCREEN_VISION_MODEL`)
- **Speech & Audio:** `SpeechRecognition`, `vosk`, `pvporcupine`, `pyttsx3`, `edge-tts`, `pygame`, `PyAudio`
- **System Automation & Storage:** `PyAutoGUI`, `psutil`, `pycaw`, `pywin32`, `sqlite3`

## Architecture & Modules
- `main.py` — Application bootstrap, Qt signal orchestration, and voice command loop
- `brain.py` — Groq LLM reasoning, language-style detection, dictation correction, and screen vision analysis
- `speech.py` & `wakeword.py` — Microphone capture, wake-word detection, and TTS playback
- `tools.py`, `action_executor.py`, `system_control.py`, `window_manager.py`, `application_manager.py`, `file_assistant.py` — OS, window, app, and file automation
- `memory_manager.py`, `task_manager.py`, `reminder_manager.py`, `shortcut_manager.py` — SQLite persistence layers
- `writing_email.py` — Structured email drafting & SMTP workflow using `EMAIL_SENDER` / `EMAIL_APP_PASSWORD`

## Screenshots & Diagrams
![Dhruva AI Desktop Assistant Screenshot](screenshots/dhruva_screenshot.png)

## Installation & Execution Instructions
1. Create and activate a virtual environment:
   ```bash
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```
2. Configure environment variables (never commit `.env` or `contacts.json`):
   ```bash
   copy .env.example .env
   copy contacts.example.json contacts.json
   ```
   Edit `.env` with your `GROQ_API_KEY` (or configure via the first-launch prompt into `%APPDATA%\DHRUVA AI\config.env`).
3. Run the assistant:
   ```bash
   python main.py
   ```

## Key Features & Results
- Translucent always-on-top PyQt5 overlay with adjustable opacity/font size and collapsible floating mic.
- Modular command execution across apps, windows, files, reminders, tasks, and screen analysis.
- Built-in credential redaction in error reporting (`brain.py`) and environment-driven secret management (`app_paths.py`).

## Future Improvements
- Add automated unit tests for `memory_manager`, `task_manager`, and `action_executor`.
- Support cross-platform Linux/macOS window management fallbacks.
