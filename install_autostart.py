"""Install or remove silent Windows Startup auto-launch for AntigravityContextPet."""

from __future__ import annotations

import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
APP_PY = BASE_DIR / "app.py"
STARTUP_DIR = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
STARTUP_VBS = STARTUP_DIR / "AntigravityContextPet.vbs"


def find_pythonw() -> Path:
    exe = Path(sys.executable)
    pw = exe.with_name("pythonw.exe")
    if pw.exists():
        return pw
    return exe


def install() -> Path:
    STARTUP_DIR.mkdir(parents=True, exist_ok=True)
    pythonw = find_pythonw()
    vbs = (
        'Set WshShell = CreateObject("WScript.Shell")\n'
        f'WshShell.Run """{pythonw}"" ""{APP_PY}"" --supervisor", 0, False\n'
    )
    STARTUP_VBS.write_text(vbs, encoding="utf-8")
    return STARTUP_VBS


def uninstall() -> bool:
    if STARTUP_VBS.exists():
        STARTUP_VBS.unlink()
        return True
    return False


if __name__ == "__main__":
    if "--uninstall" in sys.argv:
        removed = uninstall()
        print("Removed:" if removed else "Not installed:", STARTUP_VBS)
    else:
        path = install()
        print("Installed startup launcher:", path)
