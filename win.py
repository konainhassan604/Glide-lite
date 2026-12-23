"""Windows calls: mouse and keyboard, windows, screenshots, on-screen controls.

The SendInput structures, key codes and one-character-at-a-time typing are
adapted from Freefall (https://github.com/walidboulanouar/freefall, MIT).
See LICENSE.
"""

from __future__ import annotations

import ctypes
import struct
import json
import math
import os
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from dataclasses import asdict, dataclass, field
from pathlib import Path

sys.coinit_flags = 0
import comtypes
import comtypes.client
import mss
from PIL import Image, ImageDraw

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

LRESULT = ctypes.c_ssize_t
ULONG_PTR = ctypes.c_size_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
ENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def _sig(fn, res, *args):
    fn.restype, fn.argtypes = res, list(args)


_sig(user32.SetProcessDpiAwarenessContext, wintypes.BOOL, ctypes.c_void_p)
_sig(user32.GetForegroundWindow, wintypes.HWND)
_sig(user32.SetForegroundWindow, wintypes.BOOL, wintypes.HWND)
_sig(user32.IsWindowVisible, wintypes.BOOL, wintypes.HWND)
_sig(user32.IsIconic, wintypes.BOOL, wintypes.HWND)
_sig(user32.ShowWindow, wintypes.BOOL, wintypes.HWND, ctypes.c_int)
_sig(user32.GetWindowRect, wintypes.BOOL, wintypes.HWND, ctypes.POINTER(wintypes.RECT))
_sig(user32.GetWindowTextW, ctypes.c_int, wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
_sig(user32.GetWindowThreadProcessId, wintypes.DWORD, wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
_sig(user32.EnumWindows, wintypes.BOOL, ENUMPROC, wintypes.LPARAM)
_sig(user32.WindowFromPoint, wintypes.HWND, wintypes.POINT)
_sig(user32.GetAncestor, wintypes.HWND, wintypes.HWND, wintypes.UINT)
_sig(user32.GetCursorPos, wintypes.BOOL, ctypes.POINTER(wintypes.POINT))
_sig(user32.SetWindowsHookExW, wintypes.HHOOK, ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD)
_sig(user32.CallNextHookEx, LRESULT, wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
_sig(user32.GetMessageW, ctypes.c_int, ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT)
_sig(user32.RegisterHotKey, wintypes.BOOL, wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT)
_sig(user32.MessageBoxW, ctypes.c_int, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT)
_sig(user32.GetWindowLongW, wintypes.LONG, wintypes.HWND, ctypes.c_int)
_sig(user32.OpenInputDesktop, wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
_sig(user32.CloseDesktop, wintypes.BOOL, wintypes.HANDLE)
_sig(kernel32.OpenProcess, wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
_sig(kernel32.CloseHandle, wintypes.BOOL, wintypes.HANDLE)
_sig(kernel32.QueryFullProcessImageNameW, wintypes.BOOL, wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
     ctypes.POINTER(wintypes.DWORD))

user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))


APP_PID = int(os.environ.get("GLIDE_APP_PID") or 0)
APP_PROCESS = (os.environ.get("GLIDE_APP_EXE") or "glide.exe").lower()
CONSOLE_CLASSES = {"ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS", "mintty", "VirtualConsoleClass",
                   "PseudoConsoleWindow"}
ASIDE = "GlideAside"



class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class _U(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


_sig(user32.SendInput, wintypes.UINT, wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)

MOVE_ABS = 0x0001 | 0x8000 | 0x4000
DOWN = {"left": 0x0002, "right": 0x0008, "middle": 0x0020}
UP = {"left": 0x0004, "right": 0x0010, "middle": 0x0040}
TYPE_GAP_S = 0.015

VK = {c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"}
VK.update({f"f{n}": 0x6F + n for n in range(1, 13)})
VK.update({
    "=": 0xBB, "-": 0xBD, "[": 0xDB, "]": 0xDD, "'": 0xDE, ";": 0xBA, "\\": 0xDC, ",": 0xBC, "/": 0xBF,
    ".": 0xBE, "`": 0xC0, "enter": 0x0D, "tab": 0x09, "space": 0x20, "backspace": 0x08, "escape": 0x1B,
    "delete": 0x2E, "insert": 0x2D, "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22,
    "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "volumeup": 0xAF, "volumedown": 0xAE,
    "mute": 0xAD, "playpause": 0xB3, "win": 0x5B, "shift": 0xA0, "alt": 0xA4, "ctrl": 0xA2,
})
ALIASES = {"return": "enter", "esc": "escape", "control": "ctrl", "windows": "win", "cmd": "win", "del": "delete",
           "pgup": "pageup", "pgdn": "pagedown", "option": "alt", "plus": "=", "arrowup": "up",
           "arrowdown": "down", "arrowleft": "left", "arrowright": "right"}
EXTENDED = {0x2D, 0x2E, 0x24, 0x23, 0x21, 0x22, 0x25, 0x26, 0x27, 0x28, 0x5B}


TOOK_OVER_PX = 40


class Stopped(Exception):
    """The user pressed Esc twice, or took the mouse."""


def parse_keys(combo: str) -> list[str]:
    keys = [ALIASES.get(k.strip().lower(), k.strip().lower()) for k in combo.split("+") if k.strip()]
    bad = [k for k in keys if k not in VK]
    if bad or not keys:
        raise ValueError(f"unknown key {bad or combo!r}; write combos like ctrl+shift+t")
    return keys


def _send(*inputs: INPUT) -> None:
    arr = (INPUT * len(inputs))(*inputs)
    if user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT)) != len(inputs):
        raise OSError("Windows refused the input. The target window may be running as administrator.")


def _mouse(flags: int, dx: int = 0, dy: int = 0, data: int = 0) -> INPUT:
    i = INPUT(type=0)
    i.mi = MOUSEINPUT(dx, dy, data & 0xFFFFFFFF, flags, 0, 0)
    return i


def _key(vk: int = 0, scan: int = 0, flags: int = 0) -> INPUT:
    i = INPUT(type=1)
    i.ki = KEYBDINPUT(vk, scan, flags, 0, 0)
    return i


def _vk(vk: int, up: bool) -> INPUT:
    return _key(vk, user32.MapVirtualKeyW(vk, 0) & 0xFF, (2 if up else 0) | (1 if vk in EXTENDED else 0))


def cursor() -> tuple[int, int]:
    p = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def move(x: int, y: int) -> None:
    left, top, w, h = (user32.GetSystemMetrics(n) for n in (76, 77, 78, 79))
    nx = round((x - left) * 65535 / max(1, w - 1))
    ny = round((y - top) * 65535 / max(1, h - 1))
    _send(_mouse(MOVE_ABS, nx, ny))


def glide(x: int, y: int, check=lambda: None) -> None:
    """Moves the pointer the way a hand does, so the user sees where it is going. At most a quarter of a second.

    Gives way at once when the user takes the mouse.
    """
    sx, sy = cursor()
    far = math.hypot(x - sx, y - sy)
    steps = max(1, min(24, round(far / 30)))
    pause = min(0.24, 0.05 + far / 7000) / steps
    last = (sx, sy)
    for n in range(1, steps + 1):
        check()
        cx, cy = cursor()
        if math.hypot(cx - last[0], cy - last[1]) > TOOK_OVER_PX:
            raise Stopped("the user moved the mouse")
        t = n / steps
        t = t * t * (3 - 2 * t)
        last = (round(sx + (x - sx) * t), round(sy + (y - sy) * t))
        move(*last)
        time.sleep(pause)


def click(x: int, y: int, button: str = "left", count: int = 1, hold: list[str] | None = None,
          check=lambda: None) -> None:
    """`hold`: ctrl, shift or alt kept down meanwhile, as for picking several files."""
    glide(x, y, check)
    time.sleep(0.02)
    held = [VK[k] for k in hold or []]
    try:
        for c in held:
            _send(_vk(c, False))
        for _ in range(count):
            _send(_mouse(DOWN[button]))
            time.sleep(0.02)
            _send(_mouse(UP[button]))
            time.sleep(0.04)
    finally:
        for c in reversed(held):
            _send(_vk(c, True))


def drag(x: int, y: int, tx: int, ty: int, check) -> None:
    glide(x, y, check)
    time.sleep(0.05)
    _send(_mouse(DOWN["left"]))
    try:
        for n in range(1, 21):
            check()
            move(round(x + (tx - x) * n / 20), round(y + (ty - y) * n / 20))
            time.sleep(0.012)
    finally:
        _send(_mouse(UP["left"]))


def scroll(direction: str, amount: int) -> None:
    flag, sign = {"up": (0x0800, 1), "down": (0x0800, -1), "left": (0x1000, -1), "right": (0x1000, 1)}[direction]
    for _ in range(amount):
        _send(_mouse(flag, data=sign * 120))
        time.sleep(0.015)


def press(keys: list[str]) -> None:
    codes = [VK[k] for k in keys]
    held: list[int] = []
    try:
        for c in codes:
            _send(_vk(c, False))
            held.append(c)
            time.sleep(0.01)
    finally:
        for c in reversed(held):
            _send(_vk(c, True))


def type_text(text: str, check) -> None:
    for ch in text.replace("\r\n", "\n"):
        check()
        if ch in "\n\t":
            press(["enter" if ch == "\n" else "tab"])
        else:
            raw = ch.encode("utf-16-le")
            units = [raw[i] | raw[i + 1] << 8 for i in range(0, len(raw), 2)]
            _send(*[_key(scan=u, flags=f) for u in units for f in (4, 6)])
        time.sleep(TYPE_GAP_S)



@dataclass(frozen=True)
class Win:
    hwnd: int
    title: str
    process: str
    rect: tuple[int, int, int, int]


def describe(hwnd: int | None) -> Win:
    if not hwnd:
        return Win(0, "", "", (0, 0, 0, 0))
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buf, 512)
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    name = ""
    handle = kernel32.OpenProcess(0x1000, False, pid.value)
    if handle:
        path, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size)):
            name = os.path.basename(path.value)
        kernel32.CloseHandle(handle)
    if APP_PID and pid.value == APP_PID:
        name = APP_PROCESS
    kind = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, kind, 256)
    if kind.value in CONSOLE_CLASSES:
        name = "conhost.exe"
    return Win(int(hwnd), buf.value, name, (r.left, r.top, r.right, r.bottom))


