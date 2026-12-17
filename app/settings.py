"""User settings, saved to %APPDATA%\\Waver\\settings.json.

Flat keys for capture/app settings, plus a few nested groups (hotkeys, sounds, ui, cleanup).
Every value is cleaned on load and on save, so a bad file can never crash the app.
"""

import copy
import json
import logging
import os
import threading
from pathlib import Path

from .util import data_dir

log = logging.getLogger("settings")

QUALITY_MBPS = {"low": 8, "medium": 15, "high": 25, "ultra": 45}
CLIP_LENGTHS = [5, 10, 15, 30, 45, 60, 120, 180, 300, 600]
FPS_CHOICES = [24, 30, 48, 60, 90, 120, 144]
RESOLUTIONS = ["native", "2160", "1440", "1080", "720", "480", "360"]
ENCODER_CHOICES = ["auto", "nvenc", "amf", "qsv", "x264"]
CODECS = ["h264", "hevc", "av1"]
THEMES = ["tide", "obsidian", "midnight", "amoled", "nebula", "ocean", "rose", "emerald", "mono", "crt", "glacier", "arctic", "contrast"]
SOUND_PACKS = ["waver", "soft", "retro", "minimal"]
HOTKEY_ACTIONS = {
    "clip": "Save clip",
    "clip_long": "Save long clip",
    "screenshot": "Screenshot",
    "bookmark": "Bookmark",
    "record": "Start / stop recording",
}

DEFAULTS = {
    "hotkeys": {"clip": "F8", "clip_long": "shift+F8", "screenshot": "F7", "bookmark": "ctrl+F8", "record": "ctrl+shift+F8"},
    "clip_seconds": 30,
    "clip_long_seconds": 120,
    "post_roll": 0,             # seconds kept recording after the hotkey before saving
    "clip_fill": True,          # less buffered than the clip length? keep recording until the clip is full length
    "fps": 60,
    "quality": "high",
    "bitrate": 0,               # Mbps; 0 = use the quality preset
    "resolution": "native",
    "encoder": "auto",
    "codec": "h264",
    "screens": [0],
    "clip_every_screen": True,  # clips record every monitor (Screen 1, Screen 2, ...); off = only the monitors in "screens"
    "record_picks": None,       # what the last recording recorded (screens/app windows picked when pressing Record); None = everything
    "windows": [],              # [{"exe": "RobloxPlayerBeta.exe", "title": "Roblox"}]
    "audio_game": True,         # everything you hear except Discord
    "audio_discord": True,
    "audio_mic": True,
    "mic_device": "",           # "" = Windows default mic
    "audio_apps": [],           # extra per-app tracks [{"exe": "Spotify.exe", "name": "Spotify"}]
    "record_mode": "manual",    # "manual" or "sessions" (record whole game sessions automatically)
    "record_include_buffer": True,  # a recording starts with the lead-up (the seconds already captured before you pressed record)
    "games": [],                # extra games [{"exe": "...", "name": "..."}]
    "ignored_exes": [],         # never treat these as games
    "clips_dir": str(Path.home() / "Videos" / "Waver"),
    "screenshot_format": "png",
    "cleanup": {"enabled": False, "max_gb": 100, "max_age_days": 0},
    "trash_days": 30,
    "discord_limit_mb": 10,
    "auto_share": {"enabled": False,        # send the last couple of minutes to a Discord webhook on a timer
                   "webhook": "",            # Discord webhook URL (kept only in this file, on this PC)
                   "interval_seconds": 120,  # how often to send a clip
                   "seconds": 120,           # how much of the buffer each clip holds
                   "limit_mb": 10,           # keep each upload under this (Discord's limit; 0 = use discord_limit_mb)
                   "only_while_gaming": True, # only send while a game is detected
                   "username": "Waver"},     # name the webhook message is posted under ("" = the webhook's own)
    "start_with_windows": True,   # opens quietly in the tray at sign-in
    "close_to_tray": True,
    "auto_update": True,
    "sounds": {"enabled": True, "pack": "waver", "volume": 0.6, "clip_sound": "ocean-sonar-sweep",
               "events": {"clip": True, "screenshot": True, "bookmark": True, "record": True, "export": True, "error": True}},
    "pulse": {"enabled": True, "position": "top-right",  # the clip card over games
              "style": "card",          # "card", "minimal" or "sound" (no card, just the clip sound)
              "duration": 2.5,          # seconds the "Clip saved" card stays up
              "monitor": "game",        # "game" (the screen the game is on), "primary", or "1", "2"... (screen number)
              "size": "normal",         # "small", "normal", "large"
              "animation": "slide",     # "slide", "fade", "none"
              "show_saving": True, "show_duration": True, "show_thumb": True, "storage_warning": True,
              "streamer": False,        # no game name or thumbnail on the card
              "suppress_fullscreen": False},  # no card while any app is full screen (exclusive full screen never gets one)
    "window": {"x": None, "y": None, "w": 1480, "h": 920, "maximized": False},  # remembered between launches
    "custom_titlebar": False,   # Waver Labs: frameless window with Waver's own window buttons
    "update_channel": "stable",
    "smart_setup": {},          # last hardware check + the settings it recommended
    "settings_version": 4,
    "ui": {"theme": "tide", "accent": "", "density": "comfortable", "radius": 8, "motion": "full",
           "font_scale": 100, "card_size": "m", "page_size": 48, "library_view": "grid", "sort": "newest",
           "group_by_date": True, "onboarded": False, "sidebar_collapsed": False,
           "export_presets": [], "export_folder": "", "fx_presets": [], "text_presets": []},
}

