"""Sets everything up and opens the dashboard: python start.py

It installs into .venv inside this folder, so nothing else on the computer changes.
"""
from __future__ import annotations  # so that an old Python reaches the version message

import getpass
import os
import re
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV, ENV_FILE, NEEDS = ROOT / ".venv", ROOT / ".env", ROOT / "requirements.txt"
PYTHON = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
INSTALLED = VENV / "installed.txt"  # what was installed last time, so later starts are quick


def main() -> int:
    if sys.version_info < (3, 11):  # noqa: UP036
        print(f"Invigilator needs Python 3.11 or newer. This is {sys.version.split()[0]}.")
        return 1
    install()
    if not has_key():
        ask_for_key()
    print("Starting the network and its agents. The dashboard opens by itself.", flush=True)
    app = subprocess.Popen([PYTHON, "-m", "invigilator", "serve", "--with-agents", "--pace", "1",
                            "--open", *sys.argv[1:]], cwd=ROOT)
    while True:
        try:
            return app.wait()
        except KeyboardInterrupt:
            pass  # Ctrl+C reaches the app too, which stops its agents before it ends


def install() -> None:
    needs = NEEDS.read_text(encoding="utf-8")
    if PYTHON.exists() and INSTALLED.exists() and INSTALLED.read_text(encoding="utf-8") == needs:
        return
    print("Installing what it needs. This happens once and takes a minute or two.", flush=True)
    if not PYTHON.exists():
        venv.create(VENV, with_pip=True)
    subprocess.run([PYTHON, "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
                    "-r", NEEDS], check=True)
    INSTALLED.write_text(needs, encoding="utf-8")


def has_key(text: str | None = None) -> bool:
    if text is None:
        if os.environ.get("GEMINI_API_KEY"):
            return True
        text = ENV_FILE.read_text(encoding="utf-8-sig") if ENV_FILE.exists() else ""
    return bool(re.search(r"^\s*GEMINI_API_KEY[ \t]*=[ \t]*\S", text, re.MULTILINE))


def ask_for_key() -> None:
    print("\nThe agents think with Google's Gemini, so they need a key. It is free:\n"
          "https://aistudio.google.com/apikey\n")
    if not sys.stdin.isatty():
        print("Put it in .env after GEMINI_API_KEY= and start again.")
        return
    key = getpass.getpass("Paste your key and press Enter (it stays hidden), or just press Enter "
                          "to look around without AI: ").strip()
    if key:
        with ENV_FILE.open("a", encoding="utf-8") as file:
            file.write(f"\nGEMINI_API_KEY={key}\n")
        print("Saved in .env on this computer only. Git ignores that file.")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except subprocess.CalledProcessError:
        sys.exit("The install failed. Check your internet connection, then run it again.")
