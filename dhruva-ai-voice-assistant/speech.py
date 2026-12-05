import pyttsx3
import speech_recognition as sr
import asyncio
import json
import os
import re
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path
from app_paths import load_configuration
from app_paths import resource_path

try:
    import edge_tts
    import pygame
except ImportError:
    edge_tts = None
    pygame = None

load_configuration()

TTS_ENABLED = os.getenv("TTS_ENABLED", "true").strip().lower() in ("1", "true", "yes", "on")
TTS_VOICE = os.getenv("TTS_VOICE", "").strip().strip("'\"")
TTS_TELUGU_VOICE = os.getenv("TTS_TELUGU_VOICE", "").strip().strip("'\"")

try:
    TTS_RATE = int(os.getenv("TTS_RATE", "170"))
except ValueError:
    TTS_RATE = 170

try:
    TTS_VOLUME = max(0.0, min(1.0, float(os.getenv("TTS_VOLUME", "1.0"))))
except ValueError:
    TTS_VOLUME = 1.0

engine = None
tts_lock = threading.RLock()
playback_lock = threading.Lock()
audio_state_lock = threading.RLock()
microphone_lock = threading.Lock()
speech_stop_event = threading.Event()
stop_listener_stop_event = threading.Event()
stop_phrases = {
    "stop", "stop speaking", "stop talking", "be quiet", "enough", "silence",
    "aapu", "aapu ra", "aapey", "chalu", "maatladadam aapu",
    "ఆపు", "మాట్లాడటం ఆపు", "ఆపేయ్", "చాలు",
}
sleep_phrases = {
    "sleep", "go to sleep", "go sleep", "poduko", "nidrapo", "nidrpo", "పడుకో", "నిద్రపో",
}
sleep_interrupt_event = threading.Event()
stop_listener_thread = None
speech_request_id = 0
speech_interrupt_generation = 0
is_speaking = False
tts_cancel_requested = False
selected_voice = None
telugu_voice = None
telugu_audio_lock = threading.RLock()
telugu_mixer_ready = False
_vosk_model = None
_vosk_model_checked = False
_vosk_model_lock = threading.Lock()


def _voice_label(voice):
    return f"{getattr(voice, 'name', '')} ({getattr(voice, 'id', '')})"


def list_voices():
    if engine is None:
        return []
    voices = engine.getProperty("voices") or []
    print("Available voices:")
    for index, voice in enumerate(voices, start=1):
        print(f"{index}. Voice Name: {getattr(voice, 'name', 'Unknown')}")
        print(f"   Voice ID: {getattr(voice, 'id', 'Unknown')}")
    return voices


def _select_voice(voices):
    if TTS_VOICE:
        configured = TTS_VOICE.lower()
        for voice in voices:
            if configured in _voice_label(voice).lower():
                return voice
        print(f"TTS voice not found: {TTS_VOICE}")

    female_names = ("zira", "hazel", "susan", "female", "samantha", "heera")
    for voice in voices:
        if any(name in _voice_label(voice).lower() for name in female_names):
            return voice
    return voices[0] if voices else None


def _select_telugu_voice(voices):
    configured = TTS_TELUGU_VOICE.lower()
    for voice in voices:
        label = _voice_label(voice).lower()
        languages = str(getattr(voice, "languages", "")).lower()
        if configured and configured in label:
            return voice
        if any(marker in label or marker in languages for marker in ("telugu", "te-in", "te_in", "tel-ind")):
            return voice
    return None


if TTS_ENABLED:
    try:
        engine = pyttsx3.init()
        engine.setProperty("rate", TTS_RATE)
        engine.setProperty("volume", TTS_VOLUME)
        available_voices = list_voices()
        selected_voice = _select_voice(available_voices)
        telugu_voice = _select_telugu_voice(available_voices)
        if selected_voice:
            engine.setProperty("voice", selected_voice.id)
            print("Selected voice:", _voice_label(selected_voice))
        else:
            print("No system TTS voices are available; using engine default.")
        if telugu_voice:
            print("Selected Telugu voice:", _voice_label(telugu_voice))
        else:
            print("No Telugu-compatible system voice detected; Telugu will use the configured fallback voice.")
    except Exception as error:
        print("TTS initialization error:", error)
        engine = None


def _table_row(line):
    if "|" not in line:
        return []
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _is_table_separator(line):
    cells = _table_row(line)
    return bool(cells) and all(re.fullmatch(r":?-{3,}:?", cell.replace(" ", "")) for cell in cells)


