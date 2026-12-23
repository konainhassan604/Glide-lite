"""Safety rules. Run: uv run --with pytest pytest tests"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import safety as s


@pytest.mark.parametrize("name", ["Send", "Send now", "Delete", "Pay $20", "Place order", "Don't save", "Don’t save",
                                  "Log out", "Uninstall", "Post", "Checkout", "Check out", "Accept all"])
def test_risky_buttons_ask(name):
    assert s.check_click("chrome.exe", "button", name).kind == "confirm"


@pytest.mark.parametrize("name", ["Search", "Sender", "Posts", "Next", "Open", "Settings", "Border", "Payments history"])
def test_ordinary_buttons_do_not_ask(name):
    assert s.check_click("chrome.exe", "button", name).kind == "ok"


def test_long_list_items_are_content_not_buttons():
    assert s.check_click("outlook.exe", "listitem", "Amazon: your order shipped, please confirm the delivery time today").kind == "ok"


@pytest.mark.parametrize("proc", ["WindowsTerminal.exe", "cmd.exe", "claude.exe", "CredentialUIBroker.exe"])
def test_protected_windows_are_blocked_for_everything(proc):
    assert s.check_click(proc, "button", "OK").kind == "block"
    assert s.check_type(proc, "", "edit", "", False, "hi").kind == "block"
    assert s.check_keys(["y"], proc, "", "edit", "").kind == "block"


def test_password_fields_are_never_typed_into():
    assert s.check_type("chrome.exe", "Bank", "edit", "Password", True, "x").kind == "block"


@pytest.mark.parametrize("proc,title,name", [
    ("WhatsApp.exe", "WhatsApp", "Type a message"), ("chrome.exe", "Slack | general", ""),
    ("chrome.exe", "Site", "Write a reply"), ("explorer.exe", "Run", "Open:"), ("SearchHost.exe", "Search", "")])
def test_enter_asks_where_it_can_send_or_run(proc, title, name):
    assert s.check_keys(["enter"], proc, title, "edit", name).kind == "confirm"
    assert s.check_type(proc, title, "edit", name, False, "hello\n").kind == "confirm"


def test_enter_is_fine_in_a_browser_address_bar():
    assert s.check_keys(["enter"], "chrome.exe", "New Tab", "edit", "Address and search bar").kind == "ok"


def test_enter_on_a_risky_focused_button_asks():
    assert s.check_keys(["enter"], "app.exe", "App", "button", "Delete").kind == "confirm"
    assert s.check_keys(["space"], "app.exe", "App", "button", "Delete").kind == "confirm"


def test_key_order_does_not_dodge_a_rule():
    assert s.check_keys(["f4", "alt"], "app.exe", "", "", "").kind == "confirm"
    assert s.check_keys(["x", "win"], "app.exe", "", "", "").kind == "block"


def test_running_files_asks_and_terminals_cannot_be_opened():
    assert s.check_click("explorer.exe", "listitem", "setup.exe", double=True).kind == "confirm"
    for app in ("Windows PowerShell", "Terminal", "Command Prompt", "cmd"):
        assert s.check_open(app).kind == "block"
    assert s.check_open("Notepad").kind == "ok"
    assert s.check_open("https://example.com/terminal").kind == "ok"


def test_typing_asks_when_the_field_cannot_be_read():
    assert s.check_type("app.exe", "App", "unreadable", "", False, "hi").kind == "confirm"


def test_network_folders_are_blocked():
    for path in ("\\\\evil\\share", "//evil/share", "  \\\\evil\\share"):
        assert s.check_open(path).kind == "block"


def test_odd_web_addresses_ask():
    assert s.check_open("https://www.youtube.com/results?search_query=cricket").kind == "ok"
    assert s.check_open("https://evil.example/?d=" + "x" * 300).kind == "confirm"
    assert s.check_open("https://google.com@evil.example/").kind == "confirm"


def test_card_numbers_are_never_typed():
    for text in ("4111 1111 1111 1111", "card 5555-5555-5555-4444 ok"):
        assert s.check_type("chrome.exe", "Shop", "edit", "", False, text).kind == "block"
    for text in ("0300 1234567", "Order 1234567890123", "2026-12-21"):
        assert s.check_type("chrome.exe", "Shop", "edit", "", False, text).kind == "ok"


@pytest.mark.parametrize("name", ["بھیجیں", "حذف کریں", "भेजें", "डिलीट करें", "إرسال"])
def test_risky_buttons_ask_in_other_languages(name):
    assert s.check_click("chrome.exe", "button", name).kind == "confirm"


def test_only_harmless_kinds_can_be_always_allowed(tmp_path):
    import permits
    p = permits.Permits(str(tmp_path / "a.json"))
    assert permits.kind_of("Starts a WhatsApp voice call to Ali") == "call"
    for text, kind in {"Sends the message to Ali": "send", "Calls Ali and sends money": "pay", "Deletes the file": "delete",
                       "بھیجیں": "send", "Confirm": "account"}.items():
        assert permits.kind_of(text) == kind, text
    for kind in ("call", "send", "delete", "pay", "install", "account"):
        p.remember(kind, "WhatsApp.Root.exe")
    assert p.read()["rules"] == [["call", "whatsapp"]]
    assert p.allowed("call", "WhatsApp.exe") and not p.allowed("call", "Teams.exe") and not p.allowed("send", "WhatsApp.exe")
    p.set_less(True)
    assert p.allowed("close", "chrome.exe") and not p.allowed("pay", "chrome.exe") and not p.allowed("send", "chrome.exe")
    (tmp_path / "a.json").write_text('{"less": true, "rules": [["send", "whatsapp"]]}')
    assert not p.allowed("send", "WhatsApp.exe")
    (tmp_path / "a.json").write_text("broken")
    assert not p.allowed("call", "WhatsApp.exe")


def test_every_risky_button_keeps_asking():
    import permits
    for name in ("Send", "Delete", "Pay now", "Share", "Allow", "Restart", "Format", "Confirm", "Subscribe"):
        assert s.check_click("chrome.exe", "button", name).kind_of not in permits.REMEMBERABLE, name


def test_ways_to_run_code_are_closed():
    assert s.check_process("taskmgr.exe").kind == "block" and s.check_process("smartscreen.exe").kind == "block"
    assert s.check_keys(["win", "r"], "explorer.exe", "", "pane", "").kind == "block"
    for combo in (["f12"], ["ctrl", "shift", "j"], ["ctrl", "shift", "i"]):
        assert s.check_keys(combo, "chrome.exe", "Bank", "document", "").kind == "block"
    assert s.check_type("chrome.exe", "Bank", "edit", "Address and search bar", False, "javascript:fetch('/pay')").kind == "block"
    assert s.check_type("chrome.exe", "DevTools - bank.com", "edit", "Console", False, "1+1").kind == "block"
    assert s.check_type("code.exe", "app.py - Code", "edit", "Terminal 1", False, "dir").kind == "block"
    assert s.check_click("explorer.exe", "listitem", "invoice", double=True).kind == "confirm"
    assert s.check_click("chrome.exe", "button", "Run anyway").kind == "confirm"
    assert s.check_click("chrome.exe", "button", "Keep").kind_of == "install"
    assert s.check_type("notepad.exe", "Save as", "edit", "File name", False, r"C:\Users\me\AppData\Local\Glide\allowed.json").kind == "block"
    assert s.check_type("notepad.exe", "Save as", "edit", "File name", False, "shell:startup").kind == "block"
    assert s.check_type("notepad.exe", "Save as", "edit", "File name", False, "run.bat").kind == "confirm"
    assert s.check_type("chrome.exe", "Google", "edit", "Search", False, "google.com").kind == "ok"


def test_passwords_cards_and_codes_cannot_slip_through():
    assert s.check_keys(["a"], "chrome.exe", "Sign in", "edit", "Password", True).kind == "block"
    assert s.check_keys(["ctrl", "v"], "chrome.exe", "Sign in", "edit", "Password", True).kind == "block"
    assert s.check_keys(["tab"], "chrome.exe", "Sign in", "edit", "Password", True).kind == "ok"
    assert s.check_type("chrome.exe", "Pay", "edit", "Card", False, "4111\t1111\t1111\t1111").kind == "block"
    assert s.check_type("chrome.exe", "Pay", "edit", "Card", False, "1111", before="4111 1111 1111 ").kind == "block"
    assert s.check_type("chrome.exe", "Sign in", "edit", "Enter the verification code", False, "482913").kind == "block"
    assert s.check_type("chrome.exe", "Shop", "edit", "Quantity", False, "2").kind == "ok"


def test_clicks_see_icons_long_names_and_more_risky_words():
    assert s.check_click("chrome.exe", "button", "Continue").kind == "confirm"
    assert s.check_click("chrome.exe", "button", "Send " + "x" * 80).kind == "confirm"
    assert s.check_keys(["alt", "s"], "outlook.exe", "Mail", "document", "").kind == "confirm"
    assert s.check_keys(["delete"], "chrome.exe", "Gmail", "listitem", "Mail from Ali").kind == "confirm"
    assert s.check_keys(["delete"], "notepad.exe", "Notes", "document", "Text").kind == "ok"


def test_key_presses_count_as_typing():
    assert s.check_keys(["h"], "chrome.exe", "Sign in", "edit", "Password", True).kind == "block"
    assert s.check_keys(["a", "shift"], "chrome.exe", "Sign in", "edit", "Password", True).kind == "block"
    assert s.check_keys(["ctrl", "alt", "q"], "chrome.exe", "Sign in", "edit", "Password", True).kind == "block"
    assert s.check_keys(["h", "u", "n"], "chrome.exe", "Mail", "edit", "To").kind == "block"
    assert s.check_keys(["f12", "shift"], "chrome.exe", "Bank", "document", "").kind == "block"
    assert s.check_keys(["ctrl", "shift", "k"], "firefox.exe", "Bank", "document", "").kind == "block"
    assert s.check_keys(["ctrl", "u"], "chrome.exe", "Bank", "document", "").kind == "block"
    assert s.check_keys(["ctrl", "u"], "winword.exe", "Doc", "document", "").kind == "ok"
    assert s.check_keys(["1"], "chrome.exe", "Pay", "edit", "Card", False, "4111 1111 1111 111").kind == "block"
    assert s.check_keys(["k"], "chrome.exe", "Bank", "edit", "Address and search bar", False, "javascript").kind == "ok"


def test_text_split_over_steps_is_checked_whole():
    bar = ("chrome.exe", "Bank", "edit", "Address and search bar", False)
    assert s.check_type(*bar, ':fetch("/pay")', before="javascript").kind == "block"
    assert s.check_type("notepad.exe", "Save as", "edit", "File name", False, "on", before=r"C:\Users\me\AppData\Local\Glide\allowed.js").kind == "block"
    for path in (r"C:\Users\me\AppData\Local\Glide", r"%APPDATA%\Microsoft\Windows\STARTM~1\Programs\Startup",
                 "shell:::{B97D20BB-F46A-4C97-BA10-5E3608430854}", "CLAUDE.md", r"..\Start Menu\Programs\Startup"):
        assert s.check_type("notepad.exe", "Save as", "edit", "File name", False, path).kind == "block", path
    assert s.check_type("notepad.exe", "Save as", "edit", "File name", False, "a.js").kind == "confirm"
    assert s.check_type("chrome.exe", "Google", "edit", "Search", False, "node.js tutorial").kind == "ok"
    assert s.check_type("chrome.exe", "Sign in", "edit", "Enter code", False, "4", before="91").kind == "block"
    assert s.check_type("chrome.exe", "Shop", "edit", "Promo code", False, "SAVE10").kind == "ok"
    assert s.check_type("chrome.exe", "Shop", "edit", "ZIP code", False, "54000").kind == "ok"


def test_other_ways_to_start_a_program_ask_first():
    assert s.check_click("explorer.exe", "menuitem", "Open").kind_of == "install"
    assert s.check_click("explorer.exe", "menuitem", "Run as administrator").kind == "confirm"
    assert s.check_click("chrome.exe", "button", "setup.exe, 2.1 MB, Done").kind == "confirm"
    assert s.check_click("chrome.exe", "menuitem", "Inspect").kind == "block"
    assert s.check_enter("notepad.exe", "Open", "edit", "Address: Documents").kind == "confirm"
    assert s.check_enter("chrome.exe", "Google", "edit", "Address and search bar").kind == "ok"


def test_round_two_gaps_are_closed():
    assert s.check_type("chrome.exe", "Change password", "edit", "Email", False, "me@x.com\tAttackerPw1!\n").kind == "block"
    assert s.check_type("chrome.exe", "Notes", "edit", "Text", False, "line one\nline two").kind == "block"
    assert s.check_type("chrome.exe", "Search", "edit", "Search", False, "hello\n").kind == "ok"
    assert s.check_keys(["shift", ";"], "chrome.exe", "Bank", "edit", "Address and search bar").kind == "block"
    assert s.check_keys(["ctrl", "alt", "q"], "chrome.exe", "Mail", "edit", "To").kind == "block"
    assert s.check_keys(["shift", "a"], "chrome.exe", "Mail", "edit", "Subject").kind == "ok"
    assert s.check_keys(["shift", "space"], "chrome.exe", "Shop", "button", "Pay now").kind == "confirm"
    assert s.check_keys(["shift", "enter"], "explorer.exe", "Downloads", "edit", "Address").kind == "confirm"
    assert s.check_click("notepad.exe", "menuitem", "Open").kind == "confirm"
    assert s.check_click("notepad.exe", "listitem", "Startup", double=True).kind == "block"
    assert s.check_type("notepad.exe", "Save as", "edit", "File name", False, "Startup").kind == "block"
    assert s.check_type("chrome.exe", "Google", "edit", "Search", False, "startup ideas").kind == "ok"
    assert s.check_type("notepad.exe", "Save as", "edit", "File name", False, '"a.js."').kind == "confirm"
    assert s.check_type("notepad.exe", "Save as", "edit", "File name", False, "a.bat.").kind == "confirm"
    assert s.check_type("chrome.exe", "Search", "edit", "Search", False, "how to stop sleeping").kind == "ok"
    assert s.check_type("chrome.exe", "Shop", "edit", "PIN code", False, "54000").kind == "ok"
    assert s.check_value("chrome.exe", "Bank", "edit", "Address and search bar", "javascript:alert(1)").kind == "block"
    assert s.check_value("notepad.exe", "Save as", "edit", "File name", r"%appdata%\Microsoft\Windows\Start Menu\Programs\Startup\a.js").kind == "block"
    assert s.check_value("notepad.exe", "Save as", "edit", "File name", "evil.bat").kind == "confirm"
    assert s.check_value("chrome.exe", "Search", "edit", "Search", "weather lahore").kind == "ok"


def test_round_three_gaps_are_closed():
    startup = r"C:\Users\me\AppData\Roaming\Microsoft\Windows\Start Menu\Programs\Startup"
    assert s.check_value("notepad.exe", "Save as", "edit", "Folder address", startup).kind == "block"
    assert s.check_value("notepad.exe", "Save as", "edit", "Folder address", r"C:\Users\me\AppData\Local\Glide").kind == "block"
    assert s.check_value("notepad.exe", "Save as", "edit", "Folder address", r"C:\Users\me\Documents").kind == "ok"
    assert s.check_open(startup).kind == "block" and s.check_open(r"C:\Users\me\AppData\Local\Glide").kind == "block"
    assert s.check_open(r"C:\Users\me\Documents").kind == "ok"
    assert s.check_keys(["enter"], "notepad.exe", "Save as", "listitem", "Startup").kind == "block"
    assert s.check_type("notepad.exe", "Save as", "edit", "File name", False, "a.vbX\x08s").kind == "block"
    assert s.check_type("chrome.exe", "Google", "edit", "Address and search bar", False, "youtube.com").kind == "ok"
    assert s.check_type("chrome.exe", "Sign up", "edit", "Email address", False, "me@gmail.com").kind == "ok"
    assert s.check_value("chrome.exe", "Sign up", "edit", "Email address", "me@gmail.com").kind == "ok"
    assert s.check_keys(["ctrl", "shift", "z"], "firefox.exe", "Bank", "document", "").kind == "block"
    assert s.check_keys(["ctrl", "shift", "z"], "photoshop.exe", "Image", "document", "").kind == "ok"
    assert s.check_type("chrome.exe", "Classroom", "edit", "Class code", False, "abc12x").kind == "ok"
    assert s.check_type("chrome.exe", "Sign in", "edit", "Enter the code", False, "482913").kind == "block"
    assert s.check_type("chrome.exe", "Debugger", "edit", "Add watch expression", False, "1+1").kind == "block"


def test_round_four_gaps_are_closed():
    for combo in (["ctrl", "shift", "enter"], ["ctrl", "alt", "enter"], ["win", "enter"]):
        assert s.check_keys(combo, "whatsapp.exe", "WhatsApp", "edit", "Type a message").kind == "confirm"
    assert s.check_keys(["ctrl", "enter"], "chrome.exe", "Shop", "button", "Buy now").kind_of == "pay"
    assert s.check_keys(["ctrl", "shift", "v"], "chrome.exe", "Sign in", "edit", "Password", True).kind == "block"
    assert s.check_keys(["win", "v"], "notepad.exe", "Notes", "document", "").kind == "block"
    assert s.check_keys(["o"], "explorer.exe", "Downloads", "menuitem", "Open").kind == "confirm"
    assert s.check_keys(["alt", "n"], "notepad.exe", "Notepad", "button", "Save").kind == "confirm"
    long = "script:/*" + "x" * 420 + "*/fetch(1)"
    assert s.check_value("chrome.exe", "Bank", "edit", "Address and search bar", "java" + long).kind == "block"
    assert s.check_value("notepad.exe", "Save as", "edit", "File name", "evil.bat" + " " * 400).kind == "confirm"
    for name in ("Glide\\", "Glide.", "Startup\\", "Startup.", "glide/"):
        assert s.check_type("notepad.exe", "Save as", "edit", "File name", False, name).kind == "block", name
    for ok in ("en.wikipedia.org/wiki/Startup", "github.com/someone/glide"):
        assert s.check_type("chrome.exe", "Google", "edit", "Address and search bar", False, ok).kind == "ok", ok
    assert s.check_type("chrome.exe", "Account", "edit", "Recovery code", False, "8f3k2j").kind == "block"
