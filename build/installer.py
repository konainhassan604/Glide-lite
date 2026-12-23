"""GlideSetup.exe and GlideLiteSetup.exe: installs for the current user, no administrator rights. Also the uninstaller."""
import ctypes
import os
import shutil
import subprocess
import sys
import time
import winreg
import zipfile
from pathlib import Path

NAME, VERSION = (Path(getattr(sys, "_MEIPASS", ".")) / "name.txt").read_text("utf-8").strip().split("\n")
LOCAL = Path(os.environ["LOCALAPPDATA"])
TARGET = LOCAL / "Programs" / NAME
DATA = LOCAL / NAME
KEYS = r"Software\Microsoft\Windows\CurrentVersion\Uninstall" + "\\"
UNINSTALL = KEYS + NAME
NO_WINDOW = 0x08000000


def box(text: str, flags: int) -> int:
    return ctypes.windll.user32.MessageBoxW(None, text, f"{NAME} Setup", flags | 0x10000)


def close(exe: str) -> bool:
    """Our own program, if it is open: it is closed for the user rather than asking them to find its window."""
    running = lambda: exe.lower() in subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {exe}", "/NH"], capture_output=True,
                                                     text=True, creationflags=NO_WINDOW).stdout.lower()
    if running():
        subprocess.run(["taskkill", "/IM", exe], capture_output=True, creationflags=NO_WINDOW)
        for _ in range(10):
            time.sleep(0.5)
            if not running():
                break
    control = "glide-lite-control.exe" if "Lite" in NAME else "glide-control.exe"
    for _ in range(3):
        if not running():
            subprocess.run(["taskkill", "/T", "/F", "/IM", control], capture_output=True, creationflags=NO_WINDOW)
            return True
        subprocess.run(["taskkill", "/T", "/F", "/IM", exe], capture_output=True, creationflags=NO_WINDOW)
        time.sleep(1.5)
    box(f"{NAME} is still open. Close it and run this again.", 0x40)
    return False


def wait_for_close() -> bool:
    return close(f"{NAME}.exe")


def shortcuts(name: str) -> list[Path]:
    desktop = Path(winreg.QueryValueEx(winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows"
                   r"\CurrentVersion\Explorer\Shell Folders"), "Desktop")[0])
    menu = Path(os.environ["APPDATA"]) / r"Microsoft\Windows\Start Menu\Programs"
    return [menu / f"{name}.lnk", desktop / f"{name}.lnk"]


def take_over_handsfree() -> None:
    """Glide was called Handsfree before. The old program goes; its settings, voices and sign-in become Glide's."""
    old, old_data = LOCAL / "Programs" / "Handsfree", LOCAL / "Handsfree"
    if NAME != "Glide" or not (old.exists() or old_data.exists()) or not close("Handsfree.exe"):
        return
    if old_data.is_dir() and not DATA.exists():
        try:
            old_data.rename(DATA)
        except OSError:
            pass
    shutil.rmtree(old, ignore_errors=True)
    for path in shortcuts("Handsfree"):
        path.unlink(missing_ok=True)
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, KEYS + "Handsfree")
    except FileNotFoundError:
        pass


def links() -> list[Path]:
    return shortcuts(NAME)


def install(payload: Path) -> None:
    if box(f"Install {NAME} on this PC?\n\nIt is added to your Start menu and desktop.", 0x4 | 0x40) != 6:
        return
    if not wait_for_close():
        return
    take_over_handsfree()
    for attempt in range(5):
        try:
            shutil.rmtree(TARGET) if TARGET.exists() else None
            break
        except OSError:
            if attempt == 4:
                raise
            time.sleep(1)
    TARGET.mkdir(parents=True)
    with zipfile.ZipFile(payload) as z:
        z.extractall(TARGET)
    shutil.copy2(sys.executable, TARGET / "Uninstall.exe")
    exe = TARGET / f"{NAME}.exe"
    import comtypes.client
    shell = comtypes.client.CreateObject("WScript.Shell", dynamic=True)
    for path in links():
        s = shell.CreateShortcut(str(path))
        s.TargetPath, s.WorkingDirectory = str(exe), str(TARGET)
        s.Description = "Talk to your PC"
        s.Save()
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL) as k:
        for name, value in {"DisplayName": NAME, "DisplayVersion": VERSION, "DisplayIcon": str(exe),
                            "InstallLocation": str(TARGET), "Publisher": "Glide",
                            "UninstallString": f'"{TARGET / "Uninstall.exe"}" --uninstall'}.items():
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)
    subprocess.Popen([str(exe)], cwd=TARGET)


def remove_data() -> None:
    """Glide and Glide Lite share the voices and the private speech model, kept in Glide's folder: they go only
    when neither program is left."""
    other = LOCAL / "Programs" / ("Glide Lite" if NAME == "Glide" else "Glide")
    shared = LOCAL / "Glide"
    keep = {"speech", "voices"} if other.exists() else set()
    for item in (DATA.iterdir() if DATA.exists() else []):
        if DATA == shared and item.name in keep:
            continue
        try:
            shutil.rmtree(item, ignore_errors=True) if item.is_dir() else item.unlink(missing_ok=True)
        except OSError:
            pass
    if DATA != shared and not other.exists() and not (shared / "settings.json").exists():
        for name in ("speech", "voices"):
            shutil.rmtree(shared / name, ignore_errors=True)
    for folder in (DATA, shared):
        try:
            folder.rmdir()
        except OSError:
            pass


def uninstall() -> None:
    if box(f"Remove {NAME} from this PC?", 0x4 | 0x20) != 6 or not wait_for_close():
        return
    if DATA.exists() and box("Also delete its settings and downloads?", 0x4 | 0x20) == 6:
        remove_data()
    for path in links():
        path.unlink(missing_ok=True)
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, NAME)
    except FileNotFoundError:
        pass
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL)
    except FileNotFoundError:
        pass
    for item in TARGET.iterdir():
        if item.name != "Uninstall.exe":
            shutil.rmtree(item, ignore_errors=True) if item.is_dir() else item.unlink(missing_ok=True)
    box(f"{NAME} was removed.", 0x40)
    subprocess.Popen(f'cmd /c ping -n 4 127.0.0.1 >nul & rmdir /s /q "{TARGET}"', creationflags=NO_WINDOW,
                     cwd=os.environ["TEMP"])


if __name__ == "__main__":
    try:
        uninstall() if "--uninstall" in sys.argv else install(Path(sys._MEIPASS) / "payload.zip")
    except Exception as e:
        box(f"That did not work:\n\n{e}", 0x10)
        sys.exit(1)
