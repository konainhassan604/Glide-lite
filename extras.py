"""Small things done on this PC without Claude: volume, screenshots, locking, reminders, the request history,
starting with Windows, problem reports and updates."""

from __future__ import annotations

import ctypes
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import winreg
from pathlib import Path

import brand
import win

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
FOLDERS = {"downloads": "{374DE290-123F-4565-9164-39C4925E467B}", "screenshots": "{b7bede81-df94-4682-a7d8-57a52620b86f}",
           "pictures": "{33E28130-4E1E-4676-835A-98395C3BC3BB}"}
GITHUB = "https://api.github.com/repos/{}/releases/latest"
TRUSTED = ("https://objects.githubusercontent.com/", "https://release-assets.githubusercontent.com/")


def write_json(path: Path, data) -> None:
    """Written beside the old file, then swapped in, so a crash or a full disk never leaves half a file."""
    new = path.with_suffix(path.suffix + ".new")
    new.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    for attempt in range(5):
        try:
            return os.replace(new, path)
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.1)


def known_folder(name: str) -> Path:
    """The real folder, also when OneDrive or the user has moved it."""
    import uuid

    class GUID(ctypes.Structure):
        _fields_ = [("data", ctypes.c_byte * 16)]

    g = GUID()
    ctypes.memmove(g.data, uuid.UUID(FOLDERS[name]).bytes_le, 16)
    out = ctypes.c_wchar_p()
    flags = 0x8000 if name == "screenshots" else 0
    if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), flags, None, ctypes.byref(out)) == 0:
        try:
            return Path(out.value)
        finally:
            ctypes.windll.ole32.CoTaskMemFree(out)
    return HOME / {"downloads": "Downloads", "screenshots": r"Pictures\Screenshots", "pictures": "Pictures"}[name]


def volume(how: str) -> None:
    """Mute and unmute set the state, so saying "unmute" twice never mutes. The key is only a fallback."""
    if how in ("mute", "unmute"):
        try:
            import comtypes
            from pycaw.pycaw import AudioUtilities

            try:
                comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
            except OSError:
                pass
            speakers = AudioUtilities.GetSpeakers()
            endpoint = getattr(speakers, "EndpointVolume", None)
            if endpoint is None:
                from ctypes import POINTER, cast
                from comtypes import CLSCTX_ALL
                from pycaw.pycaw import IAudioEndpointVolume
                endpoint = cast(speakers.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None), POINTER(IAudioEndpointVolume))
            endpoint.SetMute(1 if how == "mute" else 0, None)
            return
        except Exception:
            return win.press(["mute"])
    for _ in range(5):
        win.press(["volumeup" if how == "up" else "volumedown"])


HOME = Path(os.environ.get("USERPROFILE", Path.home()))


def save(name: str, write, folder: Path) -> Path:
    """Into `folder`, or into Downloads when Windows protects that folder (Controlled folder access) or it cannot be used."""
    for place in (folder, known_folder("downloads")):
        try:
            place.mkdir(parents=True, exist_ok=True)
            path = place / name
            write(path)
            return path
        except OSError:
            continue
    raise OSError(f"could not save {name}")


def screenshot(folder: Path | None = None) -> Path:
    """The whole display, saved as a picture in Pictures\\Screenshots. The Glide bar itself is never in it."""
    import mss
    import mss.tools

    with mss.mss() as m:
        shot = m.grab(m.monitors[0])
    return save(time.strftime(f"{brand.NAME} %Y-%m-%d %H-%M-%S.png"),
                lambda p: mss.tools.to_png(shot.rgb, shot.size, output=str(p)), folder or known_folder("screenshots"))


def lock() -> None:
    ctypes.windll.user32.LockWorkStation()