def locked() -> bool:
    """The PC is locked. Windows says so per session (WTSSessionInfoEx); the input desktop check is the fallback."""
    try:
        wts = ctypes.WinDLL("wtsapi32")
        buf, size = ctypes.c_void_p(), wintypes.DWORD()
        if wts.WTSQuerySessionInformationW(None, wintypes.DWORD(0xFFFFFFFF), 25, ctypes.byref(buf), ctypes.byref(size)):
            try:
                level, _, _, flags = struct.unpack_from("<I4xIii", ctypes.string_at(buf, 20))  # the union starts at 8
                if level == 1 and flags in (0, 1):
                    return flags == 0  # WTS_SESSIONSTATE_LOCK
            finally:
                wts.WTSFreeMemory(buf)
    except OSError:
        pass
    desk = user32.OpenInputDesktop(0, False, 0x0001)
    if not desk:
        return True
    user32.CloseDesktop(desk)
    return False


def foreground() -> Win:
    return describe(user32.GetForegroundWindow())


def window_at(x: int, y: int) -> Win:
    h = user32.WindowFromPoint(wintypes.POINT(x, y))
    return describe(user32.GetAncestor(h, 2) if h else None)


def windows() -> list[Win]:
    """Visible app windows, front to back."""
    found: list[int] = []

    def each(hwnd, _):
        if user32.IsWindowVisible(hwnd) and user32.GetWindowTextLengthW(hwnd):
            cloaked = wintypes.DWORD()
            ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 14, ctypes.byref(cloaked), 4)
            if not cloaked.value and not user32.GetWindowLongW(hwnd, -20) & 0x80:
                found.append(hwnd)
        return True

    user32.EnumWindows(ENUMPROC(each), 0)
    return [w for w in map(describe, found) if w.title != "Program Manager"]


