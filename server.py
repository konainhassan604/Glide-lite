# /// script
# requires-python = ">=3.11"
# dependencies = ["mcp>=1.10,<2", "mss>=9,<11", "pillow>=10", "comtypes>=1.4.8"]
# ///
"""Glide: lets Claude Code see and use this Windows PC.

A local MCP server that Claude Code starts. It never talks to the network and
never sees the Claude login: Claude Code does the sign-in and the thinking.
"""

from __future__ import annotations

import asyncio
import io
import os
import re
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Literal

from mcp.server.fastmcp import FastMCP, Image
from pydantic import BaseModel, Field

import permits
import safety
import win

MAX_TYPE = 2000


class Step(BaseModel):
    do: Literal["open", "focus", "click", "double_click", "right_click", "middle_click", "move", "drag", "type", "press", "scroll",
                "wait"]
    element: int | None = Field(None, description="Number from the last screenshot's control list. Best for clicks.")
    x: float | None = Field(None, description="Pixel in the last screenshot")
    y: float | None = None
    to_x: float | None = Field(None, description="drag only")
    to_y: float | None = None
    text: str = Field("", description="type: the text. open: app name, web address or folder. focus: window title.")
    keys: str = Field("", description="press: like enter, ctrl+l, alt+tab, win+up. Clicks: ctrl, shift or alt to hold.")
    direction: Literal["up", "down", "left", "right"] = "down"
    amount: int = Field(3, ge=1, le=30, description="scroll: wheel clicks")
    seconds: float = Field(0.5, ge=0, le=10, description="wait")
    risky: str = Field("", description="Fill in if this sends, deletes, pays, posts or cannot be undone: say what.")


