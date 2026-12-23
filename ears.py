"""Live speech recognition through Google Chrome, which hears words while they are spoken.

Chrome sends the sound to Google's speech service. The private alternative is speech.py.
A small Chrome window with its own empty profile does the listening and is hidden once the
user has allowed the microphone there.
"""

from __future__ import annotations

import hmac
import json
import os
import queue
import re
import secrets
import socket
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import win

PORT = 47831
TITLE = "Glide microphone"
LOCALES = {"ar": "ar-EG", "bn": "bn-BD", "zh": "cmn-Hans-CN", "nl": "nl-NL", "en": "en-US", "fr": "fr-FR",
           "de": "de-DE", "gu": "gu-IN", "hi": "hi-IN", "id": "id-ID", "it": "it-IT", "ja": "ja-JP", "ko": "ko-KR",
           "ms": "ms-MY", "ne": "ne-NP", "ps": "ps-AF", "fa": "fa-IR", "pl": "pl-PL", "pt": "pt-BR",
           "pa": "pa-Guru-IN", "ru": "ru-RU", "sd": "sd-PK", "es": "es-ES", "sw": "sw-KE", "ta": "ta-IN",
           "te": "te-IN", "tr": "tr-TR", "uk": "uk-UA", "ur": "ur-PK", "vi": "vi-VN"}
FLAGS = ["--no-first-run", "--no-default-browser-check", "--disable-sync", "--disable-renderer-backgrounding",
         "--disable-background-timer-throttling", "--disable-backgrounding-occluded-windows",
         "--disable-features=CalculateNativeWinOcclusion", "--autoplay-policy=no-user-gesture-required", "--window-size=420,300"]


ENGLISH = set("""a an the is are was i you my me it this that to of in on for and or with from what which who when where how
why can could would should please open close search find go make write show play tell give send turn new next back up down stop
start click scroll type read delete do does not no yes all some about page file window tab browser video email message""".split())
ROMAN_URDU = set("""ka ki ke ko se mein main me hai hain ho hun kar karo kardo karna karen kya kyun aur ya yeh ye woh wo is us
kholo khol band likho likh dhoondo dikhao batao bolo chalao ab nahi nahin mujhe mera meri apna par pe wala wali jao do de
tha thi raha rahi gaya gayi koi kuch sab phir bhi hi to na jo kaise kahan kab""".split())


def pick(heard: dict[str, str]) -> str:
    """The locale that most likely matches what was really spoken."""
    if len(heard) == 1 or "en-US" not in heard:
        return next(iter(heard))
    words = re.findall(r"[a-z']+", heard["en-US"].lower())
    longest = max(len(v.split()) for k, v in heard.items() if k != "en-US")
    if len(words) < longest / 2:
        return next(x for x in heard if x != "en-US")
    english, urdu = sum(w in ENGLISH for w in words), sum(w in ROMAN_URDU for w in words)
    if words and english > urdu and english / len(words) >= 0.25:
        return "en-US"
    return next(x for x in heard if x != "en-US")