def move_aside(hwnd: int, x: int, y: int) -> None:
    """Slide a window to the other side of its display, away from (x, y)."""
    info = wintypes.RECT()
    user32.SystemParametersInfoW(0x30, 0, ctypes.byref(info), 0)
    r = describe(hwnd).rect
    w, h = r[2] - r[0], r[3] - r[1]
    left = info.left + 16 if x > (info.left + info.right) // 2 else info.right - w - 16
    top = info.top + 16 if y > (info.top + info.bottom) // 2 else info.bottom - h - 16
    user32.SetPropW(wintypes.HWND(hwnd), ASIDE, wintypes.HANDLE(1))
    user32.SetWindowPos(wintypes.HWND(hwnd), None, left, top, 0, 0, 0x0001 | 0x0004 | 0x0010)
    time.sleep(0.12)


def activate(hwnd: int) -> bool:
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)
    for attempt in range(3):
        if attempt < 2:
            _send(_mouse(0x0001))
        else:
            press(["alt"])
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.08)
        if user32.GetForegroundWindow() == hwnd:
            return True
    return False



ROLES = {50000: "button", 50002: "checkbox", 50003: "combobox", 50004: "edit", 50005: "link", 50007: "listitem",
         50011: "menuitem", 50013: "radio", 50015: "slider", 50019: "tab", 50020: "text", 50024: "treeitem",
         50029: "dataitem", 50030: "document", 50031: "splitbutton", 50032: "window", 50033: "pane"}