def clean_text_for_speech(text):
    """Convert common Markdown formatting into text suitable for speech."""
    if text is None:
        return ""

    lines = str(text).replace("\r\n", "\n").replace("\r", "\n").split("\n")
    cleaned_lines = []
    index = 0
    while index < len(lines):
        line = lines[index].strip()
        if "|" in line:
            if _is_table_separator(line):
                index += 1
                continue
            row = _table_row(line)
            if index + 1 < len(lines) and _is_table_separator(lines[index + 1]):
                index += 2
                while index < len(lines) and "|" in lines[index]:
                    data_row = _table_row(lines[index])
                    if data_row and not _is_table_separator(lines[index]):
                        cleaned_lines.append(". ".join(data_row))
                    index += 1
                continue
            if row:
                cleaned_lines.append(". ".join(row))
                index += 1
                continue

        line = re.sub(r"^\s{0,3}#{1,6}\s*", "", line)
        line = re.sub(r"^\s*[-+*]\s+", "", line)
        line = re.sub(r"^\s*\d+[.)]\s+", "", line)
        line = line.replace("**", "").replace("__", "").replace("`", "")
        line = line.replace("*", "").replace("#", "")
        line = re.sub(r"\s+", " ", line).strip()
        if line:
            cleaned_lines.append(line)
        index += 1

    cleaned = " ".join(cleaned_lines)
    cleaned = cleaned.replace("**", "").replace("__", "").replace("`", "")
    cleaned = cleaned.replace("*", "").replace("#", "").replace("|", " ")
    cleaned = re.sub(r"([.!?])\1+", r"\1", cleaned)
    cleaned = re.sub(r"\s+([,.!?])", r"\1", cleaned)
    return cleaned.strip()


def _is_stop_phrase(heard):
    normalized = heard.strip().lower()
    return normalized in stop_phrases or any(
        re.search(rf"\b{re.escape(phrase)}\b", normalized)
        for phrase in stop_phrases
        if phrase.isascii()
    )


def _is_sleep_phrase(heard):
    normalized = heard.strip().lower()
    return normalized in sleep_phrases or any(
        re.search(rf"\b{re.escape(phrase)}\b", normalized)
        for phrase in sleep_phrases
        if phrase.isascii()
    )


def _get_vosk_model():
    global _vosk_model, _vosk_model_checked
    with _vosk_model_lock:
        if _vosk_model_checked:
            return _vosk_model
        _vosk_model_checked = True
        model_paths = (
            resource_path("vosk-model-small-en-us-0.15"),
            Path(__file__).resolve().parent / "vosk-model-small-en-us-0.15",
        )
        model_path = next((path for path in model_paths if path.is_dir()), None)
        if model_path is None:
            print("[INTERRUPTION] Local Vosk model not found; cloud recognition will be used.")
            return None
        try:
            import vosk

            vosk.SetLogLevel(-1)
            _vosk_model = vosk.Model(str(model_path))
        except Exception as error:
            print(f"[INTERRUPTION] Local speech recognition unavailable ({type(error).__name__}).")
        return _vosk_model


def _recognize_stop_locally(audio, model):
    if model is None:
        return ""
    import vosk

    phrases = (
        "stop",
        "stop speaking",
        "stop talking",
        "be quiet",
        "enough",
        "silence",
        "sleep",
        "go to sleep",
        "go sleep",
    )
    recognizer = vosk.KaldiRecognizer(model, 16000, json.dumps(phrases))
    recognizer.AcceptWaveform(audio.get_raw_data(convert_rate=16000, convert_width=2))
    result = json.loads(recognizer.FinalResult())
    return str(result.get("text", "")).strip().lower()


def _listen_for_stop(model=None, ready_event=None):
    recognizer = sr.Recognizer()
    try:
        with microphone_lock:
            with sr.Microphone() as source:
                recognizer.dynamic_energy_threshold = True
                recognizer.adjust_for_ambient_noise(source, duration=0.25)
                if ready_event is not None:
                    ready_event.set()
                while not stop_listener_stop_event.is_set() and not speech_stop_event.is_set():
                    try:
                        audio = recognizer.listen(source, timeout=0.25, phrase_time_limit=1.5)
                    except sr.WaitTimeoutError:
                        continue

                    heard = ""
                    try:
                        heard = _recognize_stop_locally(audio, model)
                    except Exception as error:
                        print(f"[INTERRUPTION] Local recognition failed ({type(error).__name__}).")

                    recognition_source = "vosk"
                    if not _is_stop_phrase(heard) and not _is_sleep_phrase(heard):
                        try:
                            heard = recognizer.recognize_google(audio, language="en-IN").lower().strip()
                            recognition_source = "google-en"
                        except sr.UnknownValueError:
                            heard = ""
                        except sr.RequestError as error:
                            print(f"[INTERRUPTION] Cloud fallback unavailable ({type(error).__name__}).")
                            continue

                        if not _is_stop_phrase(heard) and not _is_sleep_phrase(heard):
                            try:
                                telugu_heard = recognizer.recognize_google(
                                    audio,
                                    language="te-IN",
                                ).lower().strip()
                                if telugu_heard:
                                    heard = telugu_heard
                                    recognition_source = "google-te"
                            except (sr.UnknownValueError, sr.RequestError):
                                if not heard:
                                    continue

                    if _is_sleep_phrase(heard):
                        recognized_at = datetime.now().astimezone().isoformat(timespec="milliseconds")
                        print(
                            f"[INTERRUPTION] sleep_recognized_at={recognized_at} "
                            f"source={recognition_source}"
                        )
                        sleep_interrupt_event.set()
                        stop_speaking()
                        return
                    if _is_stop_phrase(heard):
                        recognized_at = datetime.now().astimezone().isoformat(timespec="milliseconds")
                        print(
                            f"[INTERRUPTION] stop_recognized_at={recognized_at} "
                            f"source={recognition_source}"
                        )
                        stop_speaking()
                        return
    except Exception as error:
        print(f"[INTERRUPTION] Listener failed ({type(error).__name__}).")
    finally:
        if ready_event is not None:
            ready_event.set()


