"""Safety rules. Pure functions: no Windows calls, so every rule is unit tested.

Each check returns a Verdict:
  ok      - do it
  confirm - show the user a Yes/No box first
  block   - never do it
The rules run in the server, not in the model, so a misled model cannot skip them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from permits import REMEMBERABLE, kind_of


@dataclass(frozen=True)
class Verdict:
    kind: str
    why: str = ""
    kind_of: str = ""


OK = Verdict("ok")

BLOCKED_PROCESSES = frozenset(
    {
        "windowsterminal.exe", "openconsole.exe", "conhost.exe", "cmd.exe", "powershell.exe",
        "pwsh.exe", "powershell_ise.exe", "wsl.exe", "bash.exe", "mintty.exe", "alacritty.exe",
        "wezterm-gui.exe", "claude.exe", "regedit.exe", "credentialuibroker.exe", "consent.exe", "glide.exe", "glide lite.exe",
        "taskmgr.exe", "smartscreen.exe", "mmc.exe", "control.exe",
    }
)
BLOCKED_APP_NAMES = re.compile(
    r"\b(terminal|powershell|command prompt|cmd|wsl|ubuntu|git bash|registry editor|regedit)\b", re.I
)
CHAT_PROCESSES = frozenset(
    {
        "whatsapp.exe", "whatsapp.root.exe", "slack.exe", "discord.exe", "telegram.exe", "teams.exe",
        "ms-teams.exe", "signal.exe", "messenger.exe", "skype.exe",
    }
)
CHAT_TITLES = re.compile(r"\b(whatsapp|messenger|telegram|slack|discord|teams|instagram|linkedin)\b", re.I)
MESSAGE_BOX = re.compile(r"\b(message|reply|comment|compose|chat)\b", re.I)

RISKY_NAME = re.compile(
    r"\b(send|submit|post|publish|share|tweet|delete|remove|erase|discard|don.?t save|empty|clear all|"
    r"pay|buy|purchase|place order|order now|check ?out|book now|subscribe|unsubscribe|transfer|withdraw|"
    r"donate|confirm|accept|agree|allow|grant|authori[sz]e|install|uninstall|reset|format|"
    r"sign out|log ?out|shut ?down|restart|deactivate|close account|run|run anyway|keep|keep anyway|open file|"
    r"continue|verify|sign ?in|log ?in|call|"
    r"بھیجیں|بھیج دیں|ارسال|حذف|ڈیلیٹ|خریدیں|ادائیگی|ادا کریں|پوسٹ کریں|"
    r"भेजें|हटाएं|हटाएँ|मिटाएं|मिटाएँ|डिलीट|खरीदें|ख़रीदें|भुगतान|पोस्ट करें|"
    r"إرسال|شراء|ادفع|دفع|نشر)(?!\w)",
    re.I,
)
MAX_QUERY = 200
TYPED_PROGRAM = re.compile(r"\.(exe|bat|cmd|ps1|psm1|msi|vbs|vbe|jse|wsf|wsh|scr|reg|hta|lnk|cpl|pif|msc|py|pyw|jar)\b(?![/\w]|\.\w)", re.I)
TYPED_FILE_PROGRAM = re.compile(r"\.(js|com|url)\b(?![/\w]|\.\w)", re.I)
PASTE = frozenset({"ctrl+v", "shift+insert", "ctrl+shift+v"})
NON_TEXT = frozenset({"button", "menuitem", "listitem", "treeitem", "checkbox", "radio", "tab", "splitbutton", "link", "dataitem"})
RUNNABLE = re.compile(r"\.(exe|bat|cmd|ps1|msi|vbs|js|jse|wsf|scr|reg|com|hta|lnk)\b", re.I)

LABEL_MAX = 60
BUTTONS = frozenset({"button", "menuitem", "splitbutton", "link"})
OWN_FILES = re.compile(r"(?:^|[\\/])\.claude(?=[\\/\"]|\s*$)|claude(\.local)?\.md|allowed\.(json|key)|heard\.txt|"
                       r"[\\/]glide( lite)?(?=[\\/\"]|[.\s]*$)|shell:\s*(common )?startup|shell:::|[\\/]startup(?=[\\/\"]|[.\s]*$)|"
                       r"start menu[\\/]programs[\\/]startup|currentversion[\\/]run|(?:^|[\\/])\w{1,6}~\d(?=[\\/]|$)", re.I)
OWN_FOLDER_NAME = re.compile(r"^\s*\"?\s*(startup|glide( lite)?|\.claude)[\s.\"\\/]*$", re.I)
WEB = re.compile(r"://|^\s*www\.|^\s*[\w-]+(\.[\w-]+)+/", re.I)
ONE_TIME = re.compile(r"\botp\b|one.?time|verification|verify|security code|passcode|\bpin\b|cvv|cvc|2fa|two.?factor|"
                      r"auth(entication)? code|(enter|confirmation|sign.?in|log.?in|access|sms|text|email|\d.?digit) (the )?code|"
                      r"^\s*code\s*$|recovery|backup code|authenticator|security key", re.I)
OTP = re.compile(r"\botp\b", re.I)
NOT_A_SECRET = re.compile(r"zip|postal|post ?code|promo|coupon|discount|country|area|gift|referral|voucher|source|bar ?code|"
                          r"color|colour|pin ?code|discount|class|course|product|sku|tracking|employee|ifsc|swift|sort|"
                          r"invite|search", re.I)
BROWSERS = frozenset({"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe"})
MODIFIERS = frozenset({"ctrl", "alt", "shift", "win"})
DEV_MENU = re.compile(r"^(inspect|inspect element|developer tools|view (page )?source|web developer tools)\b", re.I)
OPENS_PROGRAM = re.compile(r"^(open|open with.*|run|run as administrator|install|run anyway|keep)$", re.I)
SYMBOL_KEYS = frozenset("=-[]';\\,./`") | {str(n) for n in range(10)}
FILE_FIELD = re.compile(r"file ?name|save as|^name$|path|address|location", re.I)
FILE_NAME = re.compile(r"file ?name|save as|^name$|path|folder address", re.I)
SCRIPT_URL = re.compile(r"^\s*(javascript|vbscript|data|view-source)\s*:", re.I)
DEV_FIELD = re.compile(r"developer tools|debugger|watch expression|devtools", re.I)
TERMINAL = re.compile(r"\bterminal\b|\bconsole\b", re.I)
PRINTABLE = re.compile(r"^[a-z0-9=\-\[\]';\\,./`]$|^space$")
CONTENT_ROLES = frozenset({"document", "edit", "text", "pane", "window"})

CONFIRM_KEYS = {
    "alt+f4": "closes the window",
    "ctrl+w": "closes the tab or window",
    "ctrl+shift+w": "closes the window",
    "ctrl+enter": "often sends a message or form",
    "shift+delete": "deletes permanently",
    "win+l": "locks the PC",
    "alt+s": "often sends an email",
}
KEY_KINDS = {"alt+f4": "close", "ctrl+w": "close", "ctrl+shift+w": "close", "ctrl+enter": "send",
             "shift+delete": "delete", "win+l": "close", "alt+s": "send"}
BLOCKED_KEYS = {"win+v": "opens clipboard history, which pastes without checks", "win+x": "opens the admin menu", "ctrl+shift+escape": "opens Task Manager", "win+r": "opens the Run box",
                "ctrl+shift+k": "opens the browser's developer console", "ctrl+shift+e": "opens the browser's developer tools",
                "f12": "opens the browser's developer tools", "ctrl+shift+i": "opens the browser's developer tools",
                "ctrl+shift+j": "opens the browser's developer console", "ctrl+shift+c": "opens the browser's developer tools"}
BROWSER_KEYS = {"ctrl+shift+z": "opens the browser's debugger", "ctrl+shift+m": "opens the browser's developer tools",
                "shift+f5": "opens the browser's developer tools", "shift+f7": "opens the browser's developer tools",
                "shift+f9": "opens the browser's developer tools", "ctrl+u": "shows the page source"}
MODIFIER_ORDER = ("ctrl", "alt", "shift", "win")


def combo_name(keys: list[str]) -> str:
    """Canonical spelling, whatever order the keys came in."""
    mods = [m for m in MODIFIER_ORDER if m in keys]
    return "+".join(mods + [k for k in keys if k not in MODIFIER_ORDER])


def check_process(process: str) -> Verdict:
    if process.lower() in BLOCKED_PROCESSES:
        return Verdict("block", f"{process} is off limits (terminals, the Claude window and system prompts)")
    return OK


def check_click(process: str, role: str, name: str, double: bool = False) -> Verdict:
    blocked = check_process(process)
    if blocked.kind != "ok":
        return blocked
    if double and (RUNNABLE.search(name) or process.lower() == "explorer.exe"):
        return Verdict("confirm", f'opens "{name[:80]}", which can run a program', "install")
    if role == "menuitem" and DEV_MENU.search(name):
        return Verdict("block", "developer tools are off limits")
    if role in ("button", "link", "listitem", "menuitem", "splitbutton") and RUNNABLE.search(name[:200]):
        return Verdict("confirm", f'opens "{name[:80]}", which can run a program', "install")
    if role == "menuitem" and OPENS_PROGRAM.match(name.strip()):
        return Verdict("confirm", f'clicks "{name}", which can run a program', "install")
    if double and OWN_FOLDER_NAME.match(name):
        return Verdict("block", "that is Glide's own folder or the Windows start-up list")
    if role in BUTTONS and len(name) > LABEL_MAX:
        name = name[:LABEL_MAX]
    if role not in CONTENT_ROLES and len(name) <= LABEL_MAX and RISKY_NAME.search(name):
        kind = kind_of(name)
        return Verdict("confirm", f'clicks "{name}"', kind if kind not in REMEMBERABLE else "account")
    return OK


def check_enter(process: str, title: str, role: str, name: str) -> Verdict:
    """Enter can send a message, run a command or press the focused button."""
    blocked = check_process(process)
    if blocked.kind != "ok":
        return blocked
    proc = process.lower()
    if role in ("listitem", "treeitem") and OWN_FOLDER_NAME.match(name):
        return Verdict("block", "that is Glide's own folder or the Windows start-up list")
    if proc in {"explorer.exe", "searchhost.exe", "startmenuexperiencehost.exe", "searchapp.exe"}:
        return Verdict("confirm", "presses Enter in Windows Search, Run or File Explorer, which can run a program", "install")
    if role in ("edit", "combobox") and name.lower().startswith("address") and proc not in BROWSERS:
        return Verdict("confirm", "presses Enter in a folder address box, which can run a program", "install")
    if proc in CHAT_PROCESSES or CHAT_TITLES.search(title) or MESSAGE_BOX.search(name[:LABEL_MAX]):
        return Verdict("confirm", "presses Enter, which may send your message", "send")
    return check_click(process, role, name)


def off_limits(process: str, title: str, name: str) -> Verdict:
    """Programs Glide never touches, and the places inside other programs that can run code."""
    blocked = check_process(process)
    if blocked.kind != "ok":
        return blocked
    if title.lower().startswith("devtools") or TERMINAL.search(name[:LABEL_MAX]) or DEV_FIELD.search(name[:LABEL_MAX]):
        return Verdict("block", "developer tools and terminals are off limits")
    return OK


def typed_by(keys: list[str]) -> str:
    """The character a key press types, or "" when it is a shortcut. Shift alone still types."""
    main = [k for k in keys if k not in MODIFIERS]
    if len(main) != 1 or set(keys) - {"shift", main[0]} or not PRINTABLE.match(main[0]):
        return ""
    return " " if main[0] == "space" else main[0]


def check_keys(keys: list[str], process: str, title: str, role: str, name: str, password: bool = False,
               before: str = "") -> Verdict:
    blocked = off_limits(process, title, name)
    if blocked.kind != "ok":
        return blocked
    main = [k for k in keys if k not in MODIFIERS]
    if len(main) > 1:
        return Verdict("block", "press one key at a time, with ctrl, alt, shift or win if needed")
    combo = combo_name(keys)
    mods = set(keys) & MODIFIERS
    printable = bool(main) and bool(PRINTABLE.match(main[0]))
    if password and ((printable and "win" not in mods and ("ctrl" not in mods or "alt" in mods)) or combo in PASTE):
        return Verdict("block", "this is a password field; ask the user to type it")
    if printable and ({"ctrl", "alt"} <= mods or (mods == {"shift"} and main[0] in SYMBOL_KEYS)):
        return Verdict("block", "type symbols with a type step, not with key presses")
    if printable and mods == {"alt"}:
        return Verdict("confirm", f"presses {combo}, which can pick a menu item or dialog button",
                       "install" if process.lower() == "explorer.exe" else "account")
    if main == ["enter"]:
        v = check_enter(process, title, role, name)
        if v.kind != "ok" or not mods:
            return v
    if "f12" in keys:
        return Verdict("block", f"{combo} opens the browser's developer tools")
    if combo in BLOCKED_KEYS:
        return Verdict("block", f"{combo} {BLOCKED_KEYS[combo]}")
    if combo in BROWSER_KEYS and process.lower() in BROWSERS:
        return Verdict("block", f"{combo} {BROWSER_KEYS[combo]}")
    if main in (["space"], ["enter"]) and role in ("listitem", "treeitem") and OWN_FOLDER_NAME.match(name):
        return Verdict("block", "that is Glide's own folder or the Windows start-up list")
    if main == ["space"] and role not in CONTENT_ROLES:
        return check_click(process, role, name)
    if typed_by(keys):
        return check_type(process, title, role, name, password, typed_by(keys), before)
    if combo in CONFIRM_KEYS:
        return Verdict("confirm", f"presses {combo}, which {CONFIRM_KEYS[combo]}", KEY_KINDS[combo])
    if combo == "delete" and process.lower() == "explorer.exe":
        return Verdict("confirm", "deletes the selected files", "delete")
    if combo == "delete" and role not in ("edit", "document", "combobox"):
        return Verdict("confirm", "presses Delete, which may delete the selected item", "delete")
    return OK


def check_type(process: str, title: str, role: str, name: str, is_password: bool, text: str, before: str = "") -> Verdict:
    """`before`: what was already typed into this same field, so text split over steps or key presses is still seen."""
    blocked = off_limits(process, title, name)
    if blocked.kind != "ok":
        return blocked
    if is_password:
        return Verdict("block", "this is a password field; ask the user to type it")
    if "\t" in text:
        return Verdict("block", "press tab as its own step, so the next field is checked")
    if re.search(r"[\r\n]", text.rstrip("\r\n")):
        return Verdict("block", "type one line at a time, with Enter only at the end")
    if re.search(r"[\x00-\x1f\x7f]", text.rstrip("\r\n")):
        return Verdict("block", "control characters cannot be typed")
    if role in NON_TEXT:
        return Verdict("confirm", f'types into a {role} named "{name[:40]}", which can pick a menu item or dialog button',
                       "install" if process.lower() == "explorer.exe" else "account")
    whole = before + text
    if has_card_number(text) or has_card_number(re.sub(r"\s", "", whole)):
        return Verdict("block", "this looks like a card number; ask the user to type it")
    code = re.sub(r"[\s-]", "", whole)
    if ONE_TIME.search(name[:LABEL_MAX]) and not NOT_A_SECRET.search(name[:LABEL_MAX]) and re.fullmatch(r"[\dA-Za-z]{1,12}", code) \
            and re.search(r"\d", code):
        return Verdict("block", "this looks like a one-time code; ask the user to type it")
    if SCRIPT_URL.match(whole.lstrip()) or SCRIPT_URL.match(text):
        return Verdict("block", "typing a script address can run code on the page")
    if (OWN_FILES.search(whole) and not WEB.search(whole)) or (FILE_NAME.search(name[:LABEL_MAX]) and OWN_FOLDER_NAME.match(whole)):
        return Verdict("block", "that is Glide's own folder or the Windows start-up list")
    if TYPED_PROGRAM.search(whole) or (FILE_NAME.search(name[:LABEL_MAX]) and not re.search(r"@|://", whole)
                                       and TYPED_FILE_PROGRAM.search(whole)):
        return Verdict("confirm", f'types a program file name ("{whole[-60:]}"), which can run it', "install")
    if role == "unreadable":
        return Verdict("confirm", "types text, but Glide cannot tell if this is a password field", "account")
    if "\n" in text or "\r" in text:
        return check_enter(process, title, role, name)
    return OK


def check_value(process: str, title: str, role: str, name: str, value: str) -> Verdict:
    """What a field really holds, read from Windows just before Enter or a click sends it: text that was typed in
    pieces, pasted or edited in place is checked whole."""
    if not value or role not in ("edit", "combobox", "document"):
        return OK
    if SCRIPT_URL.match(value.lstrip()):
        return Verdict("block", "this field holds a script address, which can run code on the page")
    v = value.strip()[:400] + " " + value.strip()[-400:]
    if SCRIPT_URL.match(v):
        return Verdict("block", "this field holds a script address, which can run code on the page")
    if has_card_number(v) or has_card_number(re.sub(r"\s", "", v)):
        return Verdict("block", "this field holds what looks like a card number; ask the user to enter it")
    if (OWN_FILES.search(v) and not WEB.search(v)) or (FILE_NAME.search(name[:LABEL_MAX]) and OWN_FOLDER_NAME.match(value.strip())):
        return Verdict("block", "this field holds Glide's own folder or the Windows start-up list")
    if TYPED_PROGRAM.search(v) or (FILE_NAME.search(name[:LABEL_MAX]) and not re.search(r"@|://", v) and TYPED_FILE_PROGRAM.search(v)):
        return Verdict("confirm", f'the field holds a program file name ("{v[-60:]}"), which can run it', "install")
    return OK


def has_card_number(text: str) -> bool:
    for found in re.findall(r"(?<!\d)(?:\d[ \t-]?){12,18}\d(?!\d)", text):
        digits = [int(c) for c in found if c.isdigit()][::-1]
        total = sum(digits[0::2]) + sum(sum(divmod(2 * d, 10)) for d in digits[1::2])
        if total and total % 10 == 0:
            return True
    return False


def check_open(target: str) -> Verdict:
    target = target.strip()
    if OWN_FILES.search(target) and not WEB.search(target):
        return Verdict("block", "that is Glide's own folder or the Windows start-up list")
    if target.startswith(("\\\\", "//")):
        return Verdict("block", "network folders are off limits: opening one can reveal the Windows sign-in")
    if target.lower().startswith(("http://", "https://")):
        address, _, query = target.partition("?")
        if "@" in address.split("/")[2] or len(query) > MAX_QUERY:
            return Verdict("confirm", f"opens an unusual web address: {target[:200]}", "web")
    if BLOCKED_APP_NAMES.search(target) and not target.lower().startswith(("http://", "https://")):
        return Verdict("block", "terminals and the registry editor are off limits")
    return OK
