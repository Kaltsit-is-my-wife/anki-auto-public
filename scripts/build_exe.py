"""Build a standalone Windows executable for Anki Auto Studio via PyInstaller."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    sep = os.pathsep
    web_ui_arg = f"{ROOT / 'src' / 'anki_auto' / 'web_ui'}{sep}anki_auto/web_ui"
    resources_arg = f"{ROOT / 'src' / 'anki_auto' / 'resources'}{sep}anki_auto/resources"
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--name",
        "anki-auto-studio-windows",
        "--paths",
        str(ROOT / "src"),
        "--add-data",
        web_ui_arg,
        "--add-data",
        resources_arg,
        "--hidden-import",
        "tkinter",
        "--hidden-import",
        "tkinter.filedialog",
        str(ROOT / "scripts" / "studio_exe_entry.py"),
    ]
    print("Running:", " ".join(cmd))
    completed = subprocess.run(cmd, cwd=ROOT, check=False)
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
