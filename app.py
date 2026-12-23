"""The Glide bar: a small always-on-top strip at the top of the screen that listens, shows and stops."""

from __future__ import annotations

import ctypes
import dataclasses
import json
import re
import os
import subprocess
import sys
import threading
import time
import webbrowser
import zlib
from concurrent.futures import ThreadPoolExecutor
from ctypes import wintypes
from pathlib import Path

import webview

import ears
import engine
import extras
import instant
import permits
import quiet
import server
import brand
import speech
import voice
import wake
import win

DATA = brand.DATA
LITE_FIXED = {"languages": ["ur", "en"], "voice": "male", "narrate": False, "wake": False, "roman": False,
              "practice": False, "history": False, "routines": []}
DEFAULTS = {"version": 3, "languages": [], "talk_language": "", "hearing": "", "voice_model": "fast", "speak": True,
            "practice": False, "roman": False, "model": "haiku", "own_account": False, "voice": "male", "narrate": False, "duck": True, "wake": False, "name": "Noor", "tuck": True, "edge": "top", "x": None, "y": None,
            "history": True, "startup": False, "updates": True, "guided": False, "routines": [], "mic_off": False}
WIDTH, BAR, OPEN = 420, 46, 470
TUCK_S, STRIP = 5, 6
HOLD_S = 0.45
ASIDE_FOR = 4
CHAT_LENGTH = 12
CHAT_STEPS = 15
STARTUP = "--startup" in sys.argv
IDLE_S = 600
CALLED_S = 8


def server_command() -> list[str]:
    if getattr(sys, "frozen", False):
        return [str(Path(sys.executable).with_name(brand.CONTROL))]
    return [sys.executable.replace("pythonw.exe", "python.exe"), str(Path(__file__).with_name("server.py"))]


def read_settings(path: Path) -> dict:
    try:
        saved = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        saved = {}
    if saved.get("version", 1) < 2:
        saved.pop("model", None)
        saved["version"] = 2
    if saved["version"] < 3:  # "Call it by name" now keeps the microphone on: the user turns it on again knowingly
        saved["wake"] = False
        saved["version"] = 3
    return lite(DEFAULTS | {k: v for k, v in saved.items() if k in DEFAULTS})


def lite(s: dict) -> dict:
    if brand.LITE:
        s |= LITE_FIXED
        if s["talk_language"] not in ("ur", "en"):
            s["talk_language"] = "ur"
    return s


def move_in() -> None:
    """This program was called Handsfree before: its settings, voices and sign-in come along."""
    old = brand.LOCAL / "Handsfree"
    if brand.LITE or os.environ.get("GLIDE_DATA") or not old.is_dir():
        return
    try:
        if not DATA.exists():
            old.rename(DATA)
            return
        if (DATA / "settings.json").exists():
            return
        for item in old.iterdir():
            target = DATA / item.name
            if item.name in ("mcp.json", "prompt.md"):
                continue
            if not target.exists():
                item.rename(target)
            elif item.is_dir():
                for child in item.iterdir():
                    if not (target / child.name).exists():
                        child.rename(target / child.name)
    except OSError:
        pass