def _speech_chunks(text, limit=500):
    chunks = []
    for paragraph in re.split(r"\n+", text):
        words = paragraph.split()
        current = []
        length = 0
        for word in words:
            if current and length + len(word) + 1 > limit:
                chunks.append(" ".join(current))
                current = []
                length = 0
            current.append(word)
            length += len(word) + (1 if current else 0)
        if current:
            chunks.append(" ".join(current))
    return chunks or [text]

def _language_for_text(text, language):
    if language in ("te", "te-IN"):
        return "te"
    if language in ("en", "en-IN", "en-US"):
        return "en"
    return "te" if re.search(r"[\u0c00-\u0c7f]", str(text)) else "en"


async def _generate_telugu_speech(text, output_path, voice):
    communicate = edge_tts.Communicate(text, voice=voice)
    await communicate.save(output_path)


def _speak_telugu_edge(text):
    global telugu_mixer_ready

    if edge_tts is None or pygame is None:
        print("[TELUGU TTS ERROR] edge-tts and pygame are required")
        return False

    output_path = None
    try:
        with telugu_audio_lock:
            if not telugu_mixer_ready:
                pygame.mixer.init()
                telugu_mixer_ready = True

            for voice in ("te-IN-ShrutiNeural", "te-IN-MohanNeural"):
                output_path = tempfile.NamedTemporaryFile(suffix=".mp3", delete=False).name
                try:
                    asyncio.run(_generate_telugu_speech(text, output_path, voice))
                    print("[TTS] Telugu voice:", voice)
                    pygame.mixer.music.load(output_path)
                    pygame.mixer.music.play()
                    while pygame.mixer.music.get_busy():
                        if speech_stop_event.is_set() or tts_cancel_requested:
                            pygame.mixer.music.stop()
                            print("[TTS] Speech cancelled")
                            return False
                        time.sleep(0.02)
                    return True
                except Exception as error:
                    print("[TELUGU TTS ERROR]", error)
                    try:
                        pygame.mixer.music.stop()
                    except Exception:
                        pass
                finally:
                    if output_path and os.path.exists(output_path):
                        try:
                            os.unlink(output_path)
                        except OSError:
                            pass
                    output_path = None
            return False
    except Exception as error:
        print("[TELUGU TTS ERROR]", error)
        return False


def _set_voice_for_language(language):
    if engine is None:
        return
    voice = telugu_voice if language == "te" else selected_voice
    if voice is None:
        voice = selected_voice
    if voice is not None:
        engine.setProperty("voice", voice.id)
    print("[TTS] Selected language:", "te-IN" if language == "te" else "en-US")
    print("[TTS] Selected voice:", _voice_label(voice) if voice else "engine default")


def ensure_tts_ready():
    """Ensure a stopped or failed pyttsx3 engine can serve the next request."""
    global engine
    if not TTS_ENABLED:
        return False
    if engine is not None:
        return True
    try:
        engine = pyttsx3.init()
        engine.setProperty("rate", TTS_RATE)
        engine.setProperty("volume", TTS_VOLUME)
        _set_voice_for_language("en")
        print("[TTS] Engine reset complete")
        return True
    except Exception as error:
        engine = None
        print("TTS engine recovery error:", error)
        return False


def speech_generation():
    with audio_state_lock:
        return speech_interrupt_generation