LISTED = [k for k in ROLES if k not in (50020, 50032, 50033)]
P_RECT, P_TYPE, P_NAME, P_PASSWORD = 30001, 30003, 30005, 30019
_uia = threading.local()


@dataclass(frozen=True)
class Control:
    role: str = "unknown"
    name: str = ""
    rect: tuple[int, int, int, int] = (0, 0, 0, 0)
    password: bool = False


def _client():
    """Raises if Windows cannot give us UI Automation: without it the safety checks are blind."""
    if not hasattr(_uia, "client"):
        try:
            comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
            mod = comtypes.client.GetModule("UIAutomationCore.dll")
            c = comtypes.client.CreateObject(mod.CUIAutomation8, interface=mod.IUIAutomation2)
            c.ConnectionTimeout = c.TransactionTimeout = 2500
        except (comtypes.COMError, OSError) as e:
            raise OSError(f"cannot read on-screen controls, so Glide will not act: {e}") from e
        _uia.mod, _uia.client = mod, c
    return _uia.client, _uia.mod


def _control(e) -> Control:
    r = e.CurrentBoundingRectangle
    return Control(ROLES.get(e.CurrentControlType, "unknown"), e.CurrentName or "",
                   (r.left, r.top, r.right, r.bottom), bool(e.CurrentIsPassword))


CLICKABLE = ("button", "link", "menuitem", "splitbutton", "listitem", "checkbox", "radio", "tab")


def control_at(x: int, y: int) -> Control:
    """What a click there presses: the button an icon or label sits in, up to four levels up."""
    client, mod = _client()
    try:
        element = client.ElementFromPoint(mod.tagPOINT(x, y))
        c = _control(element)
        if c.role in CLICKABLE and c.name:
            return c
        walker = client.ControlViewWalker
        for _ in range(4):
            element = walker.GetParentElement(element)
            if not element:
                break
            p = _control(element)
            if p.role in CLICKABLE:
                return p if p.name else Control(p.role, c.name, p.rect, p.password)
            if p.role in ("window", "document", "pane"):
                break
        return c
    except (comtypes.COMError, OSError, ValueError, AttributeError):
        return Control()


def focused() -> Control:
    client, _ = _client()
    try:
        return _control(client.GetFocusedElement())
    except (comtypes.COMError, OSError, ValueError, AttributeError):
        return Control(role="unreadable")