class App:
    """Methods without an underscore can be called from the page."""

    def __init__(self) -> None:
        move_in()
        DATA.mkdir(parents=True, exist_ok=True)
        self._file = DATA / "settings.json"
        self._settings = read_settings(self._file)
        self._window: webview.Window | None = None
        self._hwnd = 0
        self._claude: engine.Claude | None = None
        self._talking = False
        self._last_word = 0.0
        self._idle_watch: object = None
        self._mic_off = bool(self._settings["mic_off"])  # the user turned the microphone off: it stays off
        self._sends = 0  # requests sent and stops: a recording that led to neither may listen again at once
        self._relaunched_at = -100.0
        self._addressed_at = 0.0
        self._said_at = 0.0
        self._rec_started = 0.0
        self._listen_lock = threading.Lock()
        self._quiet_until = 0.0
        self._speaking = 0
        self._stopped_at = 0.0
        self._active_at = time.monotonic() + 10
        self._opened = False
        self._tucked = False
        self._dragging = False
        self._held_at = 0.0
        self._called_until = 0.0
        self._spoke_at = 0.0
        self._quieter = quiet.Quieter(DATA / "volumes.json", self._is_ours)
        self._speech_round = 0
        self._reply = ""
        self._played = threading.Event()
        self._echo_free = False
        self._notes: list[str] = []
        self._voice = voice.Speaker(brand.SHARED / "voices")
        self._keys = win.Listener(on_hotkey=self._hotkey, on_stop=self.stop)
        self._live = ears.Ears(engine.HERE / "mic.html", DATA / "chrome", self._live_event)
        self._whisper = speech.Recognizer(brand.SHARED / "speech")
        self._mic = speech.Recorder(lambda v: self._page("level", round(v, 3)), self._heard)
        win.APP_PID = os.getpid()
        self._hands = server.Agent(dry_run=self._settings["practice"], listener=self._keys)
        self._permits = self._hands.permits = permits.Permits(str(DATA / "allowed.json"))
        self._hands._heard = str(DATA / "heard.txt")
        if brand.LITE and self._permits.read()["less"]:
            self._permits.set_less(False)
        self._history: list[str] = []
        self._work = ThreadPoolExecutor(1, thread_name_prefix="work")
        self._reminders = extras.Reminders(DATA / "reminders.json", self._remind)
        self._record = extras.History(DATA / "history.json")
        self._errors: list[str] = []
        self._update: dict | None = None
        self._save_lock = threading.Lock()
        self._connecting = threading.Lock()
        self._steps = 0
        self._rid = self._claude_rid = self._next_rid = 0
        self._sound_at, self._sound_pending = -100.0, 0
        self._cold = STARTUP


    def _page(self, kind: str, value="") -> None:
        if kind == "error":
            self._errors = self._errors[-49:] + [time.strftime("%H:%M:%S ") + str(value).split(":")[0][:80]]
        if kind not in ("level", "tucked", "hint"):
            self._active_at = max(self._active_at, time.monotonic())
        if kind in ("say", "remind", "error"):
            self._said_at = time.monotonic()
        if self._window:
            try:
                self._window.evaluate_js(f"receive({json.dumps(kind)}, {json.dumps(value)})")
            except Exception:
                pass

    def ready(self) -> dict:
        threading.Thread(target=self._connect, daemon=True).start()
        threading.Thread(target=self._get_voices, daemon=True).start()
        threading.Thread(target=self._hands._load_apps, daemon=True).start()
        threading.Thread(target=self._warm_eyes, daemon=True).start()
        threading.Thread(target=self._watch_volume, daemon=True).start()
        threading.Thread(target=self._stay_on_top, daemon=True).start()
        threading.Thread(target=self._tuck, daemon=True).start()
        threading.Thread(target=self._keep_listening, daemon=True).start()
        if self._hearing() == "private" and not self._cold:
            threading.Thread(target=self._load_whisper, daemon=True).start()
        self._reminders.start()
        threading.Thread(target=self._watch_updates, daemon=True).start()
        self._settings["startup"] = extras.starts_with_windows()
        if self._settings["startup"] and getattr(sys, "frozen", False) and "--startup" not in (extras.startup_command() or ""):
            try:
                extras.start_with_windows(True)
            except OSError:
                pass
        return {"settings": self._settings, "languages": speech.LANGUAGES, "chrome": bool(ears.find_chrome()),
                "permits": self._permits.read(), "permit_names": permits.REMEMBERABLE,
                "lite": brand.LITE, "app": brand.NAME, "version": brand.VERSION}

    def history(self) -> list[dict]:
        return [{**x, "id": str(x.get("id"))} for x in self._record.items()[::-1]]

    def clear_history(self) -> None:
        self._record.clear()

    def forget_history(self, rid: str) -> None:
        self._record.remove(rid)

    def make_report(self) -> str:
        """A text file on the desktop, shown in Explorer, for the user to send when something goes wrong."""
        path = extras.report(self._settings, self._errors, engine.find_claude() or "", ears.find_chrome() or "")
        subprocess.Popen(["explorer", "/select,", str(path)])
        return str(path)

    def _watch_updates(self) -> None:
        time.sleep(20)
        while self._window:
            if self._settings["updates"] and getattr(sys, "frozen", False):
                try:
                    self._update = extras.check_update(brand.SETUP)
                    if self._update:
                        self._page("update", self._update["version"])
                except Exception:
                    pass
            time.sleep(24 * 3600)

    def update_now(self) -> None:
        info = self._update
        if not info:
            return

        def run():
            try:
                self._page("step", "Downloading the update")
                path = extras.download_update(info, lambda done, total: self._page("updating", round(100 * done / (total or 1))))
                self._page("step", "Starting the update")
                extras.run_setup(path)
                self._page("say", f"The setup is open. Choose Yes there; it closes {brand.NAME} and installs the update.")
            except Exception as e:
                self._page("error", f"The update did not work: {e}")
                self._page("update", info["version"])
            if not (self._claude and self._claude.busy):
                self._page("done")

        threading.Thread(target=run, daemon=True).start()

    def _remind(self, item: dict, missed: bool) -> None:
        what = item.get("what") or ("Time is up." if item.get("kind") == "timer" else "")
        text = ("Missed reminder" if missed else "Reminder") + (f": {what}" if what else "")
        if item.get("kind") == "timer" and not missed:
            text = "Timer: time is up."
        import winsound
        winsound.MessageBeep(0x40)
        self._page("remind", text)
        self._speak(what if what and item.get("kind") != "timer" else text)

    def allow_less(self, on: bool) -> None:
        self._permits.set_less(on)

    def allow_all(self, on: bool, money: bool) -> dict:
        """Glide Lite's one switch: nothing asks first. Paying and deleting have a switch of their own."""
        self._permits.set_all(on, money)
        if self._claude:
            self._work.submit(self._fresh_start)
        return self._permits.read()

    def forget_permit(self, kind: str, app: str) -> dict:
        self._permits.forget(kind, app)
        return self._permits.read()

    def get_permits(self) -> dict:
        return self._permits.read()

    def _spot(self, w: int, h: int, tucked: bool = False) -> tuple[int, int]:
        """Where the bar belongs. Stuck to an edge of the screen (top, bottom, left or right) it sits flush against it,
        and tucked away only a strip of it is left in sight. Not stuck, it stays where it was put."""
        hwnd, area = wintypes.HWND(self._hwnd), wintypes.RECT()
        win.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(area), 0)
        strip = round(STRIP * win.user32.GetDpiForWindow(hwnd) / 96)
        x, y, edge = self._settings["x"], self._settings["y"], self._settings["edge"]
        x = (area.left + area.right - w) // 2 if not isinstance(x, int) else x
        y = (area.top if edge in ("top", "bottom") else (area.top + area.bottom - h) // 2) if not isinstance(y, int) else y
        x, y = max(area.left, min(x, area.right - w)), max(area.top, min(y, area.bottom - h))
        if not self._settings["tuck"]:
            return x, y
        if edge == "bottom":
            return x, area.bottom - strip if tucked else area.bottom - h
        if edge == "left":
            return area.left + strip - w if tucked else area.left, y
        if edge == "right":
            return area.right - strip if tucked else area.right - w, y
        return x, area.top + strip - h if tucked else area.top

    def size(self, opened: bool) -> None:
        self._opened = opened
        self._active_at = max(self._active_at, time.monotonic())
        if not self._hwnd:
            return
        hwnd, area = wintypes.HWND(self._hwnd), wintypes.RECT()
        win.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(area), 0)
        scale = win.user32.GetDpiForWindow(hwnd) / 96
        w, h = round(WIDTH * scale), min(round((OPEN if opened else BAR) * scale), area.bottom - area.top - 20)
        self._tucked = False
        win.user32.SetWindowPos(hwnd, wintypes.HWND(-1), *self._spot(w, h), w, h, 0x0010)

    def drag(self) -> None:
        """The mouse went down on the handle: the bar follows it until the button is let go."""
        if self._hwnd and not self._dragging:
            self._dragging = True
            threading.Thread(target=self._follow, daemon=True).start()

    def _follow(self) -> None:
        try:
            hwnd, box, start, now = wintypes.HWND(self._hwnd), wintypes.RECT(), wintypes.POINT(), wintypes.POINT()
            win.user32.GetWindowRect(hwnd, ctypes.byref(box))
            win.user32.GetCursorPos(ctypes.byref(start))
            while self._window and win.user32.GetAsyncKeyState(1) & 0x8000:
                win.user32.GetCursorPos(ctypes.byref(now))
                win.user32.SetWindowPos(hwnd, None, box.left + now.x - start.x, box.top + now.y - start.y, 0, 0,
                                        0x0001 | 0x0004 | 0x0010)
                time.sleep(0.008)
        finally:
            self._active_at = time.monotonic()
            self._dragging = False

    def quit(self) -> None:
        if self._window:
            self._window.destroy()


    def _account(self) -> Path | None:
        return DATA / "account" if self._settings["own_account"] else None

    def _connect(self) -> None:
        try:
            with self._connecting:
                if self._window:
                    self._connect_now()
        except Exception as e:
            self._page("error", f"Could not start Claude: {e}")

    def _connect_now(self) -> None:
        path = engine.find_claude()
        if not path:
            return self._page("setup", "install")
        who = engine.account(path, self._account())
        self._page("account", {"email": who.get("email") or "", "plan": who.get("subscriptionType") or "",
                               "own": self._settings["own_account"]})
        if not who.get("loggedIn"):
            return self._page("setup", "login")
        if self._claude:
            self._claude.close()
        self._steps = 0
        self._history.clear()
        self._notes.clear()
        s = self._settings
        self._claude = engine.Claude(path, server_command(), DATA, self._from_claude, s["model"], s["practice"],
                                     s["roman"], self._account())
        self._claude.narrate, self._claude.voice = s["narrate"], s["voice"]
        self._claude.forget()
        self._claude.start()
        if not self._cold:
            self._claude.warm()
        self._page("connected", str(who.get("subscriptionType") or ""))

    def recheck(self) -> None:
        threading.Thread(target=self._connect, daemon=True).start()

    def get_claude(self) -> None:
        webbrowser.open("https://code.claude.com/docs/en/setup")

    def login(self) -> None:
        """Anthropic's own sign-in, in its own window."""
        path = engine.find_claude()

        def run():
            subprocess.run([path, "auth", "login"], creationflags=0x10, env=engine.account_env(self._account()))
            self._connect()

        if path:
            threading.Thread(target=run, daemon=True).start()

    def switch_account(self) -> None:
        """Sign in with another account for Glide only. The PC's normal Claude sign-in is left alone."""
        self.save({"own_account": True})
        (DATA / "account").mkdir(exist_ok=True)
        self.login()

    def use_pc_account(self) -> None:
        self.save({"own_account": False})
        self.recheck()

    def _from_claude(self, kind: str, text: str) -> None:
        text, aloud = engine.split_speech(text) if kind == "say" else (text, "")
        if kind == "say" and not text:
            return
        self._page(kind, text)
        if kind == "say":
            self._history.append(f"You: {text[:200]}")
            if self._settings["history"]:
                self._record.answer(text, self._claude_rid)
            self._speak(aloud)
        elif kind == "step":
            self._steps += 1
        elif kind == "turn":
            if self._next_rid:
                self._claude_rid, self._next_rid = self._next_rid, 0
        elif kind == "done":
            self._sound_pending = 0
            self._set_heard(0)
            self._work.submit(self._shorten)
            self._listen_again()

    def _warm_up(self, warm: bool = True) -> None:
        """After starting with Windows, things load when the user first needs them, not at sign-in."""
        self._cold = False
        if self._hearing() == "private":
            threading.Thread(target=self._load_whisper, daemon=True).start()
        if warm and self._claude and not self._claude.busy:
            self._work.submit(self._claude.warm)

    def again(self, text: str) -> None:
        """History's Do again: the same request, which Claude should carry out again even if it did it before."""
        self.send(text, again=True)

    def send(self, text: str, others: list[str] | None = None, spoken: bool = False, again: bool = False) -> None:
        text = text.strip()
        if self._cold:
            self._warm_up(warm=False)
        if text and self._claude:
            self._sends += 1
            self._page("user", text)
            rid = self._record.add(text) if self._settings["history"] else 0
            playing = self._mark_heard(spoken)
            self._work.submit(self._do, text, others or [], rid, playing, again)

    def _mark_heard(self, spoken: bool) -> bool:
        """Speech heard while another program is really making sound may be a video talking, not the user: until that
        request is done, nothing goes ahead on a standing permission ("always allow", "do everything"). The mark is
        only raised while Claude is busy, never lowered, and cleared when the work is done."""
        playing = spoken and (time.monotonic() - self._sound_at < 15 or self._other_sound())
        if playing:
            self._sound_pending += 1
            self._set_heard(time.time() + 3600)
        elif not (self._claude and self._claude.busy) and not self._sound_pending:
            self._set_heard(0)
        return playing

    def _set_heard(self, until: float) -> None:
        try:
            extras.write_json(DATA / "heard.txt", until)
        except OSError:
            pass

    def _other_sound(self, samples: int = 3) -> bool:
        """Another program is making sound now (its meter moves), not just holding an idle audio session."""
        try:
            import comtypes
            from pycaw.pycaw import IAudioMeterInformation

            try:
                comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
            except OSError:
                pass
            for s in quiet.Quieter._from_windows():
                if s.State == 1 and not self._is_ours(s.ProcessId):
                    meter = s._ctl.QueryInterface(IAudioMeterInformation)
                    peak = 0.0
                    for _ in range(samples):
                        peak = max(peak, meter.GetPeakValue())
                        time.sleep(0.03)
                    if peak > 0.01:
                        return True
            return False
        except Exception as e:
            self._errors = self._errors[-49:] + [time.strftime("%H:%M:%S ") + f"Sound check failed: {type(e).__name__}"]
            return True

    def _fresh_start(self) -> None:
        if self._history:
            self._notes.append("earlier in this conversation: " + " / ".join(self._history[-8:]))
        self._history.clear()
        self._steps = 0
        was = self._claude.busy
        self._claude.reset()
        self._claude.warm()
        self._after_reset(was)

    def _after_reset(self, was_busy: bool) -> None:
        """A turn cut short by a reset never says it is done: say so here."""
        if was_busy:
            self._sound_pending = 0
            self._set_heard(0)
            self._page("done")
            self._listen_again()

    def _shorten(self) -> None:
        """Every request carries the whole conversation, old screenshots too, so start again now and then."""
        if (sum(x.startswith("User:") for x in self._history) < CHAT_LENGTH and self._steps < CHAT_STEPS) or self._claude.busy:
            return
        self._steps = 0
        self._notes.append("earlier in this conversation: " + " / ".join(self._history[-8:]))
        self._history.clear()
        self._claude.reset()
        self._claude.warm()

    def _quick_done(self, playing: bool) -> None:
        if playing:
            self._sound_pending = max(0, self._sound_pending - 1)
        if not self._claude.busy:
            if not self._sound_pending:
                self._set_heard(0)
            self._page("done")

    def _do(self, text: str, others: list[str], rid: int = 0, playing: bool = False, again: bool = False) -> None:
        """Common requests run at once. Everything else goes to Claude together with what is on the screen."""
        self._rid = rid
        try:
            careful = playing and self._settings["wake"]  # perhaps a video said the name: Claude and its checks decide
            todo = instant.routine(text, self._settings["routines"]) if not self._claude.busy and not careful else None
            if todo:
                lines, started = [x for x in todo["steps"] if x.strip()], self._stopped_at
                while lines and self._stopped_at == started:
                    done = self._quick(lines[0], [])
                    if done == "stopped" or self._stopped_at != started:
                        lines = []
                        break
                    if not done:
                        break
                    lines.pop(0)
                if not lines:
                    self._quick_done(playing)
                    return self._listen_again()
                text, others = "Do these one after another:\n" + "\n".join(f"{i}. {x}" for i, x in enumerate(lines, 1)), []
            elif self._quick(text, others, careful):
                self._quick_done(playing)
                return self._listen_again()
            screen, jpeg = "", b""
            if not self._claude.busy:
                screen, *image = self._hands.look(fresh=self._claude.needs_picture)
                win.save_view(self._hands.view, str(DATA / "view.json"))
                jpeg = image[0].data if image else b""
                self._claude.needs_picture = False
            else:
                (DATA / "view.json").unlink(missing_ok=True)
            if self._notes:
                screen += "\nAlready done by Glide since your last message: " + " | ".join(self._notes[-5:])
                self._notes.clear()
            self._history.append(f"User: {text[:200]}")
            if self._claude.busy:
                self._next_rid = rid
            else:
                self._claude_rid = rid
            if again:
                text += "\n<note>The user chose Do again in History: do this again now, even if it was done before.</note>"
            for other in others:
                text += f"\n<also_heard>{other}</also_heard>"
            if not self._claude.send(text, screen, jpeg):
                self._page("done")
        except Exception as e:
            self._page("error", f"That did not work: {e}")
            self._page("done")

    def _quick(self, text: str, others: list[str], careful: bool = False) -> bool:
        """Done here without Claude: volume, screenshots, locking, reminders, opening and closing. False otherwise."""
        said = [text, *others]
        cmd = next(filter(None, map(instant.local, said)), None)
        if cmd:
            self._answer(self._local(cmd))
            return True
        if self._claude.busy or careful:
            return False
        self._hands._apps_ready.wait(3)
        steps = next(filter(None, (instant.close(t, self._hands._apps) for t in said)), None) or \
            next(filter(None, (instant.match(t, self._hands._apps) for t in said)), None)
        if not steps:
            return False
        self._page("step", engine.describe_step("act", {"steps": steps}))
        started = self._stopped_at
        self._hands._uncover()
        self._hands.view = dataclasses.replace(self._hands.view, front=win.foreground())
        log = self._hands.act([server.Step(**s) for s in steps], look_after=False)[0]
        if self._stopped_at != started:
            return "stopped"
        if log.startswith(("Refused", "The user stopped")):
            self._answer(log if log.startswith("Refused") else "OK, I left it.")
            return "stopped"
        if not log.startswith("1. ") or re.search(r"(?m)^\d+\. FAILED ", log):
            return False
        self._claude.needs_picture = True
        if re.search(r"(?m)^\d+\. STOPPED: ", log):
            self._answer("OK, I left it.")
            return "stopped"
        self._notes.append(f'"{text}": {log}')
        return True

    def _local(self, cmd: tuple) -> str:
        kind = cmd[0]
        if kind == "volume":
            extras.volume(cmd[1])
            return {"up": "Volume up.", "down": "Volume down.", "mute": "Sound muted.", "unmute": "Sound on."}[cmd[1]]
        if kind == "screenshot":
            return f"Screenshot saved: {extras.screenshot()}"
        if kind == "lock":
            self._end_talk()
            extras.lock()
            return "Locked. The microphone is off."
        if kind == "cancel":
            n = self._reminders.cancel(cmd[1])
            return f"Cancelled {n} reminder{'s' * (n != 1)}." if n else "There were no reminders."
        at = self._reminders.add(cmd[1], cmd[2] if kind == "remind" else "", kind)
        what = f": {cmd[2]}" if kind == "remind" and cmd[2] else ""
        return f"Timer set for {extras.when(at)}." if kind == "timer" else f"I will remind you at {extras.when(at)}{what}."

    def _answer(self, text: str) -> None:
        self._page("say", text)
        if self._settings["history"]:
            self._record.answer(text, self._rid)
        if not text.startswith(("Screenshot saved", "Locked", "Volume", "Sound")) and not self._own_voice():
            self._speak(text)

    def stop(self) -> None:
        self._stopped_at = time.monotonic()
        self._sends += 1
        self._hush()
        if self._mic.active:
            self._mic.stop(cancel=True)
        if self._claude and self._claude.busy:
            self._claude.stop()
        self._keys.stopped.clear()
        self._page("stopped")
        self._listen_again()

    def new_chat(self) -> None:
        self._hush()
        self._notes.clear()
        self._history.clear()
        self._steps = 0
        if self._claude:
            was = self._claude.busy
            self._claude.reset()
            self._after_reset(was)


    def _speak(self, text: str) -> None:
        if not self._settings["speak"]:
            return
        self._hush()
        self._echo_free = False
        self._reply = f"{self._reply[-300:]} {text}"
        if voice.parts(text):
            threading.Thread(target=self._read_aloud, args=(text,), daemon=True).start()

    def _read_aloud(self, text: str) -> None:
        """Each part in the voice of its own language: English read from the screen, then Urdu, and so on."""
        self.speaking(True)
        mine = self._speech_round
        try:
            through_chrome = self._talking and self._hearing() == "live"
            kind = self._settings["voice"]
            if through_chrome:
                self._echo_free = True
                self._played.clear()
            for code, part in voice.parts(text):
                if mine != self._speech_round:
                    return
                if code:
                    self._voice.say(part, code, self._live.play if through_chrome else None, kind)
                    continue
                sound = voice.windows_voice(part, kind)
                if mine != self._speech_round:
                    return
                if through_chrome:
                    self._live.play(sound)
                else:
                    import winsound

                    winsound.PlaySound(sound, winsound.SND_MEMORY)
            if through_chrome and mine == self._speech_round:
                self._played.clear()
                self._live.play(b"")
                self._played.wait(240)
        except Exception as e:
            self._page("note", f"Could not read that aloud: {e}")
        finally:
            self.speaking(False)

    def speaking(self, now: bool) -> None:
        self._speaking = max(0, self._speaking + (1 if now else -1))
        if not now:
            self._quiet_until = time.monotonic() + 0.3

    def _own_voice(self) -> bool:
        return bool(self._speaking) or time.monotonic() < self._quiet_until

    def _hush(self) -> None:
        self._speech_round += 1
        self._voice.stop()
        self._live.hush()
        self._played.set()
        self._page("hush")

    def _get_voices(self) -> None:
        for code in voice.LANGUAGES:
            if self._settings["speak"] and code in self._settings["languages"]:
                try:
                    self._voice.prepare(code, self._settings["voice"])
                except Exception:
                    pass

    def _is_ours(self, pid: int) -> bool:
        """This program, or the Chrome that speaks for it. The user's own Chrome is not ours."""
        import psutil

        mine = {os.getpid(), self._live.pid()} - {0}
        try:
            p = psutil.Process(pid)
            return pid in mine or any(x.pid in mine for x in p.parents())
        except psutil.Error:
            return False

    def _warm_eyes(self) -> None:
        """The first look at the screen loads Windows' accessibility parts, which takes seconds. Do it now."""
        try:
            self._work.submit(self._hands.look_without_moving).result(30)
        except Exception:
            pass

    def _in_use(self, over: bool) -> bool:
        """Something is going on, or just was: then the bar stays in sight."""
        if (not self._settings["tuck"] or self._opened or over or self._own_voice() or (self._mic.active and not self._settings["wake"])
                or (self._claude and self._claude.busy)):
            self._active_at = max(self._active_at, time.monotonic())
        return time.monotonic() - self._active_at < TUCK_S

    def _tuck(self) -> None:
        """Like a notch: idle, the bar slides out of the way until only a strip is left at its edge of the screen.
        The mouse on that strip, or anything happening, slides it back. Dragged, it sticks to the nearest edge."""
        hover = aside = 0.0
        while self._window:
            time.sleep(0.06)
            if not self._hwnd:
                continue
            try:
                hwnd, box, at = wintypes.HWND(self._hwnd), wintypes.RECT(), wintypes.POINT()
                if not win.user32.GetWindowRect(hwnd, ctypes.byref(box)) or win.user32.IsIconic(hwnd):
                    continue
                if win.user32.GetPropW(hwnd, win.ASIDE):
                    win.user32.RemovePropW(hwnd, win.ASIDE)
                    aside = time.monotonic() + ASIDE_FOR
                if time.monotonic() < aside:
                    continue
                win.user32.GetCursorPos(ctypes.byref(at))
                over = box.left - 2 <= at.x < box.right + 2 and box.top - 2 <= at.y < box.bottom + 2
                if self._dragging or (over and win.user32.GetAsyncKeyState(1) & 0x8000):
                    continue
                w, h = box.right - box.left, box.bottom - box.top
                if not self._opened and not self._tucked and (box.left, box.top) != self._spot(w, h):
                    self._remember(box)
                hover = (hover or time.monotonic()) if over else 0.0
                shown = self._in_use(bool(over and (not self._tucked or time.monotonic() - hover > 0.12)))
                if shown == self._tucked:
                    self._tucked = not shown
                    self._page("tucked", self._settings["edge"] if self._tucked else "")
                gx, gy = self._spot(w, h, self._tucked)
                while self._window and (box.left, box.top) != (gx, gy) and not self._dragging:
                    dx, dy = (gx - box.left) * 0.4, (gy - box.top) * 0.4
                    box.left = gx if abs(dx) < 1 else box.left + round(dx)
                    box.top = gy if abs(dy) < 1 else box.top + round(dy)
                    win.user32.SetWindowPos(hwnd, None, box.left, box.top, 0, 0, 0x0001 | 0x0004 | 0x0010)
                    time.sleep(0.014)
            except Exception:
                time.sleep(1)

    def _remember(self, box) -> None:
        """Where the bar was dragged to, and with that the edge of the screen nearest to it."""
        area = wintypes.RECT()
        win.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(area), 0)
        gaps = {"top": box.top - area.top, "bottom": area.bottom - box.bottom, "left": box.left - area.left,
                "right": area.right - box.right}
        self._settings |= {"x": box.left, "y": box.top, "edge": min(gaps, key=gaps.get)}
        self._write_settings()
        self._page("edge", self._settings["edge"])

    def _stay_on_top(self) -> None:
        """Some programs push in front of always-on-top windows; take the place back now and then."""
        while self._window:
            if self._hwnd:
                win.user32.SetWindowPos(wintypes.HWND(self._hwnd), wintypes.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
            time.sleep(1.5)

    def _watch_volume(self) -> None:
        """Other programs go quieter while the microphone is on, and quieter still while the user speaks."""
        lowered, checked = False, 0.0
        try:
            self._quieter.recover()
            while self._window:
                if self._talking and time.monotonic() - checked > 1:
                    checked = time.monotonic()
                    if self._other_sound(samples=1):
                        self._sound_at = checked
                wanted = not self._settings["wake"] or (self._claude and self._claude.busy) or \
                    time.monotonic() < self._called_until or time.monotonic() - self._addressed_at < 5
                if self._talking and self._settings["duck"] and wanted:
                    speaking = time.monotonic() - self._spoke_at < 2 or self._own_voice()
                    self._quieter.set(quiet.SPEAKING if speaking else quiet.LISTENING)
                    lowered = True
                elif lowered:
                    self._quieter.set(None)
                    lowered = False
                time.sleep(0.25)
            self._quieter.set(None)
        except Exception as e:
            self._page("note", f"Other programs could not be turned down: {e}")


    def _hearing(self) -> str:
        """'live' (Chrome and Google), 'private' (this PC), or '' until the user chooses."""
        chosen = self._settings["hearing"]
        return "private" if chosen == "live" and not ears.find_chrome() else chosen

    def _languages(self) -> list[str]:
        """One language hears best. Auto listens for the first one that is not English together with English."""
        ticked, chosen = self._settings["languages"], self._settings["talk_language"]
        others = [x for x in ticked if x != "en"]
        if chosen == "auto" and len(ticked) > 1:
            return others[:1] + ["en"] if "en" in ticked else others[:2]
        if chosen in ticked:
            return [chosen]
        return (others or ticked or ["en"])[:1]

    def talk(self) -> None:
        """Start a conversation, or end it. Pressed by the user."""
        if self._talking:
            self._set_mic_off(True)
            return self._end_talk()
        self._set_mic_off(False)
        self._start_talk()

    def _set_mic_off(self, off: bool, remember: bool = True) -> None:
        """The user's own choice is remembered across restarts. A failure only keeps it off until the next start."""
        self._mic_off = off
        if remember and self._settings["mic_off"] != off:
            self._settings["mic_off"] = off
            self._write_settings()

    def _keep_listening(self) -> None:
        """With "Call it by name" on, the microphone stays on, so saying the name is enough: no need to press Talk.
        It stays off after the user turns it off, and rests while the PC is locked. Live voice that lost its Chrome
        window gets a new one."""
        while self._window:
            time.sleep(2)
            try:
                s, how = self._settings, self._hearing()
                if self._talking and how == "live" and not self._live.alive():
                    if self._live.was_ready() and time.monotonic() - self._relaunched_at > 60:
                        self._relaunched_at = time.monotonic()  # Chrome went away after it was listening: once
                        self._live.listen(self._languages())
                    else:  # closed before it got the microphone, or again: leave it to the user
                        self._set_mic_off(True, remember=False)
                        self._end_talk()
                        self._page("error", "The microphone window closed. Press Talk to start again.")
                if not s["wake"] or not how or not self._claude:
                    continue
                if win.locked():
                    if self._talking:
                        self._end_talk()
                    continue
                if self._talking or self._mic_off or not self._window:
                    continue
                if how == "private" and not self._whisper.ready_now(s["voice_model"]):
                    if self._cold:
                        self._warm_up(warm=False)
                    continue
                self._start_talk(auto=True)
            except Exception as e:
                self._errors = self._errors[-49:] + [time.strftime("%H:%M:%S ") + f"Listening check failed: {type(e).__name__}"]

    def _start_talk(self, auto: bool = False) -> None:
        if self._talking or not self._window:
            return
        if not self._hearing():
            return self._page("choose")
        if self._cold:
            self._warm_up(warm=not auto)  # opened by itself at sign-in: Claude starts with the first request
        self._talking = True
        self._last_word = time.monotonic()
        threading.Thread(target=self._close_when_idle, daemon=True).start()
        self._page("talking", True)
        if self._hearing() == "live":
            try:
                self._live.listen(self._languages())
            except OSError as e:
                self._end_talk()
                self._page("error", f"Live voice could not start: {e}")
        else:
            self._listen_again()

    def _close_when_idle(self) -> None:
        mine = self._idle_watch = object()
        while self._talking and mine is self._idle_watch:
            if not self._settings["wake"] and time.monotonic() - self._last_word > IDLE_S:
                self._end_talk()
                return self._page("note", "The microphone was closed because nobody had spoken for a while.")
            time.sleep(2)

    def _end_talk(self) -> None:
        self._talking = False
        self._live.pause()
        if self._mic.active:
            self._mic.stop(cancel=True)
        self._page("talking", False)

    def _live_event(self, kind: str, value) -> None:
        if kind == "level":
            self._page("level", value)
        elif kind == "played":
            self._played.set()
        elif kind == "barge" and value == "hold":
            self._held_at = time.monotonic()
        elif kind == "barge" and value == "stop":
            self._hush()
            self._speaking, self._quiet_until = 0, 0.0
        elif kind == "sound-error":
            self._page("note", f"Could not play the reply: {value}")
        elif kind in ("partial", "partial-other", "partial-raw"):
            if self._stop_now(str(value)):
                self._live.drop()
                return self.stop()
            if kind != "partial":
                return
            if self._settings["wake"] and not self._addressed([str(value)])[0]:
                return
            self._spoke_at = self._addressed_at = time.monotonic()
            if self._interrupts(str(value)):
                self._page("hearing", str(value))
        elif kind == "text" and self._talking and isinstance(value, dict) and value:  # live voice
            heard = {str(k): str(v) for k, v in value.items()}
            best = ears.pick(heard)
            self._said(heard[best], [v for k, v in heard.items() if k != best])
        elif kind == "error":
            self._set_mic_off(True, remember=False)
            self._end_talk()
            self._page("error", {
                "not-allowed": "Chrome did not get permission to use the microphone. Press Talk and choose Allow.",
                "no-microphone": "No microphone was found.",
            }.get(str(value), "Live voice lost its connection. Check the internet, or choose private voice in Settings."))

    def _interrupts(self, text: str) -> bool:
        """The user may talk over a reply: it goes quiet and listens. Its own echo does not count."""
        if not self._own_voice():
            return True
        if self._echo_free:
            if voice.is_echo(text, self._reply, 0.4) or len(voice.words(text)) < 3:
                return False
        elif voice.is_echo(text, self._reply) or len(voice.words(text)) < 2:
            return False
        elif not voice.language(self._reply) and self._languages() != ["en"]:
            return False
        self._hush()
        self._speaking, self._quiet_until = 0, 0.0
        return True

    def _stop_now(self, text: str) -> bool:
        """"Stop" said over a reply that is being read out: it ends what was heard, among the echo of our own voice."""
        said = instant.ends_stop(text)
        rest = wake.called(text, self._settings["name"]) or text
        if instant.local(rest) or instant.close(rest, self._hands._apps):
            return False
        if not said or not (self._own_voice() or (self._claude and self._claude.busy)):
            return False
        if not self._own_voice():
            return instant.is_stop(text)
        ours = set(voice.words(self._reply))
        return not any(w in ours or instant.SAME.get(w) in ours for w in said)

    def _addressed(self, versions: list[str], final: bool = False, began: float = 0.0) -> tuple[bool, str, list[str]]:
        """(meant for us, the request without the name, the other versions of it). `began`: when the recording of
        these words started; a request that began while it was still waiting after its name counts."""
        rest = [wake.called(v, self._settings["name"]) for v in versions]
        if any(r is not None for r in rest):
            rest = [v if r is None else r for r, v in zip(rest, versions)]
        elif min(time.monotonic(), began or time.monotonic()) < self._called_until:
            rest = versions
        else:
            return False, "", []
        if final:
            self._called_until = 0.0
        return True, rest[0], rest[1:]

    def _said(self, text: str, others: list[str] | None = None, began: float = 0.0) -> None:
        """`others`: the same words as another language's recogniser wrote them."""
        self._last_word = time.monotonic()
        if any(map(instant.is_stop, [text, *(others or [])])) or any(map(self._stop_now, [text, *(others or [])])):
            return self.stop()
        if time.monotonic() - self._stopped_at < 3 and len(voice.words(text)) < 3:
            return self._page("hearing", "")
        if any(map(instant.is_quiet, [text, *(others or [])])):
            self._set_mic_off(True)
            return self._end_talk()
        if self._settings["wake"]:
            heard = text
            mine, text, others = self._addressed([text, *(others or [])], final=True, began=began)
            if not mine:
                if not self._own_voice() and time.monotonic() - self._said_at > 8:  # never over an answer
                    self._page("hint", f'Heard "{heard[:60]}", but not the name {self._settings["name"]}.')
                return
            self._addressed_at = time.monotonic()
            if not text:
                self._called_until = time.monotonic() + CALLED_S
                self._ding()
                return self._page("called")
        if not self._interrupts(text):
            if time.monotonic() - self._held_at < 6 and self._own_voice() and not voice.is_echo(text, self._reply, 0.4):
                self._hush()
                self._speaking, self._quiet_until = 0, 0.0
            return self._page("hearing", "")
        self.send(text, others, spoken=True)

    def _ding(self) -> None:
        """A short sound: it heard its name and listens for the request."""
        try:
            import winsound
            winsound.MessageBeep(0)
        except Exception:
            pass

    def _listen_again(self) -> None:
        """Private voice records one request at a time; live voice never stops."""
        if not self._talking or self._hearing() != "private":
            return

        def run():
            time.sleep(0.3)
            while self._own_voice():
                time.sleep(0.1)
            with self._listen_lock:
                if self._talking and not self._mic.active and not (self._claude and self._claude.busy):
                    self._rec_started = time.monotonic()
                    self._mic.start()

        threading.Thread(target=run, daemon=True).start()

    def _load_whisper(self) -> None:
        self._page("voice", "loading")
        try:
            self._whisper.load(self._settings["voice_model"], lambda a, b: self._page("download", [a, b]))
            self._page("voice", "ready")
        except Exception as e:
            self._page("voice", "failed")
            self._page("error", f"Private voice is not available: {e}")

    def _heard(self, audio, error: str) -> None:
        if error:
            self._set_mic_off(True, remember=False)
            self._end_talk()
            return self._page("error", error)
        if not self._settings.get("wake"):  # listening all the time, most of what it hears is not for it
            self._page("step", "Writing down what you said")
        began, sends = self._rec_started, self._sends
        try:
            text, _ = self._whisper.text(audio, self._languages())
        except Exception as e:
            if not self._whisper.ready_now(self._settings["voice_model"]):  # no model: listening again cannot help
                self._set_mic_off(True, remember=False)
                self._end_talk()
                return self._page("error", f"Private voice is not ready: {e}")
            self._page("error", f"Could not understand the recording: {e}")
            return self._listen_again()
        if not self._settings.get("wake"):
            self._page("heard")
        try:
            if text:
                self._said(text, began=began)
        finally:
            if self._sends == sends:  # nothing was sent or stopped: the next request may come at once
                self._listen_again()

    def _hotkey(self) -> None:
        """Ctrl+Alt+Space: tap to start or end a conversation, or hold it while speaking. With "Call it by name"
        listening, holding it is like saying the name, and only a tap turns the microphone off."""
        was, off, start = self._talking, self._mic_off, time.monotonic()
        named = was and self._settings["wake"]
        if named:
            self._called_until = time.monotonic() + CALLED_S
        else:
            self.talk()

        def release():
            while win.user32.GetAsyncKeyState(0x20) & 0x8000:
                time.sleep(0.02)
                if named:
                    self._called_until = time.monotonic() + CALLED_S
            held = time.monotonic() - start > HOLD_S
            if named and not held:
                self._called_until = 0.0
                self.talk()
            elif not was and held:
                time.sleep(1.2)
                self._end_talk()
                self._set_mic_off(off)  # a one-off hold leaves the microphone as the user had it

        threading.Thread(target=release, daemon=True).start()


    def _write_settings(self) -> None:
        with self._save_lock:
            try:
                extras.write_json(self._file, self._settings)
            except OSError as e:
                self._page("error", f"Settings could not be saved: {e}")

    def save(self, changes: dict) -> None:
        old, s = dict(self._settings), self._settings
        s |= {k: v for k, v in changes.items() if k in DEFAULTS}
        lite(s)
        s["languages"] = [x for x in s["languages"] if x in speech.LANGUAGES]
        if s["talk_language"] not in s["languages"] and s["talk_language"] != "auto":
            s["talk_language"] = ""
        if s["voice_model"] not in speech.MODELS:
            s["voice_model"] = "fast"
        if s["edge"] not in ("top", "bottom", "left", "right"):
            s["edge"] = "top"
        self._write_settings()
        if (old["edge"], old["tuck"]) != (s["edge"], s["tuck"]):
            self.size(self._opened)
        changed = {k for k in s if s[k] != old[k]}
        if "hearing" in changed and self._talking:
            self._end_talk()
        if "wake" in changed:
            self._mic_off = s["mic_off"] = False
            if not s["wake"] and self._talking:
                self._end_talk()
        if changed & {"hearing", "voice_model"} and s["hearing"] == "private":
            threading.Thread(target=self._load_whisper, daemon=True).start()
        if changed & {"languages", "talk_language"} and self._talking and self._hearing() == "live":
            self._live.listen(self._languages())
        if not s["speak"]:
            self._hush()
        if "startup" in changed:
            s["startup"] = extras.start_with_windows(s["startup"])
        if "history" in changed and not s["history"]:
            self._record.clear()
        s["routines"] = [{"name": " ".join(str(r.get("name", "")).split())[:40],
                          "steps": [str(x).strip()[:300] for x in r.get("steps", []) if str(x).strip()][:10]}
                         for r in s["routines"] if isinstance(r, dict) and str(r.get("name", "")).strip()][:20]
        if changed & {"languages", "speak", "voice"}:
            threading.Thread(target=self._get_voices, daemon=True).start()
        self._hands.dry_run = s["practice"]
        s["name"] = " ".join(str(s["name"]).split())[:30]
        if not wake.usable(s["name"]):
            s["name"] = old["name"]
            self._page("badname", old["name"])
        self._write_settings()
        if self._claude and changed & {"practice", "model", "roman", "narrate", "voice"}:
            for k in ("practice", "model", "roman", "narrate", "voice"):
                setattr(self._claude, k, s[k])
            self._work.submit(self._fresh_start)


    def _shown(self) -> None:
        self._keys.start()
        self._hwnd = win.user32.FindWindowW(None, brand.NAME + " App") or 0
        if self._hwnd:
            hwnd = wintypes.HWND(self._hwnd)
            win.user32.SetWindowTextW(hwnd, brand.NAME)
            win.user32.SetWindowDisplayAffinity(hwnd, 0x11)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(ctypes.c_int(2)), 4)
            self.size(False)

    def _closed(self) -> None:
        self._window = None
        self._talking = False
        self._mic.stop(cancel=True)
        self._voice.stop()
        self._live.close()
        self._work.shutdown(wait=False, cancel_futures=True)
        if self._claude:
            self._claude.close()
            time.sleep(0.3)
            self._claude.forget()
        (DATA / "view.json").unlink(missing_ok=True)


def main() -> None:
    mutex = win.kernel32.CreateMutexW(None, False, f"{brand.NAME}App-{zlib.crc32(str(DATA).lower().encode())}")  # noqa: F841 keep it open
    if ctypes.get_last_error() == 183:
        for w in win.windows():
            if w.title == brand.NAME and w.process.lower() in (brand.EXE.lower(), "python.exe", "pythonw.exe"):
                win.activate(w.hwnd)
        return
    app = App()
    app._window = webview.create_window(brand.NAME + " App", str(engine.HERE / "ui.html"), js_api=app, width=WIDTH,
                                        height=BAR, min_size=(200, 40), frameless=True, easy_drag=False, on_top=True,
                                        text_select=True, background_color="#0c0e0d")
    app._window.events.shown += app._shown
    app._window.events.closed += app._closed
    webview.start(private_mode=True)


if __name__ == "__main__":
    main()
