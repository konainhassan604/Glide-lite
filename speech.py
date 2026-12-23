"""Microphone to text, in many languages, on this PC (Whisper). No audio leaves the computer."""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path

os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "30")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")

import numpy as np  # noqa: E402

RATE = 16000
MAX_SECONDS = 60
SILENCE_S = 1.6
MODELS = {
    "fast": ("small", 464, "536b0662742c02347bc0e980a01041f333bce120"),
    "accurate": ("large-v3-turbo", 1546, "0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf"),
}
LANGUAGES = {
    "ar": "العربية · Arabic", "bn": "বাংলা · Bengali", "zh": "中文 · Chinese", "nl": "Nederlands · Dutch",
    "en": "English", "fr": "Français · French", "de": "Deutsch · German", "gu": "ગુજરાતી · Gujarati",
    "hi": "हिन्दी · Hindi", "id": "Indonesia · Indonesian", "it": "Italiano · Italian", "ja": "日本語 · Japanese",
    "ko": "한국어 · Korean", "ms": "Melayu · Malay", "ne": "नेपाली · Nepali", "ps": "پښتو · Pashto",
    "fa": "فارسی · Persian", "pl": "Polski · Polish", "pt": "Português · Portuguese", "pa": "ਪੰਜਾਬੀ · Punjabi",
    "ru": "Русский · Russian", "sd": "سنڌي · Sindhi", "es": "Español · Spanish", "sw": "Kiswahili · Swahili",
    "ta": "தமிழ் · Tamil", "te": "తెలుగు · Telugu", "tr": "Türkçe · Turkish", "uk": "Українська · Ukrainian",
    "ur": "اردو · Urdu", "vi": "Tiếng Việt · Vietnamese",
}


def without_av() -> None:
    """faster-whisper reads audio files with PyAV. Glide only passes it the microphone's samples, so the installed
    program leaves PyAV out (about 80 MB) and this stands in for it."""
    import sys
    import types

    try:
        import av  # noqa: F401
    except ImportError:
        sys.modules["av"] = types.ModuleType("av")


def pick_language(probs: list[tuple[str, float]], allowed: list[str]) -> str:
    """The likeliest language among the ones the user speaks (any, if they chose none)."""
    usable = [(p, code) for code, p in probs if not allowed or code in allowed]
    return max(usable)[1] if usable else (allowed or ["en"])[0]


class Recognizer:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self._model = None
        self._name = ""
        self._lock = threading.Lock()

    def _path(self, name: str) -> Path:
        return self.folder / MODELS[name][0]

    def ready(self, name: str) -> bool:
        return (self._path(name) / "complete").exists()

    def ready_now(self, name: str) -> bool:
        """Loaded and able to write down speech."""
        return self._name == name and self._model is not None

    def load(self, name: str, progress=lambda done, total: None) -> None:
        """Download once, then keep the model in memory."""
        with self._lock:
            if self._name == name:
                return
            without_av()
            from faster_whisper import WhisperModel, download_model

            path = self._path(name)
            if not self.ready(name):
                path.mkdir(parents=True, exist_ok=True)
                finished = threading.Event()

                def watch():
                    while not finished.wait(0.7):
                        size = sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
                        progress(min(size // 1_000_000, MODELS[name][1]), MODELS[name][1])

                threading.Thread(target=watch, daemon=True).start()
                try:
                    for attempt in range(1, 31):
                        try:
                            download_model(MODELS[name][0], output_dir=str(path), revision=MODELS[name][2])
                            break
                        except Exception:
                            if attempt == 30:
                                raise
                            time.sleep(min(30, 3 * attempt))
                finally:
                    finished.set()
                (path / "complete").touch()
            self._model = None
            self._model = WhisperModel(str(path), device="cpu", compute_type="int8",
                                       cpu_threads=max(2, min(8, (os.cpu_count() or 4) // 2)))
            self._name = name

    def text(self, audio: np.ndarray, allowed: list[str]) -> tuple[str, str]:
        """(what was said, language code). Empty text when nobody spoke."""
        with self._lock:
            options = dict(beam_size=1, vad_filter=True, condition_on_previous_text=False, without_timestamps=True)
            one = allowed[0] if len(allowed) == 1 else None
            segments, info = self._model.transcribe(audio, language=one, **options)
            lang = one or info.language
            if not one and allowed and lang not in allowed:
                lang = pick_language(info.all_language_probs or [], allowed)
                segments, _ = self._model.transcribe(audio, language=lang, **options)
            return " ".join(s.text.strip() for s in segments).strip(), lang


class Recorder:
    """Records until stopped, or until the speaker goes quiet."""

    def __init__(self, on_level, on_done) -> None:
        self.on_level, self.on_done = on_level, on_done
        self._stop = threading.Event()
        self._cancel = False
        self.active = False

    def start(self) -> None:
        self._stop.clear()
        self._cancel, self.active = False, True
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self, cancel: bool = False) -> None:
        self._cancel = cancel
        self._stop.set()

    def _run(self) -> None:
        import sounddevice as sd

        chunks: list[np.ndarray] = []
        error = ""
        try:
            def hear(data, frames, when, status):
                chunks.append(data[:, 0].copy())

            with sd.InputStream(samplerate=RATE, channels=1, dtype="float32", callback=hear):
                start, next_check = time.monotonic(), 1.0
                while not self._stop.wait(0.08):
                    now = time.monotonic() - start
                    if chunks:
                        self.on_level(min(1.0, float(np.sqrt(np.mean(chunks[-1] ** 2))) * 12))
                    if now > next_check:
                        next_check = now + 0.4
                        if went_quiet(np.concatenate(chunks)):
                            break
                    if now > MAX_SECONDS:
                        break
        except Exception as e:
            error = f"Could not use the microphone: {e}"
        self.active = False
        audio = np.concatenate(chunks) if chunks else np.zeros(0, "float32")
        if not self._cancel:
            self.on_done(audio, error)


def went_quiet(audio: np.ndarray) -> bool:
    """True once there was speech and then SILENCE_S without any."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    tail = audio[-RATE * 12:]
    speech = get_speech_timestamps(tail, VadOptions(min_silence_duration_ms=300, speech_pad_ms=60))
    return bool(speech) and len(tail) - speech[-1]["end"] > SILENCE_S * RATE
