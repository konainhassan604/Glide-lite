"""Run: uv run --no-project --with pytest --with numpy pytest tests/test_app.py"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
import ears
import engine
import instant
import quiet
import speech
import voice
import wake
import win


def test_language_is_picked_only_from_the_ones_the_user_speaks():
    heard = [("hi", 0.6), ("ur", 0.3), ("en", 0.05)]
    assert speech.pick_language(heard, ["ur", "en"]) == "ur"
    assert speech.pick_language(heard, []) == "hi"
    assert speech.pick_language([], ["ur"]) == "ur"


def test_api_keys_never_reach_claude(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "x")
    env = engine.clean_env(A="1")
    assert env["A"] == "1" and not [k for k in env if k.startswith(("ANTHROPIC", "CLAUDE_CODE"))]


def test_command_gives_claude_only_screen_control(tmp_path):
    c = engine.Claude("claude", ["py", "server.py"], tmp_path, print, practice=True)
    cmd = c.command()
    assert cmd[cmd.index("--tools") + 1] == "" and "--strict-mcp-config" in cmd
    assert not any("skip-permissions" in a for a in cmd)
    assert "--practice" in json.loads((tmp_path / "mcp.json").read_text())["mcpServers"]["glide"]["args"]


def test_events_become_plain_words(tmp_path):
    seen = []
    c = engine.Claude("claude", ["py"], tmp_path, lambda k, t: seen.append((k, t)))
    c.busy = True
    c.handle({"type": "system", "subtype": "init", "session_id": "s1", "mcp_servers": []})
    c.handle({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "name": "mcp__glide__act", "input": {"steps": [{"do": "open", "text": "Notepad"}, {"do": "type", "text": "hi"}]}},
        {"type": "text", "text": "Done."}]}})
    c.handle({"type": "result", "is_error": False})
    assert seen == [("step", "Opening Notepad, then typing"), ("say", "Done."), ("done", "")]
    assert c.session == "s1" and not c.busy and "s1" in c.command()


def test_odd_tool_input_does_not_crash():
    assert engine.describe_step("act", {"steps": "oops"}) == "Working"
    assert engine.describe_step("act", {}) == "Working"


def test_reply_voice_follows_the_script():
    assert voice.language("نوٹ پیڈ کھل گیا ہے۔") == "ur"
    assert voice.language("नोटपैड खुल गया है।") == "hi"
    assert voice.language("Notepad is open.") == ""
    assert voice.language("تم فتح المفكرة") == ""


def test_roman_reply_is_shown_and_its_script_is_spoken():
    shown, spoken = engine.split_speech("Notepad khul gaya hai.\n<speak>نوٹ پیڈ کھل گیا ہے۔</speak>")
    assert shown == "Notepad khul gaya hai." and spoken == "نوٹ پیڈ کھل گیا ہے۔" and voice.language(spoken) == "ur"
    assert engine.split_speech("Done.") == ("Done.", "Done.")
    assert engine.split_speech("Ho gaya.\n<speak>ہو گیا") == ("Ho gaya.", "ہو گیا")


def test_roman_setting_reaches_claude(tmp_path):
    for roman in (True, False):
        engine.Claude("claude", ["py"], tmp_path, print, roman=roman).command()
        assert ("cannot read Urdu or Hindi script" in (tmp_path / "prompt.md").read_text("utf-8")) is roman


APPS = {"Notepad": "1", "Google Chrome": "2", "Calculator": "3"}


def test_instant_requests_in_every_script():
    down = [{"do": "scroll", "direction": "down", "amount": 5}]
    for said in ("scroll down", "Neeche scroll karo", "نیچے سکرول کرو", "नीचे स्क्रॉल करो", "ab neeche karo"):
        assert instant.match(said, APPS) == down, said
    for said in ("YouTube kholo", "open youtube", "یوٹیوب کھولو", "यूट्यूब खोलो"):
        assert instant.match(said, APPS) == [{"do": "open", "text": "https://www.youtube.com"}], said
    assert instant.match("notepad kholo", APPS) == [{"do": "open", "text": "Notepad"}]
    assert instant.match("کروم کھولو", APPS) == [{"do": "open", "text": "Google Chrome"}]


def test_longer_requests_go_to_claude():
    for said in ("notepad kholo aur list likho", "open the second result", "delete everything",
                 "scroll down and click save", "powershell kholo"):
        assert instant.match(said, APPS) is None, said


def test_stop_words_only_as_the_whole_sentence():
    assert all(instant.is_stop(w) for w in ("Stop.", "ruko", "رکو", "बस", "Bas karo!"))
    assert not instant.is_stop("bus stop dhoondo") and not instant.is_stop("stop the video")


def test_background_talk_is_ignored():
    assert engine.split_speech("<ignore>") == ("", "")


def test_own_account_is_kept_apart(tmp_path):
    assert engine.account_env(tmp_path)["CLAUDE_CONFIG_DIR"] == str(tmp_path)


def test_every_language_has_a_live_locale():
    assert set(ears.LOCALES) == set(speech.LANGUAGES)


def test_only_our_own_microphone_page_is_believed(tmp_path):
    import urllib.error
    import urllib.request
    page, heard = tmp_path / "p.html", []
    page.write_text("x")
    e = ears.Ears(page, tmp_path, lambda k, v: heard.append((k, v)), port=0)
    e._open = lambda: None
    from http.server import ThreadingHTTPServer
    import threading
    srv = ThreadingHTTPServer(("127.0.0.1", 0), e._handler())
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def post(token, host="localhost"):
        req = urllib.request.Request(f"http://127.0.0.1:{srv.server_port}/e?t={token}", b'{"k":"text","v":"hi"}',
                                     {"Host": f"{host}:{srv.server_port}"})
        try:
            return urllib.request.urlopen(req).status
        except urllib.error.HTTPError as err:
            return err.code

    assert post("guess") == 403 and post(e._token, "evil.example") == 403 and not heard
    assert post(e._token) == 204 and heard == [("text", "hi")]
    srv.shutdown()


def test_own_echo_is_told_from_the_user():
    reply = "نوٹ پیڈ کھل گیا ہے اور فہرست لکھ دی ہے۔"
    assert voice.is_echo("نوٹ پیڈ کھل گیا ہے", reply)
    assert not voice.is_echo("اب یوٹیوب پر ویڈیو تلاش کرو", reply)


def test_warm_up_is_never_shown(tmp_path):
    seen = []
    c = engine.Claude("claude", ["py"], tmp_path, lambda k, t: seen.append(k))
    c._warming = True
    c.handle({"type": "assistant", "message": {"content": [{"type": "text", "text": "<ignore>"}]}})
    c.handle({"type": "result", "is_error": False})
    assert not seen and not c._warming
    c.handle({"type": "assistant", "message": {"content": [{"type": "text", "text": "Hi"}]}})
    assert seen == ["say"] and c.busy


def test_a_screenshot_survives_the_trip_to_the_other_process(tmp_path):
    v = win.View(10, 20, 1920, 1080, 0.75, win.Win(5, "ٹیسٹ", "a.exe", (1, 2, 3, 4)),
                 [win.Control("button", "Go", (5, 6, 7, 8), False)])
    win.save_view(v, str(tmp_path / "v.json"))
    assert win.load_view(str(tmp_path / "v.json")) == v


def test_only_our_own_conversations_are_deleted(tmp_path):
    ours, theirs = "00000000-1111-2222-3333-444444444444", "99999999-1111-2222-3333-444444444444"
    folder = tmp_path / "acc" / "projects" / "p"
    folder.mkdir(parents=True)
    for i in (ours, theirs):
        (folder / f"{i}.jsonl").write_text("x")
    c = engine.Claude("claude", ["py"], tmp_path, print, account=tmp_path / "acc")
    c.handle({"type": "system", "subtype": "init", "session_id": ours, "mcp_servers": []})
    c.forget()
    assert [p.stem for p in folder.iterdir()] == [theirs]


def test_pointer_glides_and_gives_way(monkeypatch):
    import pytest
    at = [0, 0]
    path = []
    monkeypatch.setattr(win, "cursor", lambda: tuple(at))
    monkeypatch.setattr(win, "move", lambda x, y: (path.append((x, y)), at.__setitem__(slice(None), [x, y])))
    start = time.perf_counter()
    win.glide(1800, 900)
    assert path[-1] == (1800, 900) and len(path) > 10 and time.perf_counter() - start < 0.6
    assert all(b[0] >= a[0] for a, b in zip(path, path[1:]))

    def taken():
        if len(path) > 5:
            at[:] = [900, 10]
    path.clear()
    with pytest.raises(win.Stopped):
        win.glide(0, 900, taken)
    assert path[-1] != (0, 900)


def test_auto_picks_the_language_that_was_spoken():
    urdu = {"ur-PK": "نوٹ پیڈ کھولو اور فہرست لکھو", "en-US": "notepad kholo aur fehrist likho"}
    english = {"ur-PK": "اوپن نوٹ پیڈ اینڈ رائٹ اے لسٹ", "en-US": "open Notepad and write a list"}
    assert ears.pick(urdu) == "ur-PK" and ears.pick(english) == "en-US"
    assert ears.pick({"en-US": "kya"}) == "en-US" and ears.pick({"ur-PK": "کیا", "hi-IN": "क्या"}) == "ur-PK"
    assert ears.pick({"en-US": "the", "ur-PK": "فوٹوگرافروں کے ساتھ اغوا شدگان کو"}) == "ur-PK"


def test_called_by_name_in_any_script():
    for said, rest in {"Noor YouTube kholo": "YouTube kholo", "نور یوٹیوب کھولو": "یوٹیوب کھولو", "नूर यूट्यूब खोलो": "यूट्यूब खोलो",
                       "hey Noor, open Notepad": "hey open Notepad", "یوٹیوب کھولو نور": "یوٹیوب کھولو", "Noor": ""}.items():
        assert wake.called(said, "Noor") == rest, said
    for lyrics in ("tum hi ho ab tum hi ho", "تم ہی ہو اب تم ہی ہو", "YouTube kholo", "نظر کے سامنے جگر کے پاس"):
        assert wake.called(lyrics, "Noor") is None, lyrics
    assert wake.called("سارہ گانا بند کرو", "Sara") == "گانا بند کرو" and wake.called("جاروس رکو", "Jarvis") == "رکو"
    assert wake.usable("Sara")
    assert not wake.usable("A") and not wake.usable("")


class FakeSession:
    def __init__(self, key, name, volume, pid=1, state=1):
        self.InstanceIdentifier, self.ProcessId, self.State, self.v = key, pid, state, volume
        self.Process = type("P", (), {"name": lambda _: name})()
        self.SimpleAudioVolume = self

    def GetMasterVolume(self):
        return self.v

    def SetMasterVolume(self, v, _):
        self.v = v


def test_music_goes_down_and_comes_back(tmp_path):
    music, ours, call = FakeSession("m", "chrome.exe", 0.8), FakeSession("o", "chrome.exe", 1.0, pid=9), FakeSession("c", "WhatsApp.exe", 1.0)
    every = [music, ours, call]
    q = quiet.Quieter(tmp_path / "v.json", lambda pid: pid == 9, lambda: every)
    q.set(quiet.LISTENING)
    q.set(quiet.SPEAKING)
    assert abs(music.v - 0.8 * quiet.SPEAKING) < 0.01 and ours.v == 1.0 and call.v == 1.0
    quiet.Quieter(tmp_path / "v.json", lambda pid: pid == 9, lambda: every).recover()
    assert abs(music.v - 0.8) < 0.01 and not (tmp_path / "v.json").exists()


def test_the_users_own_volume_change_wins(tmp_path):
    music = FakeSession("m", "chrome.exe", 0.8)
    q = quiet.Quieter(tmp_path / "v.json", lambda pid: False, lambda: [music])
    q.set(quiet.LISTENING)
    music.v = 0.6
    q.set(quiet.SPEAKING)
    q.set(quiet.LISTENING)
    assert music.v == 0.6
    q.set(None)
    assert music.v == 0.6


def test_no_other_program_can_share_the_microphone_address():
    import socket
    from http.server import BaseHTTPRequestHandler
    first = ears.serve(BaseHTTPRequestHandler, 47950)
    second = ears.serve(BaseHTTPRequestHandler, 47950)
    assert first.server_port != second.server_port
    thief = socket.socket()
    thief.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        thief.bind(("127.0.0.1", first.server_port))
        shared = True
    except OSError:
        shared = False
    for s in (first, second):
        s.server_close()
    thief.close()
    assert not shared


def test_every_language_has_both_voices_and_grammar(tmp_path):
    for code in voice.LANGUAGES:
        assert {(code, "male"), (code, "female")} <= set(voice.VOICES)
    for kind, form in (("male", "kar raha hoon"), ("female", "kar rahi hoon")):
        c = engine.Claude("claude", ["py"], tmp_path, print)
        c.voice = kind
        c.command()
        assert form in (tmp_path / "prompt.md").read_text("utf-8")


def test_a_job_asks_once_per_kind(monkeypatch):
    import server
    asked = []
    a = server.Agent(dry_run=False, confirm=lambda *x: asked.append(x) or "once", listener=type("L", (), {"stopped": __import__("threading").Event(), "armed": True})())
    a._approved = set()
    import safety
    v = safety.Verdict("confirm", "presses ctrl+w, which closes the tab", "close")
    for _ in range(5):
        a._gate(v, "Chrome (chrome.exe)", "")
    assert len(asked) == 1
    a._gate(safety.Verdict("confirm", "sends", "send"), "Chrome (chrome.exe)", "")
    a._gate(safety.Verdict("confirm", "sends", "send"), "Chrome (chrome.exe)", "")
    assert len(asked) == 3


def test_a_slow_app_does_not_hold_up_the_screenshot(monkeypatch):
    calls = []
    monkeypatch.setattr(win, "_client", lambda: (None, None))
    monkeypatch.setattr(win, "_controls", lambda h, n: (calls.append(h), time.sleep(3), [win.Control()])[2])
    start = time.perf_counter()
    assert win.controls(777) == [] and time.perf_counter() - start < 1.5
    assert win.controls(777) == [] and len(calls) == 1
    win._slow.clear()


def test_english_and_roman_replies_get_a_voice():
    assert voice.latin("The latest email is from Instagram.") and voice.latin("Notepad khul gaya hai.")
    assert not voice.latin("نوٹ پیڈ کھل گیا ہے") and not voice.latin("")
    for kind in ("male", "female"):
        sound = voice.windows_voice("Hello.", kind)
        assert sound[:4] == b"RIFF" and len(sound) > 5000


def test_own_leaked_voice_does_not_silence_the_reply():
    reply = "تازہ ترین ای میل کوپن اینڈ کوڈ سکریپر الرٹس کی طرف سے ہے اور اس میں لکھا ہے کہ انسٹاگرام کا سکریپر ناکام ہو گیا"
    assert voice.is_echo("ای میل کوپن اور کوڈ الرٹ کی طرف ہے", reply, 0.4)
    assert not voice.is_echo("رکو اب یوٹیوب کھولو", reply, 0.4)


def test_each_part_of_a_reply_gets_the_voice_of_its_language():
    reply = "Subject: Scraper failure. The Instagram link could not be found at 8:32 PM.\nیہ ایک خودکار الرٹ ہے، آپ کو کچھ کرنے کی ضرورت نہیں۔"
    got = voice.parts(reply)
    assert [c for c, _ in got] == ["", "ur"] and got[0][1].startswith("Subject") and "8:32 PM" in got[0][1]
    assert voice.parts("نوٹ پیڈ کھل گیا ہے۔") == [("ur", "نوٹ پیڈ کھل گیا ہے۔")]
    assert voice.parts("...") == [] and voice.parts("Done.") == [("", "Done.")]


def test_stop_said_over_a_reply_stops_it_but_the_reply_itself_does_not():
    import types

    import app

    def me(reply, speaking=True, busy=False):
        return types.SimpleNamespace(_reply=reply, _own_voice=lambda: speaking, _claude=types.SimpleNamespace(busy=busy),
                                     _settings={"name": "Noor"}, _hands=types.SimpleNamespace(_apps={"Notepad": "x"}))

    reading = me("Hi Ali, the meeting has moved to Monday at ten.")
    assert app.App._stop_now(reading, "the meeting has moved stop")
    assert app.App._stop_now(reading, "ہائی علی دی میٹنگ اسٹاپ") and app.App._stop_now(reading, "meeting ruk jao")
    assert app.App._stop_now(reading, "بس کرو") and not app.App._stop_now(reading, "the meeting has moved")
    own = me("Please stop the car. بس اتنا ہی ہے")
    assert not app.App._stop_now(own, "please stop") and not app.App._stop_now(own, "پلیز اسٹاپ") and not app.App._stop_now(own, "بس")
    assert not app.App._stop_now(me("", speaking=False), "itna hi likho bas")
    assert app.App._stop_now(me("", speaking=False, busy=True), "Stop.") and not app.App._stop_now(me("", False, True), "video stop")
    reading = me("The meeting has moved to Friday.")
    assert not app.App._stop_now(reading, "notepad band karo") and app.App._stop_now(reading, "bas band karo")
    assert app.App._stop_now(reading, "Noor band karo") and app.App._stop_now(reading, "ye sab band karo")


def test_text_read_from_the_screen_is_spoken_as_it_is_beside_a_roman_line():
    shown, aloud = engine.split_speech("Hello Sam, the book is ready.\nThank you.\n\nSummary chahiye?\n<speak>خلاصہ چاہیے؟</speak>")
    assert shown == "Hello Sam, the book is ready.\nThank you.\nSummary chahiye?"
    assert aloud == "Hello Sam, the book is ready.\nThank you.\nخلاصہ چاہیے؟"
    assert engine.split_speech("Khul gaya. <speak>کھل گیا۔</speak>") == ("Khul gaya.", "کھل گیا۔")
    two = "Maine Notepad khol diya hai.\nAb bata dein kya likhna hai.\n<speak>میں نے نوٹ پیڈ کھول دیا ہے۔ اب بتا دیں کیا لکھنا ہے۔</speak>"
    assert engine.split_speech(two)[1] == "میں نے نوٹ پیڈ کھول دیا ہے۔ اب بتا دیں کیا لکھنا ہے۔"


def test_do_everything_switch_leaves_paying_and_deleting_to_their_own_switch(tmp_path):
    import permits

    p = permits.Permits(str(tmp_path / "allowed.json"))
    assert not p.allowed("send", "whatsapp.exe") and not p.allowed("call", "whatsapp.exe")
    p.set_all(True, False)
    assert all(p.allowed(k, "chrome.exe") for k in ("send", "account", "call", "close", "web", "other"))
    assert not p.allowed("pay", "chrome.exe") and not p.allowed("delete", "explorer.exe") and not p.allowed("install", "x.exe")
    p.set_all(True, True)
    assert p.allowed("pay", "chrome.exe") and p.allowed("delete", "explorer.exe")
    p.set_all(False, True)
    assert not p.allowed("pay", "chrome.exe") and not p.allowed("send", "chrome.exe") and not p.read()["money"]
    (tmp_path / "allowed.json").write_text("{broken")
    assert not p.allowed("send", "chrome.exe")
    (tmp_path / "allowed.json").write_text(json.dumps({"all": True, "money": True, "less": True}))
    assert not p.allowed("send", "chrome.exe") and not permits.Permits(str(tmp_path / "allowed.json")).read()["all"]


def test_passwords_cards_and_terminals_stay_blocked_whatever_is_switched_on():
    import safety

    assert safety.check_type("chrome.exe", "Sign in", "edit", "Password", True, "secret").kind == "block"
    assert safety.check_type("chrome.exe", "Pay", "edit", "Card number", False, "4111 1111 1111 1111").kind == "block"
    assert safety.check_open("powershell").kind == "block"


def test_a_chosen_language_is_the_only_one_heard_and_auto_hears_two():
    import types

    import app

    class Whisper:
        def text(self, audio, allowed):
            self.allowed = allowed
            return "", ""

    def heard_with(chosen, ticked=("ur", "en")):
        me = types.SimpleNamespace(_settings={"languages": list(ticked), "talk_language": chosen}, _whisper=Whisper(),
                                   _page=lambda *a: None, _end_talk=lambda: None, _talking=False, _rec_started=0.0, _sends=0)
        me._languages = lambda: app.App._languages(me)
        try:
            app.App._heard(me, object(), "")
        except AttributeError:
            pass
        return app.App._languages(me), me._whisper.allowed

    assert heard_with("en") == (["en"], ["en"]) and heard_with("ur") == (["ur"], ["ur"])
    assert heard_with("auto") == (["ur", "en"], ["ur", "en"])
    assert heard_with("hi", ("ur", "hi", "en")) == (["hi"], ["hi"])


def test_glide_lite_keeps_its_fixed_choices_but_lets_spoken_replies_be_switched_off(monkeypatch):
    import app

    monkeypatch.setattr(app.brand, "LITE", True)
    off = app.lite(dict(app.DEFAULTS) | {"speak": False, "voice": "female", "wake": True, "talk_language": "hi"})
    assert off["speak"] is False and off["voice"] == "male" and off["wake"] is False and off["talk_language"] == "ur"
    assert app.lite(dict(app.DEFAULTS))["speak"] is True


def test_volume_screenshot_lock_reminders_and_timers_are_heard_in_every_language():
    assert instant.local("Awaz barhao") == ("volume", "up") and instant.local("آواز کم کرو") == ("volume", "down")
    assert instant.local("mute") == ("volume", "mute") and instant.local("screenshot le lo") == ("screenshot",)
    assert instant.local("pc lock karo") == ("lock",) and instant.local("لاک کر دو") == ("lock",)
    assert instant.local("remind me in 10 minutes to call Ali") == ("remind", 600, "call ali")
    assert instant.local("10 minute baad yaad dilana ke chai banani hai") == ("remind", 600, "chai banani hai")
    assert instant.local("5 منٹ کا ٹائمر لگاؤ") == ("timer", 300) and instant.local("aadha ghanta baad yaad dilana") == ("remind", 1800, "")
    assert instant.local("timer band karo") == ("cancel", "timer") and instant.local("cancel reminders") == ("cancel", "remind")
    for other in ("band karo", "stop", "open youtube", "remind me", "notepad kholo aur list likho", "volume"):
        assert instant.local(other) is None


def test_closing_goes_through_the_usual_checks_and_routines_are_said_by_name():
    apps = {"Notepad": "x", "Google Chrome": "y"}
    assert instant.close("notepad band karo", apps) == [{"do": "focus", "text": "=app:Notepad"},
                                                        {"do": "press", "keys": "alt+f4", "risky": "closes Notepad"}]
    assert instant.close("youtube band karo", apps)[1]["keys"] == "ctrl+w" and instant.close("music band karo", apps) is None
    morning = {"name": "Subah ka kaam", "steps": ["open gmail"]}
    assert instant.routine("subah ka kaam chalao", [morning]) == morning and instant.routine("subah", [morning]) is None


def test_reminders_survive_a_restart_and_history_keeps_words_only(tmp_path):
    import extras
    fired = []
    r = extras.Reminders(tmp_path / "r.json", lambda x, missed: fired.append((x["what"], missed)))
    r.add(3600, "later")
    (tmp_path / "old.json").write_text(json.dumps([{"at": time.time() - 600, "what": "old", "kind": "remind"}]))
    extras.Reminders(tmp_path / "old.json", lambda x, missed: fired.append((x["what"], missed))).start()
    time.sleep(1.5)
    assert fired == [("old", True)] and [x["what"] for x in extras.Reminders(tmp_path / "r.json", None).pending()] == ["later"]
    h = extras.History(tmp_path / "h.json")
    rid = h.add("open notepad"); h.answer("Notepad is open.", rid); h.answer("not filed without an id")
    assert h.read()[0]["asked"] == "open notepad" and h.read()[0]["answer"] == "Notepad is open."
    h.clear()
    assert h.read() == []
    assert extras.newer("v3.1.1", "3.1.0") and not extras.newer("v3.1.0", "3.1.0") and not extras.newer("v3.0.9", "3.1.0")


def test_durations_in_two_parts_little_and_requests_that_end_in_a_stop_word():
    assert instant.local("remind me in 1 hour 30 minutes to take medicine") == ("remind", 5400, "take medicine")
    assert instant.local("mujhe 10 minute baad yaad dilana") == ("remind", 600, "")
    assert instant.local("volume thora kam karo") == ("volume", "down") and instant.local("volume up karo") == ("volume", "up")
    assert instant.local("remind me in 1 hour and 30 minutes") == ("remind", 5400, "")
    assert instant.local("remind me in 2 minutes and 3 seconds to stretch") == ("remind", 123, "stretch")
    assert instant.close("google band karo", {"Notepad": "x"}) is None


def test_history_files_each_answer_under_its_own_request_and_updates_need_a_checksum(tmp_path, monkeypatch):
    import extras
    h = extras.History(tmp_path / "h.json")
    first, second = h.add("ask claude"), h.add("volume up")
    h.answer("Volume up.", second); h.answer("Claude's answer " + "x" * 400, first)
    items = h.read()
    assert items[0]["answer"].startswith("Claude's answer") and len(items[0]["answer"]) <= extras.History.ANSWER
    assert items[1]["answer"] == "Volume up."
    extras.write_json(tmp_path / "s.json", {"a": 1})
    assert json.loads((tmp_path / "s.json").read_text()) == {"a": 1} and not (tmp_path / "s.json.new").exists()

    class Reply:
        def __init__(self, data): self.data = data
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def read(self, *a): return json.dumps(self.data).encode()
    url = f"https://github.com/{extras.brand.REPO}/releases/download/v9.0.0/{extras.brand.SETUP}"
    release = {"tag_name": "v9.0.0", "assets": [{"name": extras.brand.SETUP, "browser_download_url": url, "size": 10}]}
    monkeypatch.setattr(extras.urllib.request, "urlopen", lambda *a, **k: Reply(release))
    assert extras.check_update(extras.brand.SETUP) is None
    release["assets"][0]["digest"] = "sha256:" + "a" * 64
    assert extras.check_update(extras.brand.SETUP)["version"] == "9.0.0"
    release["assets"][0]["browser_download_url"] = "https://github.com/someone/else/releases/download/v9.0.0/x.exe"
    assert extras.check_update(extras.brand.SETUP) is None


def test_unclear_reminders_go_to_claude_and_mute_is_not_a_toggle():
    assert instant.local("remind me in an hour and a half") == ("remind", 5400, "")
    assert instant.local("remind me in 3 minutes 2 minute noodles") is None
    assert instant.local("remind me in 10 minutes to call Ali and in 1 hour to leave") is None
    assert instant.local("remind me in 5 minutes 2 pills") == ("remind", 300, "2 pills")
    assert instant.local("unmute") == ("volume", "unmute") and instant.local("awaz band karo") == ("volume", "mute")


def test_round_four_phrases():
    assert instant.local("cancel all timers") == ("cancel", "timer") and instant.local("cancel all reminders") == ("cancel", "remind")
    assert instant.local("cancel reminders and timers") == ("cancel", "all")
    assert instant.local("sarhe teen ghante baad yaad dilana") is None
    assert instant.local("remind me in 1 hour or 2 hours") is None
    assert instant.local("remind me in 15 min to check the oven") == ("remind", 900, "check the oven")
    assert instant.local("remind me in 10 minutes 30 second plank") is None


def test_history_items_can_be_deleted_one_at_a_time(tmp_path):
    import extras
    h = extras.History(tmp_path / "h.json")
    a, b = h.add("open notepad"), h.add("volume up")
    h.remove(a)
    assert [x["asked"] for x in h.items()] == ["volume up"]
    h.remove(12345)
    assert [x["id"] for x in h.items()] == [b]


def test_called_by_name_keeps_listening_without_talk(monkeypatch):
    import types
    import app
    started, errors = [], []

    class Me:
        _settings = {"wake": True, "voice_model": "fast"}
        _claude = object()
        _errors: list = []
        _relaunched_at = -100.0
        _whisper = types.SimpleNamespace(ready_now=lambda name: True)
        def __init__(self, talking=False, off=False, alive=True, ready=True):
            self._talking, self._mic_off, self._cold, self._window = talking, off, False, True
            self.relaunched, self.up = [], alive
            self._live = types.SimpleNamespace(alive=lambda: self.up, was_ready=lambda: ready,
                                               listen=lambda langs: (self.relaunched.append(1), setattr(self, "up", True)))
        def _hearing(self): return "live"
        def _languages(self): return ["en"]
        def _start_talk(self, auto=False): started.append(auto); self._talking = True
        def _end_talk(self): self._talking = False
        def _set_mic_off(self, off, remember=True): self._mic_off = off
        def _page(self, kind, value=""): errors.append(kind)

    def one_round(me, is_locked):
        rounds = iter([None, "stop"])
        monkeypatch.setattr(app.time, "sleep", lambda s: setattr(me, "_window", None) if next(rounds) else None)
        monkeypatch.setattr(app.win, "locked", lambda: is_locked)
        app.App._keep_listening(me)
        return me
    assert one_round(Me(), False)._talking and started == [True]           # the name switch alone opens the microphone
    assert not one_round(Me(off=True), False)._talking and started == [True]  # turned off by the user: it stays off
    assert not one_round(Me(talking=True), True)._talking and started == [True]  # locked: it rests
    me = one_round(Me(talking=True, alive=False), False)  # Chrome went away after listening: opened again, once
    assert me.relaunched == [1] and me._talking
    me = one_round(Me(talking=True, alive=False, ready=False), False)  # closed before it ever listened: left off
    assert not me.relaunched and not me._talking and me._mic_off and "error" in errors


def test_private_voice_listens_again_after_words_without_the_name_but_not_after_a_request():
    import app
    again = []

    class Me:
        _settings = {"wake": True}
        _rec_started, _sends = 0.0, 0
        _whisper = type("W", (), {"text": staticmethod(lambda audio, langs: ("open notepad", "en"))})()
        def __init__(self, sends): self.sends = sends
        def _page(self, *a): pass
        def _languages(self): return ["en"]
        def _said(self, text, began=0.0): self._sends += self.sends  # 0: the name was not used; 1: a request went out
        def _listen_again(self): again.append(self.sends)
    app.App._heard(Me(0), None, "")
    app.App._heard(Me(1), None, "")
    assert again == [0]  # after a request, listening starts again when it is done, not while its answer is read out


def test_live_page_does_not_use_chromes_noise_suppression_and_restarts_a_deaf_session():
    page = (Path(__file__).parent.parent / "mic.html").read_text("utf-8")
    assert "echoCancellation: true, noiseSuppression: false" in page
    assert "e.restart()" in page and "ear.track.stop()" in page


def test_history_ids_survive_the_trip_through_javascript(tmp_path):
    import extras
    h = extras.History(tmp_path / "h.json")
    rid = h.add("open notepad")
    assert rid > 2 ** 53  # too long for a JavaScript number: it travels as text
    h.remove(str(rid))
    assert h.items() == []


def test_a_name_heard_in_songs_does_not_count_in_english_letters():
    assert wake.called("Jon, open notepad", "John") == "open notepad" and wake.called("Joan open it", "John") == "open it"
    assert wake.called("Nur YouTube kholo", "Noor") == "YouTube kholo" and wake.called("Sarah stop", "Sara") == "stop"
    for overheard in ("jaan meri jaan", "join the meeting", "Jane open it", "June is here"):
        assert wake.called(overheard, "John") is None, overheard


def test_the_name_switch_starts_off_after_the_update(tmp_path):
    import app
    old = tmp_path / "settings.json"
    old.write_text(json.dumps({"version": 2, "wake": True, "name": "John"}))
    s = app.read_settings(old)
    assert s["version"] == 3 and not s["wake"] and s["name"] == "John" and s["mic_off"] is False