def focused_value() -> str:
    """The text the focused field holds now, or "" when it does not say."""
    client, mod = _client()
    try:
        pattern = client.GetFocusedElement().GetCurrentPattern(10002)
        return str(pattern.QueryInterface(mod.IUIAutomationValuePattern).CurrentValue or "") if pattern else ""
    except (comtypes.COMError, OSError, ValueError, AttributeError):
        return ""


def field_values(hwnd: int, limit: int = 40) -> list[tuple[str, str, str]]:
    """(role, name, value) of the text fields in a window, and of a file dialog's folder bar ("Address: C:\\..."),
    read just before something is saved or sent, so text that got there by any route is checked."""
    client, mod = _client()
    found: list[tuple[str, str, str]] = []
    try:
        root = client.ElementFromHandle(hwnd)
        kinds = [client.CreatePropertyCondition(P_TYPE, t) for t in (50003, 50004, 50021)]
        cond = client.CreateOrCondition(client.CreateOrCondition(kinds[0], kinds[1]), kinds[2])
        items = root.FindAll(mod.TreeScope_Descendants, cond)
        for i in range(min(items.Length, limit)):
            e = items.GetElement(i)
            name, kind = e.CurrentName or "", e.CurrentControlType
            if kind == 50021:
                if name.lower().startswith("address:"):
                    found.append(("edit", "Folder address", name.split(":", 1)[1].strip()))
                continue
            pattern = e.GetCurrentPattern(10002)
            value = str(pattern.QueryInterface(mod.IUIAutomationValuePattern).CurrentValue or "") if pattern else ""
            if value:
                found.append(("edit" if kind == 50004 else "combobox", name, value))
    except (comtypes.COMError, OSError, ValueError, AttributeError):
        pass
    return found


def clipboard_has_files() -> bool:
    return bool(user32.IsClipboardFormatAvailable(15))


def clipboard_text() -> str:
    """What ctrl+v would paste, as text."""
    kernel32.GlobalLock.restype = ctypes.c_void_p
    for _ in range(5):
        if user32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        return ""
    try:
        handle = user32.GetClipboardData(13)
        if not handle:
            return ""
        ptr = kernel32.GlobalLock(ctypes.c_void_p(handle))
        try:
            return ctypes.wstring_at(ptr) if ptr else ""
        finally:
            kernel32.GlobalUnlock(ctypes.c_void_p(handle))
    finally:
        user32.CloseClipboard()


SLOW_S, LIST_WAIT_S = 60, 1.0
_slow: dict[int, float] = {}


def controls(hwnd: int, limit: int = 80) -> list[Control]:
    """Every visible control of a window. Apps with huge pages (WhatsApp, some web pages) can take seconds to
    answer: those get a screenshot without the list, rather than keeping the user waiting."""
    if time.monotonic() < _slow.get(hwnd, 0):
        return []
    _client()
    found: list[list[Control]] = []
    worker = threading.Thread(target=lambda: found.append(_controls(hwnd, limit)), daemon=True)
    worker.start()
    worker.join(LIST_WAIT_S)
    if not found:
        _slow[hwnd] = time.monotonic() + SLOW_S
        return []
    return found[0]


def _controls(hwnd: int, limit: int) -> list[Control]:
    client, mod = _client()
    try:
        cache = client.CreateCacheRequest()
        for p in (P_RECT, P_TYPE, P_NAME, P_PASSWORD):
            cache.AddProperty(p)
        cond = client.CreatePropertyCondition(30022, False)
        found = client.ElementFromHandle(hwnd).FindAllBuildCache(mod.TreeScope_Descendants, cond, cache)
        out: list[Control] = []
        for i in range(found.Length):
            e = found.GetElement(i)
            kind, name = e.CachedControlType, (e.CachedName or "").strip()
            r = e.CachedBoundingRectangle
            if kind in LISTED and r.right > r.left and r.bottom > r.top and (name or kind == 50004):
                out.append(Control(ROLES[kind], name, (r.left, r.top, r.right, r.bottom), bool(e.CachedIsPassword)))
        return sorted(out, key=lambda c: not c.password)[:limit]
    except (comtypes.COMError, OSError, ValueError, AttributeError):
        return []



