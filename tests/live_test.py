# /// script
# requires-python = ">=3.11"
# dependencies = ["mcp>=1.10,<2", "mss>=9,<11", "pillow>=10", "comtypes>=1.4.8"]
# ///
"""Drives the real mouse and keyboard in a harmless test window.
Run: uv run --script tests/live_test.py <GlideFixture.exe> <folder for output>
"""
import io, subprocess, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
import win
from PIL import Image
from server import Agent, Step

exe, out = sys.argv[1], Path(sys.argv[2])
state = out / "fixture-state.txt"
state.write_text("")
fails = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name, detail if not ok else "")
    if not ok:
        fails.append(name)


asked, answer = [], [False]


def confirm(text, where="", always=""):
    asked.append(text)
    return "once" if answer[0] else "no"


TITLE = "Glide Test Window"
app = subprocess.Popen([exe, str(state)])
agent = Agent(confirm=confirm)
try:
    agent.start()
    check("stop key is armed", agent.listener.armed)
    for _ in range(50):
        if any(w.title == TITLE for w in win.windows()):
            break
        time.sleep(0.1)
    t = time.perf_counter()
    text, pic = agent.look(TITLE)
    print(f"look took {time.perf_counter() - t:.2f}s; display scale {agent.view.scale:.3f}")
    (out / "look.jpg").write_bytes(pic.data)
    ids = {c.name: n for n, c in enumerate(agent.view.controls)}
    check("finds the controls", {"Search", "Password", "Go", "Delete"} <= set(ids), text[:600])
    check("password text is not read", "hunter2" not in text)
    img = Image.open(io.BytesIO(pic.data))
    r = agent.view.controls[ids["Password"]].rect
    check("password field is blacked out", sum(img.getpixel(agent.view.to_image((r[0] + r[2]) / 2, (r[1] + r[3]) / 2))) < 40)

    said = "héllo C:\\new 你好 😀 #1"
    t = time.perf_counter()
    res = agent.act([Step(do="click", element=ids["Search"]), Step(do="type", text=said), Step(do="click", element=ids["Go"])])
    print(f"3 steps took {time.perf_counter() - t:.2f}s")
    check("types and clicks exactly", f"go:{said}" in state.read_text("utf-8"), res[0] + state.read_text("utf-8"))

    go = agent.view.to_image(*[(a + b) / 2 for a, b in zip(agent.view.controls[ids["Go"]].rect[:2], agent.view.controls[ids["Go"]].rect[2:])])
    agent.act([Step(do="click", x=go[0], y=go[1])])
    check("clicks by pixel", state.read_text("utf-8").count("go:") == 2, state.read_text("utf-8"))

    res = agent.act([Step(do="click", element=ids["Delete"]), Step(do="click", element=ids["Go"])])
    check("No stops a delete and the rest", "deleted" not in state.read_text("utf-8") and "STOPPED" in res[0]
          and state.read_text("utf-8").count("go:") == 2 and len(asked) == 1, res[0])
    answer[0] = True
    agent.act([Step(do="click", element=ids["Delete"])])
    check("Yes allows it", "deleted" in state.read_text("utf-8"))

    res = agent.act([Step(do="click", element=ids["Password"]), Step(do="type", text="x")])
    check("never types in a password field", "blocked" in res[0] and "password changed" not in state.read_text("utf-8"), res[0])

    items = agent.view.controls[ids["Items"]].rect if "Items" in ids else agent.view.controls[ids["Item 1"]].rect
    px = agent.view.to_image((items[0] + items[2]) / 2, (items[1] + items[3]) / 2)
    res = agent.act([Step(do="scroll", x=px[0], y=px[1], amount=5)])
    check("scrolls", '"Item 1"' not in res[1] and '"Item 2' in res[1], res[1][:700])

    answer[0] = False
    res = agent.act([Step(do="press", keys="f4+alt")])
    check("No keeps the window open", app.poll() is None and "STOPPED" in res[0], res[0])

    win.press(["escape"]); win.press(["escape"]); time.sleep(0.2)
    check("Claude's own Esc does not trigger stop", not agent.listener.stopped.is_set())
    agent.listener.escape(1.0, False); agent.listener.escape(5.0, False)
    check("two slow Escs do not stop", not agent.listener.stopped.is_set())
    agent.listener.escape(5.4, False)
    before = state.read_text("utf-8")
    res = agent.act([Step(do="click", element=ids["Go"])])
    check("after Esc Esc nothing happens without a Yes", "user stopped you" in res[0] and state.read_text("utf-8") == before, res[0])
    agent.listener.stopped.clear()

    agent.look(TITLE)
    x, y = win.cursor()
    agent._expected = (x + 200, y)
    try:
        agent._check(); took = False
    except win.Stopped:
        took = True
    check("stops when the user takes the mouse", took)

    practice = Agent(dry_run=True, confirm=confirm, listener=agent.listener)
    practice._uncover = lambda: None
    win.activate(next(w for w in win.windows() if w.title == TITLE).hwnd)
    practice.look()
    ids = {c.name: n for n, c in enumerate(practice.view.controls)}
    spot = win.cursor()
    res = practice.act([Step(do="click", element=ids["Go"]), Step(do="press", keys="alt+f4")])
    check("practice mode does nothing", "would click" in res[0] and win.cursor() == spot and state.read_text("utf-8") == before, res[0])

    agent._apps_ready.wait(20)
    check("lists Start menu apps", any("notepad" in a.lower() for a in agent._apps), str(len(agent._apps)))
    check("will not open a terminal", "FAILED" in agent.act([Step(do="open", text="Windows PowerShell")])[0])
finally:
    app.terminate()
print("\nALL PASSED" if not fails else f"\nFAILED: {fails}")
sys.exit(bool(fails))
