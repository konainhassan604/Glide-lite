"""Reads Urdu and Hindi replies aloud on this PC. Windows has voices for many other languages, but often not these."""

from __future__ import annotations

import hashlib
import io
import os
import re
import tarfile
import threading
import time
import urllib.request
import wave
from pathlib import Path

SOURCE = "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/"
VOICES = {
    ("ur", "male"): ("vits-piper-ur_PK-fasih-medium", "de64e03109f3c896b7cf910db6d9ffd2703e3d665580d9a19bedbf3e0760d0e4"),
    ("ur", "female"): ("ur-female", "40fa018cb675e1081ee94d90801a6f0404987df8320906461babfc8f9dad9b12"),
    ("hi", "male"): ("vits-piper-hi_IN-pratham-medium", "2084d321e1d2752f2b64ed3012ba27751df01a80da46f52920098cdcb7e35648"),
    ("hi", "female"): ("vits-piper-hi_IN-priyamvada-medium", "399d91cc97eb288725633261f26b715f9a971e3bf7ec4fa1d7910cd0080d37eb"),
}
OWN = {"ur-female": "https://github.com/konainhassan604/Glide/releases/latest/download/"}
INCLUDED = Path(os.environ.get("GLIDE_VOICES") or Path(__file__).parent / "voices")
LANGUAGES = sorted({code for code, _ in VOICES})
URDU_ONLY = re.compile("[ٹڈڑںےھہ]")
HINDI = re.compile("[\u0900-\u097f]")


def language(text: str) -> str:
    """'ur', 'hi', or '' when Windows should read it."""
    urdu, hindi = len(URDU_ONLY.findall(text)), len(HINDI.findall(text))
    return "" if not urdu and not hindi else "hi" if hindi > urdu else "ur"


class Speaker:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self._loaded: dict[str, object] = {}
        self._lock = threading.Lock()
        self._turn = 0

    def prepare(self, code: str, kind: str = "male") -> None:
        """Download once, check it, and load it."""
        key = (code, kind if (code, kind) in VOICES else "male")
        with self._lock:
            if key in self._loaded:
                return
            name, digest = VOICES[key]
            home = INCLUDED / name if (INCLUDED / name / "tokens.txt").exists() else self.folder / name
            if home.parent == self.folder and not (home / "complete").exists():
                self.folder.mkdir(parents=True, exist_ok=True)
                archive = self.folder / f"{name}.tar.bz2"
                fetch(f"{OWN.get(name, SOURCE)}{name}.tar.bz2", archive)
                if hashlib.sha256(archive.read_bytes()).hexdigest() != digest:
                    archive.unlink()
                    raise OSError("the voice download was damaged; it will be tried again next time")
                with tarfile.open(archive) as t:
                    t.extractall(self.folder, filter="data")
                archive.unlink()
                (home / "complete").touch()
            import sherpa_onnx as so

            model = so.OfflineTtsVitsModelConfig(model=str(next(home.glob("*.onnx"))), tokens=str(home / "tokens.txt"),
                                                 data_dir=str(home / "espeak-ng-data"))
            self._loaded[key] = so.OfflineTts(so.OfflineTtsConfig(
                model=so.OfflineTtsModelConfig(vits=model, num_threads=2)))

    def sound(self, text: str, code: str, kind: str = "male"):
        key = (code, kind if (code, kind) in VOICES else "male")
        self.prepare(*key)
        made = self._loaded[key].generate(text, sid=0, speed=1.0)
        return made.samples, made.sample_rate

    def say(self, text: str, code: str, play=None, kind: str = "male") -> None:
        """Sentence by sentence, so it starts soon and stops at once. `play(wav)` uses another player."""
        import numpy as np
        import sounddevice as sd

        self._turn += 1
        turn = self._turn
        for part in filter(None, (p.strip() for p in re.split(r"(?<=[۔।.!?؟])\s+|\n+", text))):
            samples, rate = self.sound(part, code, kind)
            data, step = np.asarray(samples, "float32").reshape(-1, 1), rate // 10
            if turn != self._turn:
                return
            if play:
                play(wav(data, rate))
                continue
            with sd.OutputStream(samplerate=rate, channels=1, dtype="float32") as out:
                for i in range(0, len(data), step):
                    if turn != self._turn:
                        out.abort()
                        return
                    out.write(data[i:i + step])

    def stop(self) -> None:
        self._turn += 1


def windows_voice(text: str, kind: str = "male") -> bytes:
    """A WAV of Windows' own voice (David, Zira and the like), for replies in English and other Latin letters."""
    import tempfile

    import comtypes.client

    speaker = comtypes.client.CreateObject("SAPI.SpVoice", dynamic=True)
    voices = speaker.GetVoices(f"Gender={'Female' if kind == 'female' else 'Male'}", "")
    if voices.Count:
        speaker.Voice = voices.Item(0)
    stream = comtypes.client.CreateObject("SAPI.SpFileStream", dynamic=True)
    path = Path(tempfile.gettempdir()) / f"glide-voice-{os.getpid()}-{threading.get_ident()}.wav"
    try:
        stream.Open(str(path), 3, False)
        speaker.AudioOutputStream = stream
        speaker.Speak(text, 0)
        stream.Close()
        return path.read_bytes()
    finally:
        path.unlink(missing_ok=True)


def latin(text: str) -> bool:
    """English or Roman Urdu: what Windows' own voice can read."""
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and sum(c.isascii() for c in letters) / len(letters) > 0.9


def parts(text: str) -> list[tuple[str, str]]:
    """The reply cut into runs of one language: [("", "English text"), ("ur", "اردو"), ...]. "" is Windows' voice."""
    out: list[tuple[str, str]] = []
    for piece in filter(None, (p.strip() for p in re.split(r"(?<=[۔।.!?؟:])\s+|\n+", text))):
        code = language(piece)
        if not code and not latin(piece):
            if not any(c.isalnum() for c in piece):
                continue
            code = out[-1][0] if out else ""
            if not code and not any(c.isascii() and c.isalnum() for c in piece):
                continue
        if out and out[-1][0] == code:
            out[-1] = (code, f"{out[-1][1]} {piece}")
        else:
            out.append((code, piece))
    return out


def wav(data, rate: int) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((data.clip(-1, 1) * 32767).astype("<i2").tobytes())
    return out.getvalue()


def words(text: str) -> list[str]:
    return re.findall(r"\w+", re.sub("[\u064b-\u0652]", "", text.lower()))


def is_echo(heard: str, spoken: str, share: float = 0.5) -> bool:
    """The microphone picked up our own reply: most of the words are ours."""
    h, s = words(heard), set(words(spoken))
    return not h or sum(w in s for w in h) / len(h) >= share


def fetch(url: str, path: Path) -> None:
    """Resumes after a dropped connection."""
    for attempt in range(1, 21):
        have = path.stat().st_size if path.exists() else 0
        try:
            req = urllib.request.Request(url, headers={"Range": f"bytes={have}-"} if have else {})
            with urllib.request.urlopen(req, timeout=30) as r, open(path, "ab" if r.status == 206 else "wb") as f:
                while chunk := r.read(1 << 16):
                    f.write(chunk)
                total = int(r.headers.get("Content-Range", "/0").split("/")[-1] or 0) or int(r.headers["Content-Length"])
            if path.stat().st_size >= total:
                return
        except OSError as e:
            if getattr(e, "code", 0) == 416:
                return
            if attempt == 20:
                raise
        time.sleep(min(20, 2 * attempt))
    raise OSError("the voice download kept stopping")