class Reminders:
    """Kept in a file, so they survive a restart. One that came due while the app was closed is told as missed."""

    def __init__(self, path: Path, fire) -> None:
        self.path, self.fire = path, fire
        self._lock = threading.Lock()
        self._items = self._read()

    def _read(self) -> list[dict]:
        try:
            return [x for x in json.loads(self.path.read_text("utf-8")) if isinstance(x.get("at"), (int, float))]
        except (OSError, ValueError, AttributeError):
            return []

    def _write(self) -> None:
        try:
            write_json(self.path, self._items)
        except OSError:
            pass

    def add(self, seconds: int, what: str, kind: str = "remind") -> float:
        at = time.time() + seconds
        with self._lock:
            self._items.append({"at": at, "what": what[:200], "kind": kind})
            self._write()
        return at

    def cancel(self, kind: str = "all") -> int:
        """kind: "timer", "remind" or "all"."""
        with self._lock:
            keep = [x for x in self._items if kind != "all" and x.get("kind", "remind") != kind]
            n = len(self._items) - len(keep)
            self._items = keep
            self._write()
        return n

    def pending(self) -> list[dict]:
        with self._lock:
            return sorted(self._items, key=lambda x: x["at"])

    def start(self) -> None:
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        first = True
        while True:
            try:
                now = time.time()
                with self._lock:
                    due = [x for x in self._items if x["at"] <= now]
                    if due:
                        self._items = [x for x in self._items if x["at"] > now]
                        self._write()
                for x in due:
                    self.fire(x, first and now - x["at"] > 60)
            except Exception:
                pass
            first = False
            time.sleep(1)


def when(at: float) -> str:
    hour = time.strftime("%I:%M %p", time.localtime(at)).lstrip("0")
    return hour if time.localtime(at).tm_yday == time.localtime().tm_yday else f"{hour} tomorrow"


class History:
    """What was asked and a short answer: words only, never pictures, kept on this PC for 30 days or until cleared."""

    LIMIT, DAYS, ANSWER = 300, 30, 400

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()

    def read(self) -> list[dict]:
        cutoff = time.strftime("%Y-%m-%d", time.localtime(time.time() - self.DAYS * 86400))
        try:
            return [x for x in json.loads(self.path.read_text("utf-8")) if isinstance(x, dict) and x.get("t", "") >= cutoff]
        except (OSError, ValueError, TypeError):
            return []

    def items(self) -> list[dict]:
        with self._lock:
            return self.read()

    def add(self, asked: str) -> int:
        """Its number, for `answer`. 0 when it could not be written."""
        cutoff = time.strftime("%Y-%m-%d", time.localtime(time.time() - self.DAYS * 86400))
        rid = time.time_ns()
        with self._lock:
            try:
                items = [x for x in self.read() if x.get("t", "") >= cutoff][-(self.LIMIT - 1):]
                write_json(self.path, items + [{"id": rid, "t": time.strftime("%Y-%m-%d %H:%M"), "asked": asked[:2000], "answer": ""}])
                return rid
            except OSError:
                return 0

    def answer(self, text: str, rid: int = 0) -> None:
        with self._lock:
            try:
                items = self.read()
                if not rid:
                    return
                item = next((x for x in reversed(items) if x.get("id") == rid), None)
                if item is not None and len(item["answer"]) < self.ANSWER:
                    item["answer"] = (item["answer"] + " " + text).strip()[:self.ANSWER]
                    write_json(self.path, items)
            except (OSError, KeyError, TypeError):
                pass

    def remove(self, rid) -> None:
        with self._lock:
            try:
                items = self.read()
                kept = [x for x in items if str(x.get("id")) != str(rid)]
                if len(kept) != len(items):
                    write_json(self.path, kept)
            except OSError:
                pass

    def clear(self) -> None:
        with self._lock:
            self.path.unlink(missing_ok=True)


def starts_with_windows() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, brand.NAME)
            return True
    except OSError:
        return False


def startup_command() -> str | None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            return str(winreg.QueryValueEx(k, brand.NAME)[0])
    except OSError:
        return None