def speak(text, language="auto", request_epoch=None):
    global stop_listener_thread, speech_request_id, is_speaking, tts_cancel_requested, engine
    current_request_id = None

    try:
        cleaned_text = clean_text_for_speech(text)
        if not cleaned_text:
            return False

        if request_epoch is None:
            with audio_state_lock:
                request_epoch = speech_interrupt_generation
        with playback_lock:
            with audio_state_lock:
                if request_epoch is not None and request_epoch != speech_interrupt_generation:
                    print("[TTS] Skipped a response superseded by an interruption.")
                    return False
            print("[TTS] New speech requested")
            if not ensure_tts_ready():
                print("[TTS] Engine ready: False")
                return False
            print("[TTS] Engine ready: True")
            with audio_state_lock:
                speech_request_id += 1
                current_request_id = speech_request_id
                is_speaking = True
                tts_cancel_requested = False
                speech_stop_event.clear()
                stop_listener_stop_event.clear()
            print("[TTS] Speech started")
            print("[TTS] Speech ID:", current_request_id)
            print("Speaking:", cleaned_text)

            model = _get_vosk_model()
            listener_ready = threading.Event()
            interrupt_listener = threading.Thread(
                target=_listen_for_stop,
                args=(model, listener_ready),
                daemon=True,
            )
            stop_listener_thread = interrupt_listener
            interrupt_listener.start()
            if not listener_ready.wait(timeout=1.0):
                print("[INTERRUPTION] Microphone listener startup timed out.")
            detected_language = _language_for_text(cleaned_text, language)
            if detected_language == "te":
                return _speak_telugu_edge(cleaned_text)

            with tts_lock:
                _set_voice_for_language("en")
                for chunk in _speech_chunks(cleaned_text):
                    engine.say(chunk)
                engine.startLoop(False)
                try:
                    while engine.isBusy():
                        with audio_state_lock:
                            cancelled = (
                                tts_cancel_requested
                                or speech_stop_event.is_set()
                                or current_request_id != speech_request_id
                            )
                        if cancelled:
                            engine.stop()
                            print("[TTS] Speech cancelled")
                            break
                        engine.iterate()
                        time.sleep(0.01)
                finally:
                    engine.endLoop()
            with audio_state_lock:
                return (
                    current_request_id == speech_request_id
                    and not speech_stop_event.is_set()
                )

    except Exception as error:
        print(f"[TTS] Speech playback error ({type(error).__name__}).")
        return False
    finally:
        if current_request_id is not None:
            with audio_state_lock:
                was_cancelled = current_request_id != speech_request_id
                if current_request_id == speech_request_id:
                    is_speaking = False
            if was_cancelled:
                engine = None
                print("[TTS] Engine reset required after cancellation")
            if speech_stop_event.is_set():
                stopped_at = datetime.now().astimezone().isoformat(timespec="milliseconds")
                print(f"[TTS] playback_stopped_at={stopped_at} speech_id={current_request_id}")
        stop_listener_stop_event.set()
        if stop_listener_thread is not None:
            stop_listener_thread.join(timeout=1.0)
            if not stop_listener_thread.is_alive():
                stop_listener_thread = None


def listen(language="en-US", fallback_language=None):

    r = sr.Recognizer()

    with microphone_lock, sr.Microphone() as source:

        print("Listening...")

        r.adjust_for_ambient_noise(source, duration=0.5)

        audio = r.listen(source)

    try:
        command = r.recognize_google(audio, language=language)
    except sr.UnknownValueError:
        if not fallback_language:
            print("Could not understand")
            return None
        try:
            command = r.recognize_google(audio, language=fallback_language)
        except sr.UnknownValueError:
            print("Could not understand")
            return None
        except sr.RequestError:
            print("Speech service error")
            return None
    except sr.RequestError:
        print("Speech service error")
        return None

    print("[ASR] Speech transcription received.")
    return command.lower()


def stop_speaking():
    global speech_request_id, speech_interrupt_generation, is_speaking, tts_cancel_requested
    with audio_state_lock:
        was_speaking = is_speaking
        speech_request_id += 1
        speech_interrupt_generation += 1
        is_speaking = False
        tts_cancel_requested = True
    requested_at = datetime.now().astimezone().isoformat(timespec="milliseconds")
    print(f"[TTS] stop_requested_at={requested_at} active={was_speaking}")
    speech_stop_event.set()
    stop_listener_stop_event.set()


def resume_speaking():
    """Allow the next response to start after an interruption."""
    global tts_cancel_requested
    with audio_state_lock:
        speech_stop_event.clear()
        tts_cancel_requested = False
    stop_listener_stop_event.clear()


def consume_sleep_interrupt():
    requested = sleep_interrupt_event.is_set()
    sleep_interrupt_event.clear()
    return requested


def test_speech():
    return speak("Hello. I am Radhimaa, your AI assistant.")


if __name__ == "__main__":
    test_speech()