def find_chrome() -> str | None:
    roots = (os.environ.get(k, "") for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"))
    paths = (Path(r) / "Google/Chrome/Application/chrome.exe" for r in roots if r)
    return next((str(p) for p in paths if p.is_file()), None)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def server_bind(self) -> None:
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def serve(handler, port: int) -> Server:
    """The usual port, or one of the next few when it is taken. Chrome then asks for the microphone again."""
    for p in range(port, port + 5):
        try:
            return Server(("127.0.0.1", p), handler)
        except OSError:
            if p == port + 4:
                raise
    raise OSError("no free port")


class Ears:
    """`on_event(kind, value)`: ready, partial, text (locale -> words), level, error, played."""

    def __init__(self, page: Path, profile: Path, on_event, port: int = PORT, flags: list[str] | None = None) -> None:
        self.page, self.profile, self.on_event, self.port = page, profile, on_event, port
        self.flags = FLAGS + (flags or [])
        self._token = secrets.token_urlsafe(24)
        self._orders: queue.Queue[dict] = queue.Queue()
        self._state = {"on": False, "langs": ["en-US"]}
        self._sounds: dict[int, bytes] = {}
        self._sound_id = 0
        self._server: ThreadingHTTPServer | None = None
        self._chrome: subprocess.Popen | None = None
        self._seen = 0.0  # when the page last spoke to us
        self._ready = False  # the page got the microphone since Chrome was last started
        self._lock = threading.Lock()
        self._closed = False

    def listen(self, languages: list[str]) -> None:
        """One or two languages. Chrome falls behind with more."""
        self._state = {"on": True, "langs": [LOCALES.get(x, "en-US") for x in languages[:2]]}
        self._open()
        self._orders.put(self._state)

    def pause(self) -> None:
        self._state = {**self._state, "on": False}
        self._orders.put(self._state)

    def play(self, wav: bytes) -> None:
        """Through Chrome, so that its echo canceller keeps our voice out of the microphone."""
        self._sound_id += 1
        self._sounds[self._sound_id] = wav
        self._orders.put({"play": self._sound_id})

    def hush(self) -> None:
        self._sounds.clear()
        self._orders.put({"hush": True})

    def drop(self) -> None:
        """Forget the words heard so far: they were a "stop" and our own voice."""
        self._orders.put({"drop": True})

    def alive(self) -> bool:
        """Chrome is running, or its page was heard from lately (the launcher hands over to an existing Chrome)."""
        return bool(self._chrome and self._chrome.poll() is None) or time.monotonic() - self._seen < 20

    def was_ready(self) -> bool:
        return self._ready

    def pid(self) -> int:
        return self._chrome.pid if self._chrome else 0

    def close(self) -> None:
        with self._lock:
            self._closed = True
            if self._chrome and self._chrome.poll() is None:
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(self._chrome.pid)], capture_output=True,
                               creationflags=0x08000000)
            self._kill_leftovers()
        if self._server:
            threading.Thread(target=self._server.shutdown, daemon=True).start()

    def _kill_leftovers(self) -> None:
        """A Chrome left running on our profile (Glide was ended without closing it) would take over every new
        launch, and each launch would add one more listening window to it."""
        try:
            import psutil

            mine = f"--user-data-dir={self.profile}".lower()
            for proc in psutil.process_iter(["name", "cmdline"]):
                if (proc.info["name"] or "").lower() == "chrome.exe" and mine in (a.lower() for a in proc.info["cmdline"] or []):
                    proc.kill()
        except Exception:
            pass

    def _open(self) -> None:
        with self._lock:
            if self._closed:
                raise OSError("Glide is closing")
            if not self._server:
                self._server = serve(self._handler(), self.port)
                threading.Thread(target=self._server.serve_forever, daemon=True).start()
            if (not self._chrome or self._chrome.poll() is not None) and time.monotonic() - self._seen > 20:
                self._kill_leftovers()
                self._ready = False
                url = f"http://localhost:{self._server.server_port}/?t={self._token}"
                self._chrome = subprocess.Popen([find_chrome() or "chrome", f"--user-data-dir={self.profile}",
                                                 *self.flags, f"--app={url}"])

    def _hide(self) -> None:
        for w in win.windows():
            if w.title == TITLE and w.process.lower() == "chrome.exe":
                win.user32.ShowWindow(w.hwnd, 0)

    def _event(self, kind: str, value) -> None:
        self._seen = time.monotonic()
        if kind == "ready":
            self._ready = True
            self._hide()
        self.on_event(kind, value)

    def _handler(ears):  # noqa: N805
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args) -> None:
                pass

            def allowed(self) -> bool:
                token = self.path.partition("t=")[2]
                ok = (hmac.compare_digest(token.encode(), ears._token.encode())
                      and self.headers.get("Host", "").startswith("localhost:"))
                if not ok:
                    self.send_error(403)
                return ok

            def do_GET(self) -> None:
                if not self.allowed():
                    return
                self.send_response(200)
                if self.path.startswith("/orders"):
                    self.send_header("Content-Type", "text/event-stream")
                    self.end_headers()
                    order = ears._state
                    try:
                        while True:
                            self.wfile.write(f"data: {json.dumps(order)}\n\n".encode())
                            self.wfile.flush()
                            try:
                                order = ears._orders.get(timeout=15)
                            except queue.Empty:
                                order = ears._state
                    except OSError:
                        return
                if self.path.startswith("/sound/"):
                    number = self.path[7:].partition("?")[0]
                    body = ears._sounds.pop(int(number), b"") if number.isdigit() else b""
                    self.send_header("Content-Type", "audio/wav")
                else:
                    body = ears.page.read_bytes()
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self) -> None:
                if not self.allowed():
                    return
                try:
                    d = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 100_000)))
                    kind, value = str(d["k"]), d["v"]
                except (ValueError, KeyError, TypeError):
                    return self.send_error(400)
                ears._event(kind, value)
                self.send_response(204)
                self.end_headers()

        return Handler