def start_with_windows(on: bool) -> bool:
    """Only the installed program can be started by Windows; from source this does nothing."""
    if not getattr(sys, "frozen", False):
        return False
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
        if on:
            winreg.SetValueEx(k, brand.NAME, 0, winreg.REG_SZ, f'"{sys.executable}" --startup')
        else:
            try:
                winreg.DeleteValue(k, brand.NAME)
            except FileNotFoundError:
                pass
    return on


def report(settings: dict, errors: list[str], claude: str, chrome: str, folder: Path | None = None) -> Path:
    """A text file for the user to send when something goes wrong. No conversations, no sign-in, no screenshots."""
    version = ""
    if claude:
        try:
            version = subprocess.run([claude, "--version"], capture_output=True, text=True, timeout=20,
                                     creationflags=0x08000000).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            version = "did not answer"
    shown = {k: v for k, v in settings.items() if k not in ("x", "y", "routines")}
    lines = [f"{brand.NAME} {brand.VERSION}", f"Windows: {platform.platform()}", f"Claude Code: {version or 'not found'}",
             f"Chrome: {'found' if chrome else 'not found'}", f"Running from: {'installed program' if getattr(sys, 'frozen', False) else 'source'}",
             "", "Settings:", json.dumps(shown, indent=1, ensure_ascii=False), "", "Recent problems:", *(errors[-50:] or ["none"])]
    return save(time.strftime(f"{brand.NAME} report %Y-%m-%d %H-%M.txt"),
                lambda p: p.write_text("\n".join(lines), encoding="utf-8"), folder or known_folder("downloads"))


def newer(tag: str, than: str) -> bool:
    nums = lambda v: tuple(int(x) for x in re.findall(r"\d+", v)[:3])
    try:
        return nums(tag) > nums(than)
    except ValueError:
        return False


def check_update(asset: str) -> dict | None:
    """The newest release on GitHub, when it is newer than this program: {version, url, size, sha256}."""
    req = urllib.request.Request(GITHUB.format(brand.REPO), headers={"Accept": "application/vnd.github+json",
                                                                   "User-Agent": f"{brand.NAME}-updater"})
    with urllib.request.urlopen(req, timeout=15) as r:
        rel = json.load(r)
    tag = str(rel.get("tag_name", ""))
    if not newer(tag, brand.VERSION):
        return None
    for a in rel.get("assets", []):
        url, digest = str(a.get("browser_download_url", "")), str(a.get("digest") or "")
        if a.get("name") == asset and url.startswith(f"https://github.com/{brand.REPO}/releases/download/") \
                and digest.startswith("sha256:") and a.get("size"):
            return {"version": tag.lstrip("v"), "url": url, "size": int(a["size"]), "sha256": digest.split(":", 1)[1]}
    return None


def download_update(info: dict, progress=lambda done, total: None) -> Path:
    """Downloaded only from GitHub, and checked against the size and the SHA-256 GitHub gives for it."""
    req = urllib.request.Request(info["url"], headers={"User-Agent": f"{brand.NAME}-updater"})
    path = Path(tempfile.gettempdir()) / f"{brand.NAME.replace(' ', '')}Setup-{info['version']}.exe"
    h, done = hashlib.sha256(), 0
    with urllib.request.urlopen(req, timeout=30) as r, open(path, "wb") as f:
        if not r.geturl().startswith(TRUSTED + (f"https://github.com/{brand.REPO}/releases/download/",)):
            raise OSError("the update came from an unexpected address")
        while chunk := r.read(1 << 20):
            f.write(chunk)
            h.update(chunk)
            done += len(chunk)
            progress(done, info["size"])
    if done != info["size"] or not info["sha256"] or h.hexdigest() != info["sha256"]:
        path.unlink(missing_ok=True)
        raise OSError("the update download was damaged; try again later")
    return path


def run_setup(path: Path) -> None:
    """Started by Explorer, not by Glide: the setup closes Glide, and would otherwise close itself with it."""
    subprocess.Popen(["explorer.exe", str(path)])
