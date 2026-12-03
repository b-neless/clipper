"""Clipper - start here:   python clipper.py

Checks GitHub for updates, installs missing Python packages, then opens the app.
If the app asks to restart (e.g. "Restart to update"), it's started again here.
"""

import subprocess
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(APP_DIR))
RESTART_CODE = 3


def supervise():
    if sys.version_info < (3, 10):
        sys.exit("Clipper needs Python 3.10 or newer - get it from python.org")
    from app import bootstrap, updater

    updater.startup_update()
    bootstrap.ensure_packages()
    while True:
        args = [a for a in sys.argv[1:] if a != "--app"]
        proc = subprocess.Popen([sys.executable, str(APP_DIR / "clipper.py"), "--app", *args], cwd=APP_DIR)
        while True:
            try:
                code = proc.wait()
                break
            except KeyboardInterrupt:
                continue  # the app got Ctrl+C too and is closing itself
        if code != RESTART_CODE:
            return code
        updater.startup_update()
        bootstrap.ensure_packages()


if __name__ == "__main__":
    if "--app" in sys.argv:
        from app.main import run
        sys.exit(run())
    sys.exit(supervise())
