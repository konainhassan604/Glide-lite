"""The name, version and folders of this app."""

from __future__ import annotations

import os
from pathlib import Path

LITE = True
NAME = "Glide Lite" if LITE else "Glide"
EXE = NAME + ".exe"
CONTROL = "glide-lite-control.exe" if LITE else "glide-control.exe"
VERSION = "3.2.0"
REPO = "konainhassan604/Glide-lite" if LITE else "konainhassan604/Glide"
SETUP = "GlideLiteSetup.exe" if LITE else "GlideSetup.exe"
LOCAL = Path(os.environ.get("LOCALAPPDATA") or Path.home())
DATA = Path(os.environ.get("GLIDE_DATA") or LOCAL / NAME)
SHARED = LOCAL / "Glide"