@dataclass
class View:
    """The last picture Claude saw, and how to turn its pixels into screen pixels."""

    left: int = 0
    top: int = 0
    width: int = 0
    height: int = 0
    scale: float = 1.0
    front: Win = field(default_factory=lambda: Win(0, "", "", (0, 0, 0, 0)))
    controls: list[Control] = field(default_factory=list)

    def to_screen(self, x: float, y: float) -> tuple[int, int]:
        if not self.width:
            raise ValueError("look at the screen first")
        sx, sy = round(x / self.scale), round(y / self.scale)
        if not (0 <= sx < self.width and 0 <= sy < self.height):
            raise ValueError(f"({x:g}, {y:g}) is outside the last screenshot")
        return self.left + sx, self.top + sy

    def to_image(self, x: float, y: float) -> tuple[int, int]:
        return round((x - self.left) * self.scale), round((y - self.top) * self.scale)


def save_view(view: View, path: str) -> None:
    """Hands a screenshot's numbering to the process that will act on it."""
    Path(path).write_text(json.dumps(asdict(view)), encoding="utf-8")


def load_view(path: str) -> View:
    d = json.loads(Path(path).read_text("utf-8"))
    d["front"] = Win(**{**d["front"], "rect": tuple(d["front"]["rect"])})
    d["controls"] = [Control(**{**c, "rect": tuple(c["rect"])}) for c in d["controls"]]
    return View(**d)


def capture(max_edge: int = 1280) -> tuple[Image.Image, View]:
    """The display the front window is on, with password fields blacked out."""
    front = foreground()
    cx, cy = (front.rect[0] + front.rect[2]) // 2, (front.rect[1] + front.rect[3]) // 2
    listed = controls(front.hwnd) if front.hwnd else []
    focus = focused()
    with mss.mss() as grab:
        mons = grab.monitors[1:]
        mon = next((m for m in mons if m["left"] <= cx < m["left"] + m["width"]
                    and m["top"] <= cy < m["top"] + m["height"]), mons[0])
        shot = grab.grab(mon)
    img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    draw = ImageDraw.Draw(img)
    for c in [*listed, focus]:
        if c.password:
            x0, y0, x1, y1 = c.rect
            draw.rectangle((x0 - mon["left"], y0 - mon["top"], x1 - mon["left"], y1 - mon["top"]), fill="black")
    scale = min(1.0, max_edge / max(img.size))
    view = View(mon["left"], mon["top"], img.width, img.height, scale, front, listed)
    if scale < 1:
        img = img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)
    return img, view



def start_apps() -> dict[str, str]:
    """Start menu name -> app id."""
    cmd = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"
    out = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", cmd], capture_output=True,
                         encoding="utf-8", timeout=30, creationflags=0x08000000, stdin=subprocess.DEVNULL).stdout
    data = json.loads(out or "[]")
    return {a["Name"]: a["AppID"] for a in (data if isinstance(data, list) else [data])}



