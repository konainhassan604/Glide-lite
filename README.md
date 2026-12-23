# Glide Lite

**Talk to your Windows PC and it does the work**, in English or Urdu. Say "open Gmail and read my latest mail" and Glide Lite opens the app, clicks, types and scrolls for you, then tells you what it did.

Glide Lite is the simple version of **[Glide](https://github.com/konainhassan604/Glide)**: one Start/Stop button and a few settings. It uses your own Claude plan (Pro or Max) through Claude Code. You do not need an API key.

> Glide is an independent project. It is not made by Anthropic.

## Download

**[GlideLiteSetup.exe](https://github.com/konainhassan604/Glide-lite/releases/latest/download/GlideLiteSetup.exe)**

## What you need

- Windows 10 or 11
- A Claude Pro or Max plan
- [Claude Code](https://code.claude.com/docs/en/setup) (free, from Anthropic)
- Google Chrome
- A microphone and internet

## Install

1. Run **GlideLiteSetup.exe** and choose **Yes**. If Windows says it does not know the publisher, choose **More info**, then **Run anyway**.
2. Glide Lite opens as a small bar at the top of the screen. Sign in with your own Claude account if it asks.
3. Press **Start** and speak.

## How to use

- Press **Start** once, then keep talking. Press **Stop** to end.
- Say **"stop"** or press **Esc twice** to stop it. Moving the mouse also stops it.
- The bar hides at the top edge when idle. Move the mouse there to bring it back.
- **History:** the History tab lists your requests and its answers. Search it, do a request again, copy it or delete it.

## Quick commands

These work at once, without Claude, in English or Urdu:

- **Volume:** "volume up", "volume down", "mute"
- **Screenshot:** "take a screenshot" (saved in Pictures\Screenshots)
- **Lock:** "lock the screen"
- **Reminders and timers:** "remind me in 10 minutes to call Ali", "set a timer for 5 minutes", "cancel reminders"
- **Open and close:** "open YouTube", "close Notepad" (closing asks first)

## Settings

| Setting | Choices |
| --- | --- |
| Language | English or Urdu |
| How it hears you | **Live** (fast, uses Google through Chrome) or **Private** (slower, stays on your PC) |
| Replies | Read aloud, or only shown in the chat |
| Other sounds | Turn other sounds down while the microphone is on |
| Asking first | **Do everything without asking me**, and **Also pay and delete without asking** |
| Claude account | The one Claude Code uses, or a different one |
| Claude model | Haiku, Sonnet, Opus or Fable |
| Starting and updates | Start with Windows, check for updates, make a problem report |

## Safety and privacy

Glide Lite controls your real mouse and keyboard.

- Normally it asks before it sends, deletes, buys, installs or changes account settings.
- **Do everything without asking me** turns these questions off, except for paying, deleting, and installing or running programs. This is a risk: a web page or message could trick it.
- **Also pay and delete without asking** is a second switch and is off by default. Money and deleted files do not come back.
- It never types passwords, card numbers or one-time codes. It cannot use terminals or administrator prompts.
- A screenshot of your screen is sent to Claude (Anthropic) with each request. Close private things first.
- Glide Lite never reads or stores your Claude login. Claude Code handles the sign-in.
- The History tab keeps only the words of your requests and answers, on this PC, until you clear it.
- Checking for updates asks GitHub for the newest version once a day. Nothing about you is sent.

Each person must use their own Claude account. Anthropic's terms do not allow other products to offer Claude sign-in or to run on their users' Claude plans. If you want to sell Glide Lite or offer it as a service, ask Anthropic first.

## Build from source

Python 3.13 on Windows:

    pip install mcp mss pillow comtypes faster-whisper sounddevice "sherpa-onnx<2" pycaw psutil pywebview pyinstaller pytest
    python app.py
    python -m pytest tests/test_app.py tests/test_safety.py
    python build/build.py <output folder>

## Licence

MIT. See [LICENSE](LICENSE).
