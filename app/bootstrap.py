"""Installs the Python packages from requirements.txt when they're missing or change."""

import hashlib
import importlib.util
import json
import logging
import subprocess
import sys
import time

from .util import APP_DIR, FROZEN, IS_WIN, data_dir, no_window

log = logging.getLogger("bootstrap")

REQUIREMENTS = APP_DIR / "requirements.txt"
MODULES = {"pywebview": "webview", "pyaudiowpatch": "pyaudiowpatch", "pystray": "pystray", "Pillow": "PIL",
           "psutil": "psutil", "numpy": "numpy"}


def _missing():
    names = ["pywebview", "psutil", "numpy"] + (["pyaudiowpatch", "pystray", "Pillow"] if IS_WIN else [])
    return [n for n in names if importlib.util.find_spec(MODULES[n]) is None]


def ensure_packages(say=print):
    if FROZEN or not REQUIREMENTS.exists():  # the installed app already contains everything it needs
        return
    stamp_file = data_dir() / "packages.json"
    digest = hashlib.sha256(REQUIREMENTS.read_bytes()).hexdigest()
    try:
        stamp = json.loads(stamp_file.read_text())
    except (FileNotFoundError, ValueError):
        stamp = {}
    missing = _missing()
    if stamp.get("hash") == digest and (not missing or time.time() - stamp.get("time", 0) < 86400):
        return  # up to date (or we tried less than a day ago)
    say("Installing/updating Waver's Python packages (first run can take a minute)...")
    all_ok = True
    for line in REQUIREMENTS.read_text().splitlines():
        req = line.split("#", 1)[0].strip()
        if not req:
            continue
        r = subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "-q", req],
                           capture_output=True, text=True, **no_window())
        if r.returncode != 0:
            all_ok = False
            log.warning("pip install %s failed: %s", req, r.stderr[-500:])
            say(f"  couldn't install {req} (the app will still run without it)")
    stamp_file.write_text(json.dumps({"hash": digest, "time": time.time(), "ok": all_ok}))