class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class Listener(threading.Thread):
    """Esc twice within a second sets `stopped`. Ctrl+Alt+Space calls on_hotkey."""

    def __init__(self, on_hotkey=None, on_stop=None) -> None:
        super().__init__(daemon=True)
        self.on_hotkey = on_hotkey
        self.on_stop = on_stop
        self.stopped = threading.Event()
        self.ready = threading.Event()
        self.armed = False
        self._last = float("-inf")

    def escape(self, now: float, injected: bool) -> None:
        if injected:
            return
        if now - self._last <= 1.0:
            self.stopped.set()
            if self.on_stop:
                threading.Thread(target=self.on_stop, daemon=True).start()
            self._last = float("-inf")
        else:
            self._last = now

    def run(self) -> None:
        def hook(code, wparam, lparam):
            if code == 0 and wparam in (0x0100, 0x0104):
                k = ctypes.cast(lparam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                if k.vkCode == 0x1B:
                    self.escape(time.monotonic(), bool(k.flags & 0x10))
            return user32.CallNextHookEx(None, code, wparam, lparam)

        self._proc = HOOKPROC(hook)
        self.armed = bool(user32.SetWindowsHookExW(13, self._proc, None, 0))
        if self.on_hotkey:
            user32.RegisterHotKey(None, 1, 0x0001 | 0x0002 | 0x4000, 0x20)
        self.ready.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == 0x0312:
                self.on_hotkey()


class TASKDIALOG_BUTTON(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("nButtonID", ctypes.c_int), ("pszButtonText", wintypes.LPCWSTR)]


class TASKDIALOGCONFIG(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("cbSize", wintypes.UINT), ("hwndParent", wintypes.HWND), ("hInstance", wintypes.HINSTANCE),
                ("dwFlags", ctypes.c_int), ("dwCommonButtons", ctypes.c_int), ("pszWindowTitle", wintypes.LPCWSTR),
                ("hMainIcon", ctypes.c_void_p), ("pszMainInstruction", wintypes.LPCWSTR),
                ("pszContent", wintypes.LPCWSTR), ("cButtons", wintypes.UINT),
                ("pButtons", ctypes.POINTER(TASKDIALOG_BUTTON)), ("nDefaultButton", ctypes.c_int),
                ("cRadioButtons", wintypes.UINT), ("pRadioButtons", ctypes.c_void_p),
                ("nDefaultRadioButton", ctypes.c_int), ("pszVerificationText", wintypes.LPCWSTR),
                ("pszExpandedInformation", wintypes.LPCWSTR), ("pszExpandedControlText", wintypes.LPCWSTR),
                ("pszCollapsedControlText", wintypes.LPCWSTR), ("hFooterIcon", ctypes.c_void_p),
                ("pszFooter", wintypes.LPCWSTR), ("pfCallback", ctypes.c_void_p), ("lpCallbackData", ULONG_PTR),
                ("cxWidth", wintypes.UINT)]


CALLBACK = ctypes.WINFUNCTYPE(ctypes.c_long, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM, ULONG_PTR)


ANSWER_S = 60


def choose(what: str, where: str, always: str = "") -> str:
    """'once', 'always', 'no' or 'late'. `always` is the text of the button that remembers; empty leaves it out."""
    names = [(100, "Allow once")] + ([(101, always)] if always else []) + [(102, "No")]
    buttons = (TASKDIALOG_BUTTON * len(names))(*names)

    shown = time.monotonic()
    late = []

    def front(hwnd, message, *_):
        if message in (0, 7) or (message == 4 and not user32.IsWindowVisible(hwnd)):
            user32.ShowWindow(wintypes.HWND(hwnd), 5)
            user32.SetWindowPos(wintypes.HWND(hwnd), wintypes.HWND(-1), 0, 0, 0, 0, 0x0003 | 0x0040)
            activate(hwnd)
        if message == 4 and time.monotonic() - shown > ANSWER_S and not late:
            late.append(1)
            user32.SendMessageW(wintypes.HWND(hwnd), 0x0400 + 102, 102, 0)
        return 0

    callback = CALLBACK(front)
    c = TASKDIALOGCONFIG(cbSize=ctypes.sizeof(TASKDIALOGCONFIG), dwFlags=0x0008 | 0x0800 | 0x01000000, hMainIcon=0xFFFF,
                         pszWindowTitle="Glide needs your OK", pszMainInstruction=what, pszContent=f"In {where}\n\nNo answer within a minute counts as No.",
                         cButtons=len(names), pButtons=buttons, nDefaultButton=102,
                         pfCallback=ctypes.cast(callback, ctypes.c_void_p).value)
    pressed = ctypes.c_int()
    try:
        failed = ctypes.WinDLL("comctl32").TaskDialogIndirect(ctypes.byref(c), ctypes.byref(pressed), None, None)
    except (AttributeError, OSError):
        failed = True
    if failed:
        return "once" if ask(f"{what}\n\nIn: {where}\n\nAllow it?") else "no"
    return "late" if late else {100: "once", 101: "always"}.get(pressed.value, "no")


def ask(text: str) -> bool:
    """A Yes/No box on top of everything. No is the default button."""
    flags = 0x4 | 0x30 | 0x100 | 0x10000 | 0x40000
    return user32.MessageBoxW(None, text, "Glide needs your OK", flags) == 6
