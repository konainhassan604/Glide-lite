import os
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs
src = os.path.dirname(SPECPATH)
name = os.environ.get("GLIDE_BUILD") or "Glide Lite"
control = "glide-lite-control" if "Lite" in name else "glide-control"
common = dict(pathex=[src], excludes=["tkinter", "matplotlib", "PyQt5", "PySide6", "torch", "av", "hf_xet"])
a = Analysis([os.path.join(src, "app.py")], datas=[(os.path.join(src, f), ".") for f in ("ui.html", "mic.html", "prompt.md", "LICENSE", "README.md")]
             + collect_data_files("faster_whisper")
             + ([(os.environ["GLIDE_VOICES"], "voices")] if os.environ.get("GLIDE_VOICES") else []), hiddenimports=["comtypes.stream", "clr", "sherpa_onnx"],
             binaries=collect_dynamic_libs("sherpa_onnx"), **common)
b = Analysis([os.path.join(src, "server.py")], hiddenimports=["comtypes.stream"], **common)
icon = os.path.join(SPECPATH, "icon.ico")
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name=name, console=False, icon=icon, upx=False)
ctl = EXE(PYZ(b.pure), b.scripts, exclude_binaries=True, name=control, console=True, icon=icon, upx=False)
COLLECT(exe, a.binaries, a.datas, ctl, b.binaries, b.datas, name=name, upx=False)
