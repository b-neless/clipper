"""Small helpers shared by every part of the app."""

import logging
import logging.handlers
import os
import re
import subprocess
import sys
from pathlib import Path

from . import APP_NAME

IS_WIN = sys.platform == "win32"
FROZEN = bool(getattr(sys, "frozen", False))   # True in the installed Waver.exe, False when run from source
# Where Waver is installed (Waver.exe and the bundled ffmpeg folder), or the source checkout.
APP_DIR = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent.parent
# Read-only files shipped with the app (ui/, brand/). PyInstaller unpacks them next to the exe.
RES_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))


def _config_base() -> Path:
    if IS_WIN:
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")


def data_dir() -> Path:
    """Where settings, logs and caches live (%APPDATA%\\Waver on Windows)."""
    d = _config_base() / APP_NAME
    if not d.exists():
        d.mkdir(parents=True, exist_ok=True)
        old = _config_base() / "Clipper"  # carry settings over from the Clipper days
        for name in ("settings.json", "encoders.json"):
            try:
                if (old / name).exists():
                    (d / name).write_bytes((old / name).read_bytes())
            except OSError:
                pass
    return d


def no_window() -> dict:
    """Keeps FFmpeg & friends from flashing console windows on Windows."""
    return {"creationflags": subprocess.CREATE_NO_WINDOW} if IS_WIN else {}


def run(cmd, timeout=None, **kw):
    return subprocess.run(cmd, capture_output=True, timeout=timeout, **no_window(), **kw)


def safe_name(text: str, fallback: str = "Clip", limit: int = 60) -> str:
    """Turn any text into a file-name-safe label (letters, digits, space . _ -)."""
    text = re.sub(r"[^\w\- .]+", " ", text or "")
    text = re.sub(r"\s+", " ", text).strip(" .")[:limit].strip(" .")
    return text or fallback


def unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    n = 2
    while True:
        candidate = path.with_name(f"{path.stem} {n}{path.suffix}")
        if not candidate.exists():
            return candidate
        n += 1


def setup_logging():
    log = logging.getLogger()
    if log.handlers:
        return
    log.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    fh = logging.handlers.RotatingFileHandler(data_dir() / "waver.log", maxBytes=2_000_000,
                                              backupCount=3, encoding="utf-8")
    fh.setFormatter(fmt)
    log.addHandler(fh)
    if sys.stderr:
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        log.addHandler(sh)