# Changing any of these restarts the recorder.
# Settings that need capture restarted. Clip lengths aren't here: the buffer grows to fit without losing anything.
CAPTURE_KEYS = {"fps", "quality", "bitrate", "resolution", "encoder", "codec",
                "screens", "clip_every_screen", "windows", "audio_game", "audio_discord", "audio_mic", "mic_device", "audio_apps"}


def _merge(default, value):
    """Merge a nested dict from disk/UI into its default, keeping only known keys and matching types."""
    out = copy.deepcopy(default)
    if not isinstance(value, dict):
        return out
    for k, v in value.items():
        if k not in default:
            continue
        d = default[k]
        if isinstance(d, dict):
            out[k] = _merge(d, v)
        elif isinstance(d, bool):
            out[k] = bool(v)
        elif isinstance(d, (int, float)) and not isinstance(d, bool):
            try:
                out[k] = type(d)(v)
            except (TypeError, ValueError):
                pass
        elif isinstance(d, str):
            out[k] = str(v)
        elif isinstance(d, list) and isinstance(v, list):
            out[k] = v
    return out


def _clean(key, value):
    default = DEFAULTS[key]
    if key in ("clip_seconds", "clip_long_seconds"):
        return min(max(int(value), 5), 1800)
    if key == "post_roll":
        return min(max(int(value), 0), 30)
    if key == "fps":
        return int(value) if int(value) in FPS_CHOICES else 60
    if key == "quality":
        return value if value in QUALITY_MBPS else "high"
    if key == "bitrate":
        return min(max(int(value), 0), 200)
    if key == "resolution":
        return str(value) if str(value) in RESOLUTIONS else "native"
    if key == "encoder":
        return value if value in ENCODER_CHOICES else "auto"
    if key == "codec":
        return value if value in CODECS else "h264"
    if key == "screens":
        return sorted({int(x) for x in value})[:8]
    if key == "windows":
        return [{"exe": str(w["exe"]), "title": str(w.get("title", ""))} for w in value][:6]
    if key == "record_picks":
        out = []
        for p in value or []:
            if p.get("kind") == "screen":
                out.append({"kind": "screen", "index": int(p["index"])})
            elif p.get("kind") == "window" and p.get("exe"):
                out.append({"kind": "window", "exe": str(p["exe"]), "title": str(p.get("title", ""))})
        return out[:8] or None
    if key in ("audio_apps", "games"):
        return [{"exe": str(a["exe"]), "name": str(a.get("name") or a["exe"])} for a in value][:50]
    if key == "ignored_exes":
        return [str(x) for x in value][:200]
    if key == "record_mode":
        return value if value in ("manual", "sessions") else "manual"
    if key == "screenshot_format":
        return value if value in ("png", "jpg") else "png"
    if key == "window":
        out = {k: int(value[k]) if isinstance(value.get(k), (int, float)) else None for k in ("x", "y", "w", "h")}
        out["w"], out["h"] = max(out["w"] or 1480, 900), max(out["h"] or 920, 600)
        out["maximized"] = bool(value.get("maximized"))
        return out
    if key == "smart_setup":
        return value if isinstance(value, dict) else {}
    if key == "update_channel":
        return value if value in ("stable", "beta") else "stable"
    if key in ("trash_days", "discord_limit_mb"):
        return min(max(int(value), 1), 10000)
    if key == "auto_share":
        merged = _merge(default, value)
        merged["interval_seconds"] = min(max(int(merged["interval_seconds"]), 30), 3600)
        merged["seconds"] = min(max(int(merged["seconds"]), 5), 600)
        merged["limit_mb"] = min(max(int(merged["limit_mb"]), 0), 10000)
        merged["webhook"] = str(merged.get("webhook") or "").strip()
        merged["username"] = str(merged.get("username") or "")[:80]
        return merged
    if key == "hotkeys":
        merged = _merge(default, value)
        return {k: v.strip() for k, v in merged.items()}
    if isinstance(default, dict):
        merged = _merge(default, value)
        if key == "ui":
            merged["theme"] = merged["theme"] if merged["theme"] in THEMES else "tide"
            merged["radius"] = min(max(int(merged["radius"]), 0), 16)
            merged["font_scale"] = min(max(int(merged["font_scale"]), 85), 130)
            merged["page_size"] = min(max(int(merged["page_size"]), 12), 200)
        if key == "sounds":
            merged["pack"] = merged["pack"] if merged["pack"] in SOUND_PACKS else "waver"
            from .clip_sounds import BY_ID
            merged["clip_sound"] = merged.get("clip_sound") if merged.get("clip_sound") in BY_ID else ""
            merged["volume"] = min(max(float(merged["volume"]), 0.0), 1.0)
        return merged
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
            if "hotkey" in saved and "hotkeys" not in saved:  # Clipper 1.x had a single hotkey
                saved["hotkeys"] = dict(DEFAULTS["hotkeys"], clip=saved["hotkey"])
            if saved.get("settings_version", 1) < 2:  # Waver 2.0 -> Midnight Tide becomes the default look
                if saved.get("ui", {}).get("theme") in (None, "obsidian"):
                    saved.setdefault("ui", {})["theme"] = "tide"
                saved["settings_version"] = 2
            if saved.get("settings_version", 1) < 3:  # Waver 2.2 -> start with Windows (in the tray) by default
                saved["start_with_windows"] = True
                saved["settings_version"] = 3
            if saved.get("settings_version", 1) < 4:  # Waver 2.2 -> clip card on, Sonar Sweep as the clip sound
                saved.setdefault("pulse", {})["enabled"] = True
                snd = saved.setdefault("sounds", {})
                if snd.get("clip_sound") in (None, "", "tide"):
                    snd["clip_sound"] = "ocean-sonar-sweep"
                saved["settings_version"] = 4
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
        """Apply a partial update (nested groups merge). Returns the keys whose value changed."""
        changed = set()
        with self._lock:
            for key, value in patch.items():
                if key not in DEFAULTS:
                    continue
                if isinstance(DEFAULTS[key], dict) and isinstance(value, dict):
                    value = {**self._data[key], **value}
                    for sub, sv in list(value.items()):
                        if isinstance(DEFAULTS[key].get(sub), dict) and isinstance(sv, dict):
                            value[sub] = {**self._data[key].get(sub, {}), **sv}
                value = _clean(key, value)
                if self._data[key] != value:
                    self._data[key] = value
                    changed.add(key)
            if changed:
                self._save()
        return changed

    def reset(self, keys):
        with self._lock:
            for key in keys:
                if key in DEFAULTS:
                    self._data[key] = copy.deepcopy(DEFAULTS[key])
            self._save()

    def _save(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)
