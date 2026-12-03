"""User settings, saved to %APPDATA%\\Clipper\\settings.json."""

import copy
import json
import logging
import os
import threading
from pathlib import Path

from .util import data_dir

log = logging.getLogger("settings")

QUALITY_MBPS = {"low": 8, "medium": 15, "high": 25, "ultra": 45}
CLIP_LENGTHS = [15, 30, 60, 120, 300]
FPS_CHOICES = [30, 60, 120, 144]
RESOLUTIONS = ["native", "1440", "1080", "720"]
ENCODER_CHOICES = ["auto", "nvenc", "amf", "qsv", "x264"]

DEFAULTS = {
    "hotkey": "F9",
    "clip_seconds": 30,
    "fps": 60,
    "quality": "high",
    "resolution": "native",
    "encoder": "auto",
    "screens": [0],
    "windows": [],             # [{"exe": "RobloxPlayerBeta.exe", "title": "Roblox"}]
    "audio_game": True,        # everything you hear except Discord
    "audio_discord": True,
    "audio_mic": True,
    "mic_device": "",          # "" = Windows default mic
    "audio_apps": [],          # extra per-app tracks [{"exe": "Spotify.exe", "name": "Spotify"}]
    "clips_dir": str(Path.home() / "Videos" / "Clipper"),
    "clip_sound": True,
    "record_on_start": True,
    "start_with_windows": False,
    "auto_update": True,
}

# Changing any of these restarts the recorder.
CAPTURE_KEYS = {"clip_seconds", "fps", "quality", "resolution", "encoder", "screens", "windows",
                "audio_game", "audio_discord", "audio_mic", "mic_device", "audio_apps"}


def _clean(key, value):
    default = DEFAULTS[key]
    if key == "clip_seconds":
        return min(max(int(value), 5), 600)
    if key == "fps":
        return int(value) if int(value) in FPS_CHOICES else 60
    if key == "quality":
        return value if value in QUALITY_MBPS else "high"
    if key == "resolution":
        return str(value) if str(value) in RESOLUTIONS else "native"
    if key == "encoder":
        return value if value in ENCODER_CHOICES else "auto"
    if key == "screens":
        return sorted({int(x) for x in value})[:8]
    if key == "windows":
        return [{"exe": str(w["exe"]), "title": str(w.get("title", ""))} for w in value][:6]
    if key == "audio_apps":
        return [{"exe": str(a["exe"]), "name": str(a.get("name") or a["exe"])} for a in value][:6]
    if key == "hotkey":
        return str(value).strip() or default
    if isinstance(default, bool):
        return bool(value)
    if isinstance(default, str):
        return str(value)
    return value


class Settings:
    def __init__(self, path: Path = None):
        self.path = path or data_dir() / "settings.json"
        self._lock = threading.Lock()
        self._data = copy.deepcopy(DEFAULTS)
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            for key, value in saved.items():
                if key in DEFAULTS:
                    try:
                        self._data[key] = _clean(key, value)
                    except Exception:
                        log.warning("ignoring bad setting %s=%r", key, value)
        except FileNotFoundError:
            pass
        except Exception:
            log.exception("couldn't read settings, using defaults")

    def __getitem__(self, key):
        with self._lock:
            return copy.deepcopy(self._data[key])

    def as_dict(self):
        with self._lock:
            return copy.deepcopy(self._data)

    def update(self, patch: dict) -> set:
        """Apply a partial update. Returns the keys whose value changed."""
        changed = set()
        with self._lock:
            for key, value in patch.items():
                if key not in DEFAULTS:
                    continue
                value = _clean(key, value)
                if self._data[key] != value:
                    self._data[key] = value
                    changed.add(key)
            if changed:
                self._save()
        return changed

    def _save(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)
