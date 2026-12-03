"""Waver. Version info comes from _build.json when this is an installed build (written by the release workflow)."""

import json as _json
import sys as _sys
from pathlib import Path as _Path

APP_NAME = "Waver"
VERSION = "2.1.0"
BUILD = 0           # release build number (0 = running from source)
COMMIT = ""
GITHUB_REPO = "b-neless/clipper"
GITHUB_BRANCH = "main"

_build = _Path(getattr(_sys, "_MEIPASS", _Path(__file__).resolve().parent.parent)) / "app" / "_build.json"
try:
    _info = _json.loads(_build.read_text(encoding="utf-8-sig"))
    VERSION, BUILD, COMMIT = _info.get("version", VERSION), int(_info.get("build", 0)), _info.get("commit", "")
    GITHUB_REPO = _info.get("repo", GITHUB_REPO)
except (OSError, ValueError):
    pass
