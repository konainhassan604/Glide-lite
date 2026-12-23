"""What the user has said may go ahead without asking again.

Only harmless kinds can be remembered. Sending, deleting, paying, installing, running programs and account changes
ask every single time, whatever is stored here: a web page or message that misleads Claude must not find them open.
"""

from __future__ import annotations

import json
import ctypes
import hashlib
import hmac
import os
import re
import secrets
import time
from ctypes import wintypes
from pathlib import Path

REMEMBERABLE = {"call": "calls", "close": "closing windows and tabs", "web": "unusual web addresses", "other": "other steps"}
MONEY = ("pay", "delete")
NEVER_ALL = MONEY + ("install",)
KINDS = [
    ("pay", r"pay|payment|buy|purchase|order|check ?out|book|subscribe|transfer|withdraw|donate|money|"
            r"خریدیں|ادائیگی|ادا کریں|खरीदें|ख़रीदें|भुगतान|شراء|ادفع|دفع"),
    ("delete", r"delete|deletes|deleting|remove|removes|erase|discard|don.?t save|empty|clear all|reset|format|"
               r"حذف|ڈیلیٹ|हटाएं|हटाएँ|मिटाएं|मिटाएँ|डिलीट"),
    ("send", r"send|sends|sending|submit|submits|post|posts|publish|share|shares|tweet|reply|replies|message|email|"
             r"upload|uploads|بھیجیں|بھیج دیں|ارسال|پوسٹ کریں|भेजें|पोस्ट करें|إرسال|نشر"),
    ("install", r"install|installs|uninstall|run|runs|run anyway|keep|keep anyway|open file|download|downloads"),
    ("account", r"accept|agree|allow|grant|authori[sz]e|sign|log ?in|log ?out|account|password|permission|settings?|"
                r"deactivate|confirm|shut ?down|restart|unsubscribe"),
    ("call", r"call|calls|calling|dial|dials|ring|rings"),
    ("close", r"close|closes|closing|quit|quits|exit|exits"),
]


def kind_of(text: str) -> str:
    """Works on a button name or on Claude's own description of the step."""
    return next((k for k, words in KINDS if re.search(rf"\b(?:{words})\b", text, re.I)), "other")


def app_name(process: str) -> str:
    return re.sub(r"(\.root)?\.exe$", "", process, flags=re.I) or "this app"


class _Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]


def _dpapi(data: bytes, protect: bool) -> bytes:
    """Windows' own per-user encryption: only this Windows user can read the key back."""
    crypt = ctypes.windll.crypt32
    src = _Blob(len(data), ctypes.cast(ctypes.create_string_buffer(data, len(data)), ctypes.POINTER(ctypes.c_char)))
    out = _Blob()
    fn = crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    if not fn(ctypes.byref(src), None, None, None, None, 0, ctypes.byref(out)):
        raise OSError("Windows could not protect the permissions key")
    try:
        return ctypes.string_at(out.data, out.size)
    finally:
        ctypes.windll.kernel32.LocalFree(out.data)


class Permits:
    """Kept in a file signed with a key that only this Windows user's account can unlock. Text typed into the
    file from Notepad (as a misleading page might ask Claude to do) has no valid signature and is ignored."""

    def __init__(self, path: str = "") -> None:
        self.path = Path(path) if path else None
        try:
            self._key = self._load_key() if self.path else b""
        except OSError:
            self._key = b""

    def _load_key(self) -> bytes:
        """The first time (no key yet) an older, unsigned file keeps only its remembered "always allow" rules:
        never the switches that let everything through. A key that exists but cannot be read means starting empty."""
        file = self.path.with_name(self.path.stem + ".key")
        for _ in range(3):
            try:
                return _dpapi(file.read_bytes(), False)
            except FileNotFoundError:
                pass
            except OSError:
                return self._new_key(file, keep={})
            try:
                old = json.loads(self.path.read_text("utf-8")) if self.path.exists() else {}
            except (OSError, ValueError):
                old = {}
            keep = {k: old[k] for k in ("less", "rules") if isinstance(old, dict) and k in old and "sig" not in old}
            try:
                return self._new_key(file, keep, exclusive=True)
            except FileExistsError:
                time.sleep(0.1)
        return b""

    def _new_key(self, file: Path, keep: dict, exclusive: bool = False) -> bytes:
        key = secrets.token_bytes(32)
        locked = _dpapi(key, True)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(file, "xb" if exclusive else "wb") as f:
            f.write(locked)
        self._key = key
        self.write(keep)
        return key

    def _reload_key(self) -> None:
        try:
            self._key = _dpapi(self.path.with_name(self.path.stem + ".key").read_bytes(), False)
        except OSError:
            pass

    def _sign(self, d: dict) -> str:
        body = json.dumps({k: v for k, v in d.items() if k != "sig"}, sort_keys=True, ensure_ascii=False)
        return hmac.new(self._key, body.encode("utf-8"), hashlib.sha256).hexdigest()

    def read(self) -> dict:
        try:
            d = json.loads(self.path.read_text("utf-8")) if self.path else {}
            if self.path and (not self._key or not hmac.compare_digest(str(d.get("sig", "")), self._sign(d))):
                self._reload_key()
                if not self._key or not hmac.compare_digest(str(d.get("sig", "")), self._sign(d)):
                    d = {}
            rules = [[str(k), str(a)] for k, a in d.get("rules", []) if k in REMEMBERABLE]
            return {"less": d.get("less") is True, "rules": rules, "all": d.get("all") is True,
                    "money": d.get("all") is True and d.get("money") is True}
        except (OSError, ValueError, TypeError, AttributeError):
            return {"less": False, "rules": [], "all": False, "money": False}

    def write(self, d: dict) -> None:
        if self.path:
            d = {k: v for k, v in d.items() if k != "sig"}
            d["sig"] = self._sign(d)
            new = self.path.with_suffix(".new")
            new.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
            for attempt in range(5):
                try:
                    return os.replace(new, self.path)
                except PermissionError:
                    if attempt == 4:
                        raise
                    time.sleep(0.1)

    def allowed(self, kind: str, process: str) -> bool:
        d = self.read()
        if d["all"] and kind != "install" and (d["money"] or kind not in MONEY):
            return True
        if kind not in REMEMBERABLE:
            return False
        return d["less"] or [kind, app_name(process).lower()] in d["rules"]

    def remember(self, kind: str, process: str) -> None:
        d, rule = self.read(), [kind, app_name(process).lower()]
        if kind in REMEMBERABLE and rule not in d["rules"]:
            d["rules"].append(rule)
            self.write(d)

    def forget(self, kind: str, app: str) -> None:
        d = self.read()
        d["rules"] = [r for r in d["rules"] if r != [kind, app]]
        self.write(d)

    def set_all(self, on: bool, money: bool) -> None:
        self.write(self.read() | {"all": bool(on), "money": bool(on and money)})

    def set_less(self, on: bool) -> None:
        self.write(self.read() | {"less": bool(on)})