class Agent:
    def __init__(self, dry_run: bool = False, confirm=win.choose, listener: win.Listener | None = None) -> None:
        self.dry_run = dry_run
        self.confirm = confirm
        self.listener = listener or win.Listener()
        self.view = win.View()
        self._seen = 0.0
        self._shared = os.environ.get("GLIDE_VIEW", "")
        self._expected: tuple[int, int] | None = None
        self._apps: dict[str, str] = {}
        self._apps_ready = threading.Event()
        self.permits = permits.Permits(os.environ.get("GLIDE_PERMITS", ""))
        self._approved: set[tuple[str, str]] = set()
        self._shown: bytes = b""
        self._typed: dict[tuple, str] = {}
        self._heard = os.environ.get("GLIDE_HEARD", "")

    def start(self) -> None:
        self.listener.start()
        self.listener.ready.wait(3)
        threading.Thread(target=self._load_apps, daemon=True).start()

    def _load_apps(self) -> None:
        try:
            self._apps = win.start_apps()
        except Exception as e:
            print(f"could not list Start menu apps: {e}", file=sys.stderr)
        self._apps_ready.set()


    def _uncover(self) -> None:
        """The user just used the Glide window: bring the app behind it forward."""
        if safety.check_process(win.foreground().process).kind != "ok":
            for w in win.windows():
                if safety.check_process(w.process).kind == "ok" and not win.user32.IsIconic(w.hwnd):
                    win.activate(w.hwnd)
                    return

    def look(self, window: str = "", fresh: bool = False) -> list:
        if window:
            self._focus(window)
        elif not self.dry_run:
            self._uncover()
        img, self.view = win.capture()
        self._seen = time.time()
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=82)
        v = self.view
        lines = [f'Front window: "{v.front.title}" ({v.front.process}). Screenshot {img.width}x{img.height}.']
        lines += [f'[{n}] {c.role} "{c.name[:48]}"' + (" (password, hidden)" if c.password else "")
                  + " at %d,%d" % v.to_image((c.rect[0] + c.rect[2]) / 2, (c.rect[1] + c.rect[3]) / 2)
                  for n, c in enumerate(v.controls)]
        if not v.controls:
            lines.append("No list of controls for this window (it answers too slowly). Use x and y from the screenshot.")
        others = [w.title for w in win.windows() if w.hwnd != v.front.hwnd][:12]
        lines.append("Other windows: " + "; ".join(others or ["none"]))
        tiny = img.convert("L").resize((64, 36)).tobytes()
        same = len(self._shown) == len(tiny) and max(abs(a - b) for a, b in zip(tiny, self._shown)) < 6
        self._shown = tiny
        if same and not fresh:
            return ["\n".join(lines) + "\nThe screen looks the same as in the last screenshot."]
        return ["\n".join(lines), Image(data=buf.getvalue(), format="jpeg")]


    def act(self, steps: list[Step], look_after: bool = True) -> list:
        log: list[str] = []
        self._expected = None
        self._approved: set[tuple[str, str]] = set()
        self._use_shared_view()
        if not self.listener.armed and not self.dry_run:
            return ["Refused: the Esc-Esc stop key could not be set up, so nothing was done."]
        if self.listener.stopped.is_set():
            if self.confirm("You stopped Glide with Esc Esc. Let it carry on?", "all apps") == "no":
                return ["The user stopped you. Do nothing more until they tell you to continue."]
            self.listener.stopped.clear()
        for n, step in enumerate(steps, 1):
            try:
                self._check()
                log.append(f"{n}. {self._do(step)}")
            except win.Stopped as e:
                log.append(f"{n}. STOPPED: {e}. The remaining steps were not done.")
                break
            except (ValueError, OSError) as e:
                log.append(f"{n}. FAILED {step.do}: {e}. The remaining steps were not done.")
                break
        if not look_after:
            return ["\n".join(log)]
        if not self.dry_run:
            time.sleep(0.35)
        return ["\n".join(log), *self.look_without_moving()]

    def _use_shared_view(self) -> None:
        """The window may have sent Claude a newer screenshot with the request."""
        try:
            if self._shared and os.path.getmtime(self._shared) > self._seen:
                self.view, self._seen = win.load_view(self._shared), time.time()
                self._shown = b""
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def look_without_moving(self) -> list:
        uncover, self._uncover = self._uncover, lambda: None
        try:
            return self.look()
        finally:
            self._uncover = uncover

    def _check(self) -> None:
        if self.listener.stopped.is_set():
            raise win.Stopped("the user pressed Esc twice")
        if self._expected:
            x, y = win.cursor()
            if abs(x - self._expected[0]) > win.TOOK_OVER_PX or abs(y - self._expected[1]) > win.TOOK_OVER_PX:
                raise win.Stopped("the user moved the mouse")

    def _gate(self, v: safety.Verdict, where: str, risky: str) -> None:
        """`risky` is Claude's own warning. The rules in safety.py count more than what Claude says."""
        if v.kind == "block":
            raise ValueError(f"blocked: {v.why}")
        why = v.why or risky
        if (v.kind == "confirm" or risky) and not self.dry_run:
            process = where.rpartition("(")[2].rstrip(")") if "(" in where else where
            kinds = [k for k in (v.kind_of, permits.kind_of(risky) if risky else "") if k]
            kind = next((k for k in kinds if k not in permits.REMEMBERABLE), kinds[0] if kinds else "other")
            if (self.permits.allowed(kind, process) and not self._sound_while_heard()) or (kind, process) in self._approved:
                return
            app = permits.app_name(process)
            always = f"Always allow {permits.REMEMBERABLE[kind]} in {app}" if kind in permits.REMEMBERABLE else ""
            answer = self.confirm(why[:1].upper() + why[1:300], where, always)
            if answer == "late":
                raise win.Stopped("the user did not answer the permission box within a minute; ask them in a few words")
            if answer == "no":
                raise win.Stopped("the user said no to this step")
            if answer == "always":
                self.permits.remember(kind, process)
            if kind in permits.REMEMBERABLE:
                self._approved.add((kind, process))
            self._expected = None

    def _sound_while_heard(self) -> bool:
        """The request was heard while another program was playing sound: it may have come from a video, not the
        user, so nothing goes ahead on a standing permission."""
        if not self._heard:
            return False
        try:
            return time.time() < float(open(self._heard, encoding="utf-8").read())
        except FileNotFoundError:
            return False
        except (OSError, ValueError):
            return True

    def _point(self, s: Step) -> tuple[int, int]:
        if s.element is not None:
            if not 0 <= s.element < len(self.view.controls):
                raise ValueError(f"no control [{s.element}] in the last screenshot")
            now = win.describe(self.view.front.hwnd)
            if now.rect != self.view.front.rect or win.foreground().hwnd != now.hwnd:
                raise ValueError("the window moved or changed since the last screenshot; look again")
            r = self.view.controls[s.element].rect
            return (r[0] + r[2]) // 2, (r[1] + r[3]) // 2
        if s.x is None or s.y is None:
            raise ValueError("give element, or x and y")
        return self.view.to_screen(s.x, s.y)

    def _focus(self, title: str) -> win.Win:
        """A part of the title. "=Name" is stricter: the title is Name, ends in " - Name", or (for a browser tab)
        the page title does, or the program is Name.exe."""
        want = title.lower().strip()
        page = lambda t: re.sub(r" (?:-|—) (?:google chrome|microsoft\u200b? ?edge|brave|mozilla firefox|opera|vivaldi)$", "", t)
        if want.startswith("=site:"):
            want = want[6:].strip()
            fits = lambda w: w.process.lower() in safety.BROWSERS and (
                page(w.title.lower()) == want or page(w.title.lower()).endswith((f" - {want}", f" | {want}")))
        elif want.startswith("=app:"):
            want = want[5:].strip()
            browser = any(b.startswith(want.replace(" ", "").replace("google", "")) for b in safety.BROWSERS)
            own = lambda w: w.process.lower() in (f"{want}.exe", f"{want.replace(' ', '')}.exe")
            fits = lambda w: own(w) or (w.process.lower() not in safety.BROWSERS or browser) and (
                w.process.lower() != "explorer.exe" or want in ("file explorer", "explorer")) and (
                w.title.lower() == want or w.title.lower().endswith(f" - {want}"))
        else:
            fits = lambda w: want in w.title.lower() or want == w.process.lower()
        matches = [w for w in win.windows() if want and fits(w)]
        if title.lower().strip().startswith("=app:"):
            matches.sort(key=lambda w: not own(w))
        matches = [w for w in matches if safety.check_process(w.process).kind == "ok"]
        if not matches:
            raise ValueError(f"no usable window matches {title!r}")
        if not self.dry_run and not win.activate(matches[0].hwnd):
            raise ValueError(f"Windows would not bring {matches[0].title!r} to the front; click it instead")
        return matches[0]

    def _open(self, target: str) -> str:
        target = target.strip()
        if target.lower().startswith(("http://", "https://")):
            launch, label = target, target
        elif os.path.isabs(target) and os.path.isdir(target):
            launch, label = target, f"folder {target}"
        else:
            self._apps_ready.wait(20)
            want = target.lower()
            ranked = sorted((a for a in self._apps if want in a.lower()),
                            key=lambda a: (a.lower() != want, not a.lower().startswith(want), len(a)))
            if not ranked:
                raise ValueError(f"no Start menu app matches {target!r}")
            label = ranked[0]
            self._gate(safety.check_open(label), "Start menu", "")
            launch = "shell:AppsFolder\\" + self._apps[label]
        if not self.dry_run:
            before = win.foreground().hwnd
            subprocess.Popen(["explorer.exe", launch], cwd=os.path.expanduser("~"))
            for _ in range(40):
                time.sleep(0.1)
                self._check()
                if win.foreground().hwnd not in (before, 0):
                    break
        return f"open {label}"

    def _do(self, s: Step) -> str:
        tag = "would " if self.dry_run else ""
        if s.do == "open":
            self._gate(safety.check_open(s.text), "Start menu", s.risky)
            return tag + self._open(s.text)
        if s.do == "focus":
            return f"{tag}focus {self._focus(s.text).title!r}"
        if s.do == "wait":
            end = time.monotonic() + s.seconds
            while not self.dry_run and time.monotonic() < end:
                self._check()
                time.sleep(0.05)
            return f"wait {s.seconds:g}s"

        if s.do in ("type", "press"):
            front, focus = win.foreground(), win.focused()
            where = f"{front.title} ({front.process})"
            if s.do == "type":
                if not s.text or len(s.text) > MAX_TYPE:
                    raise ValueError(f"type needs 1 to {MAX_TYPE} characters")
                before = self._before(front, focus)
                self._gate(safety.check_type(front.process, front.title, focus.role, focus.name, focus.password,
                                             s.text, before), where, s.risky)
                if s.text.endswith(("\n", "\r")):
                    self._gate(safety.check_value(front.process, front.title, focus.role, focus.name,
                                                  win.focused_value() + s.text.rstrip("\r\n")), where, s.risky)
                    self._check_fields(front, where, s.risky)
                self._refocus(front)
                self._remember_typed(front, focus, s.text)
                if not self.dry_run:
                    win.type_text(s.text, self._check)
                return f"{tag}type {len(s.text)} characters in {front.title!r}"
            keys = win.parse_keys(s.keys)
            self._gate(safety.check_keys(keys, front.process, front.title, focus.role, focus.name, focus.password,
                                         self._before(front, focus)), where, s.risky)
            combo = safety.combo_name(keys)
            if combo in safety.PASTE:
                self._check_paste(front, focus, where, s.risky)
            if {"enter", "space", "tab", "alt"} & set(keys):
                self._check_fields(front, where, s.risky)
            self._refocus(front)
            self._remember_typed(front, focus, safety.typed_by(keys), ended=safety.combo_name(keys) in ("enter", "tab"))
            if not self.dry_run:
                win.press(keys)
            return f"{tag}press {safety.combo_name(keys)} in {front.title!r}"

        if s.do == "scroll" and s.element is None and s.x is None:
            r = self.view.front.rect
            x, y = (r[0] + r[2]) // 2, (r[1] + r[3]) // 2
        else:
            x, y = self._point(s)
        at = win.window_at(x, y)
        if at.process == win.APP_PROCESS:
            win.move_aside(at.hwnd, x, y)
            at = win.window_at(x, y)
        where = f"{at.title} ({at.process})"
        if s.do in ("scroll", "move"):
            self._gate(safety.check_process(at.process), where, "")
            if not self.dry_run:
                self._expected = None
                win.glide(x, y, self._check)
                self._expected = (x, y)
                if s.do == "scroll":
                    win.scroll(s.direction, s.amount)
            return f"{tag}{s.do}" + (f" {s.direction} {s.amount}" if s.do == "scroll" else "")
        if s.do == "drag":
            if s.to_x is None or s.to_y is None:
                raise ValueError("drag needs to_x and to_y")
            tx, ty = self.view.to_screen(s.to_x, s.to_y)
            self._gate(safety.check_process(at.process), where, s.risky)
            target, source = win.control_at(tx, ty), win.control_at(x, y)
            if (safety.OWN_FOLDER_NAME.match(target.name) or safety.OWN_FILES.search(source.name)
                    or safety.OWN_FILES.search(target.name)):
                self._gate(safety.Verdict("block", "that is Glide's own folder or the Windows start-up list"), where, s.risky)
            self._check_fields(at, where, s.risky)
            self._check_fields(win.window_at(tx, ty), where, s.risky)
            if source.role in ("listitem", "treeitem", "dataitem"):
                self._gate(safety.Verdict("confirm", f'moves "{source.name[:60]}", which can put a program where it runs',
                                          "install"), where, s.risky)
            if target.password:
                self._gate(safety.Verdict("block", "dragging into a password field; ask the user"), where, s.risky)
            if target.role in ("edit", "document", "combobox"):
                self._gate(safety.Verdict("confirm", "drags something into a text field", "account"), where, s.risky)
            self._gate(safety.check_process(win.window_at(tx, ty).process), where, "")
            if not self.dry_run:
                self._expected = None
                win.drag(x, y, tx, ty, self._check)
                self._expected = (tx, ty)
            return f"{tag}drag"
        c = win.control_at(x, y)
        double = s.do == "double_click"
        self._gate(safety.check_click(at.process, c.role, c.name, double), where, s.risky)
        if c.role in ("button", "menuitem", "splitbutton", "link") or win.focused().role in ("edit", "combobox"):
            self._check_fields(at, where, s.risky)
        if c.role == "menuitem" and re.match(r"\s*paste\b", c.name, re.I):
            self._check_paste(at, win.focused(), where, s.risky)
        hold = win.parse_keys(s.keys) if s.keys else []
        if any(k not in ("ctrl", "shift", "alt") for k in hold):
            raise ValueError("only ctrl, shift and alt can be held during a click")
        if not self.dry_run:
            if win.window_at(x, y).hwnd != at.hwnd:
                raise ValueError("another window is now in the way; look again")
            button = {"right_click": "right", "middle_click": "middle"}.get(s.do, "left")
            self._expected = None
            win.click(x, y, button, 2 if double else 1, hold, self._check)
            self._expected = (x, y)
            time.sleep(0.08)
        return f'{tag}{s.do} {c.role} "{c.name[:60]}" in {at.title!r}'

    def _check_fields(self, window: win.Win, where: str, risky: str) -> None:
        """Every field of the window as it is now, and a file dialog's folder, before something is saved or sent."""
        for role, name, value in win.field_values(window.hwnd):
            self._gate(safety.check_value(window.process, window.title, role, name, value), where, risky)

    def _check_paste(self, window: win.Win, focus: win.Control, where: str, risky: str) -> None:
        if win.clipboard_has_files():
            self._gate(safety.Verdict("confirm", "pastes files, which can put a program somewhere it runs", "install"), where, risky)
        self._gate(safety.check_type(window.process, window.title, focus.role, focus.name, focus.password,
                                     win.clipboard_text()[:2000] or " ", self._before(window, focus)), where, risky)

    def _before(self, front: win.Win, focus: win.Control) -> str:
        """What was typed into this same field so far, across steps and requests, so a split card number,
        code, script address or file name is still seen whole."""
        return self._typed.get((front.hwnd, focus.name, focus.role), "")

    def _remember_typed(self, front: win.Win, focus: win.Control, text: str, ended: bool = False) -> None:
        field = (front.hwnd, focus.name, focus.role)
        if ended and field in self._typed:
            self._typed[field] += " "
        elif text:
            self._typed[field] = (self._before(front, focus) + text)[-120:]
            if len(self._typed) > 30:
                self._typed.pop(next(iter(self._typed)))

    def _refocus(self, front: win.Win) -> None:
        """A confirm box takes the focus; give it back, or type nothing."""
        if not self.dry_run and win.foreground().hwnd != front.hwnd and not win.activate(front.hwnd):
            raise ValueError("the window lost focus before typing; look again")


def build(agent: Agent) -> FastMCP:
    server = FastMCP("glide")
    worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="glide")

    async def run(fn, *args):
        return await asyncio.get_running_loop().run_in_executor(worker, fn, *args)

    @server.tool(name="look")
    async def look(window: str = "") -> list:
        """See the screen: a screenshot plus the numbered controls of the front window.

        window: optional part of a window title to bring forward first.
        """
        return await run(agent.look, window)

    @server.tool(name="act")
    async def act(steps: list[Step]) -> list:
        """Do one or more steps in order, then return a new screenshot.

        Send every step you are sure about in one call; it is much faster. Stops at the first
        step that fails. Steps that send, delete or pay ask the user by themselves.
        """
        return await run(agent.act, steps)

    return server


if __name__ == "__main__":
    agent = Agent(dry_run="--practice" in sys.argv)
    agent.start()
    build(agent).run()
