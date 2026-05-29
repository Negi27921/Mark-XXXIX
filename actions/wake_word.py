"""
Wake word detection engine for JARVIS.
Listens continuously on the mic for the configured wake phrase.
When detected: unmutes JARVIS and optionally wakes the display.
"""
import json
import platform
import re
import threading
import time
from pathlib import Path

import numpy as np
import sounddevice as sd

_OS = platform.system()
_BASE = Path(__file__).resolve().parent.parent
_CONFIG = _BASE / "config" / "api_keys.json"

SAMPLE_RATE  = 16000
CHUNK        = 1600   # 100ms
ENERGY_FLOOR = 200    # RMS below this → silence, skip STT

_listener_thread: threading.Thread | None = None
_stop_flag = threading.Event()


def _load_wake_word() -> str:
    try:
        return json.loads(_CONFIG.read_text()).get("wake_word", "hey jarvis").lower().strip()
    except Exception:
        return "hey jarvis"


def _wake_display():
    """Simulate keypress to wake locked/sleeping display."""
    try:
        if _OS == "Darwin":
            import subprocess
            # Press a harmless key via AppleScript to wake display
            subprocess.run(
                ["osascript", "-e",
                 'tell application "System Events" to key code 126'],
                timeout=3, capture_output=True
            )
        elif _OS == "Windows":
            import ctypes
            ctypes.windll.user32.keybd_event(0xFF, 0, 0, 0)
    except Exception:
        pass


def _transcribe_chunk(audio_bytes: bytes) -> str:
    """Try local keyword match on raw PCM using energy gating + simple STT."""
    try:
        import speech_recognition as sr
        audio_np = np.frombuffer(audio_bytes, dtype=np.int16)
        rms = float(np.sqrt(np.mean(audio_np.astype(np.float32) ** 2)))
        if rms < ENERGY_FLOOR:
            return ""
        recognizer = sr.Recognizer()
        audio_data = sr.AudioData(audio_bytes, SAMPLE_RATE, 2)
        text = recognizer.recognize_google(audio_data, language="en-US")
        return text.lower()
    except Exception:
        return ""


def _normalize(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", text.lower()).strip()


def _keywords_match(transcript: str, wake_word: str) -> bool:
    t = _normalize(transcript)
    w = _normalize(wake_word)
    if w in t:
        return True
    # fuzzy: all words of wake_word present
    words = w.split()
    return all(word in t for word in words if len(word) > 2)


def start_wake_word_listener(ui_callback, muted_check) -> threading.Thread:
    """
    ui_callback(str): called with "WAKE" when wake word detected
    muted_check(): returns True if JARVIS is currently muted

    Returns the listener thread (already started).
    """
    global _listener_thread, _stop_flag

    # Install speech_recognition if not present
    try:
        import speech_recognition  # noqa
    except ImportError:
        import subprocess, sys
        subprocess.run([sys.executable, "-m", "pip", "install",
                        "SpeechRecognition", "-q"], capture_output=True)

    _stop_flag.clear()

    def _run():
        wake_word   = _load_wake_word()
        buffer      = []
        buffer_dur  = 0.0   # seconds accumulated
        WINDOW      = 2.5   # seconds of audio to feed STT at a time
        COOLDOWN    = 4.0   # seconds between wake triggers
        last_wake   = 0.0
        print(f"[WakeWord] 🟢 Listening for: '{wake_word}'")

        def _audio_cb(indata, frames, time_info, status):
            nonlocal buffer, buffer_dur
            chunk = indata[:, 0].copy()
            buffer.append(chunk)
            buffer_dur += frames / SAMPLE_RATE

        with sd.InputStream(
            samplerate=SAMPLE_RATE,
            channels=1,
            dtype="int16",
            blocksize=CHUNK,
            callback=_audio_cb,
        ):
            while not _stop_flag.is_set():
                time.sleep(0.05)
                if buffer_dur < WINDOW:
                    continue

                # reload wake word in case user changed it
                wake_word = _load_wake_word()

                audio_np = np.concatenate(buffer)
                buffer     = []
                buffer_dur = 0.0

                audio_bytes = audio_np.tobytes()
                transcript  = _transcribe_chunk(audio_bytes)

                if transcript:
                    print(f"[WakeWord] heard: {transcript!r}")

                if transcript and _keywords_match(transcript, wake_word):
                    now = time.time()
                    if now - last_wake > COOLDOWN:
                        last_wake = now
                        print(f"[WakeWord] ✅ Wake word detected!")
                        _wake_display()
                        ui_callback("WAKE")

        print("[WakeWord] 🔴 Stopped")

    _listener_thread = threading.Thread(target=_run, daemon=True, name="WakeWordListener")
    _listener_thread.start()
    return _listener_thread


def stop_wake_word_listener():
    _stop_flag.set()
