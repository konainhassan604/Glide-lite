"""Builds GlideLiteSetup.exe.
Usage: python build/build.py <output folder>"""
import os, re, shutil, subprocess, sys
from pathlib import Path
from PIL import Image, ImageDraw

lite = True
args = sys.argv[1:]
name, setup = ("Glide Lite", "GlideLiteSetup") if lite else ("Glide", "GlideSetup")
here, out = Path(__file__).parent.resolve(), Path(args[0]).resolve()
out.mkdir(parents=True, exist_ok=True)
os.environ["GLIDE_BUILD"] = name
os.environ.pop("GLIDE_VOICES", None)
version = re.search(r'VERSION = "([\d.]+)"', (here.parent / "brand.py").read_text("utf-8"))[1]
im = Image.new("RGBA", (256, 256))
d = ImageDraw.Draw(im)
d.rounded_rectangle((8, 8, 248, 248), 56, fill="#1d6b4a")
d.rounded_rectangle((98, 48, 158, 150), 30, fill="white")
d.arc((70, 82, 186, 182), 0, 180, fill="white", width=14)
d.line((128, 180, 128, 208), fill="white", width=14)
im.save(here / "icon.ico", sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)])


def pack(*args):
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--log-level", "ERROR", "--distpath", str(out / "dist"),
                    "--workpath", str(out / "work"), *map(str, args)], check=True, cwd=out)


pack(here / "app.spec")
zip_path = shutil.make_archive(str(out / "payload"), "zip", out / "dist" / name)
(out / "name.txt").write_text(f"{name}\n{version}", encoding="utf-8")
pack("--onefile", "--windowed", "--name", setup, "--icon", here / "icon.ico", "--specpath", out,
     "--add-data", f"{zip_path};.", "--add-data", f"{out / 'name.txt'};.", "--exclude-module", "tkinter",
     "--exclude-module", "numpy", here / "installer.py")
print("built", out / "dist" / f"{setup}.exe", round((out / "dist" / f"{setup}.exe").stat().st_size / 1e6), "MB")
