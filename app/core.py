"""The app: ties the recorder, library, editor, hotkey and updater together, and the API the UI calls."""

import json
import logging
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from . import audio, ffmpeg_tools, updater, win32
from .editor import Exporter
from .library import Library
from .recorder import Recorder
from .settings import CAPTURE_KEYS, CLIP_LENGTHS, FPS_CHOICES, QUALITY_MBPS, RESOLUTIONS, Settings
from .util import APP_DIR, IS_WIN, data_dir, no_window

log = logging.getLogger("app")


class App:
    def __init__(self):
        self.settings = Settings()
        self.server = None
        self.window = None          # set by main.py (has .close(), .focus(), .pick_folder())
        self.exit_code = 0
        self.quit_event = threading.Event()
        self.booted = False
        self.setup_message = "Starting up..."
        self.ff = ffmpeg_tools.FFmpeg()
        self.library = Library(self.settings["clips_dir"], self.ff, on_change=lambda: self.emit("library", None))
        self.recorder = Recorder(self)
        self.exporter = Exporter(self)
        self.hotkey = win32.Hotkey(self._on_hotkey)
        self.hotkey_error = None
        self.update = {"available": False, "current": updater.installed().get("sha", "")[:7] or "unknown",
                       "repo": updater.GITHUB_REPO, "dev": updater.is_dev_checkout()}
        self.screens = []
        self.live_dir = Path(tempfile.gettempdir()) / "clipper_live"
        self.live_dir.mkdir(exist_ok=True)
        self._live_lock = threading.Lock()
        self.api = Api(self)

    # ----------------------------------------------------------- lifecycle
    def boot(self):
        """Slow start-up work, done after the window is already showing."""
        try:
            self.hotkey_error = self.hotkey.set(self.settings["hotkey"])
            if self.ff.ok:
                self.setup_message = "Finding the best video encoder for your PC..."
                self.emit("state", None)
                cache_file = data_dir() / "encoders.json"
                try:
                    cache = json.loads(cache_file.read_text())
                except (FileNotFoundError, ValueError):
                    cache = None
                working = self.ff.detect_encoders(cache)
                cache_file.write_text(json.dumps({"ffmpeg": self.ff.path, "version": self.ff.version,
                                                  "working": working}))
                self.setup_message = "Looking for screens..."
                self.list_screens(refresh=True)
                valid = [s["index"] for s in self.screens]
                kept = [i for i in self.settings["screens"] if i in valid]
                if valid and kept != self.settings["screens"] and not self.settings["windows"]:
                    self.settings.update({"screens": kept or [valid[0]]})
                if self.settings["record_on_start"]:
                    self.recorder.start()
        except Exception:
            log.exception("boot")
        finally:
            self.booted = True
            self.setup_message = ""
            self.emit("state", None)
        threading.Thread(target=self._ticker, daemon=True).start()
        threading.Thread(target=self._update_checker, daemon=True).start()

    def _ticker(self):
        while not self.quit_event.wait(1.0):
            if self.server and self.server.has_clients():
                self.emit("status", self.recorder.status())

    def _update_checker(self):
        time.sleep(20)
        while True:
            if self.settings["auto_update"]:
                self.check_update()
            if self.quit_event.wait(30 * 60):
                return

    def check_update(self):
        self.update = updater.check()
        if self.update.get("available"):
            self.emit("update", self.update)
        return self.update

    def request_exit(self, code=0):
        self.exit_code = code
        self.quit_event.set()
        if self.window:
            self.window.close()

    def shutdown(self):
        self.quit_event.set()
        try:
            self.recorder.stop()
        except Exception:
            log.exception("stopping recorder")

    def emit(self, event, data):
        if self.server:
            self.server.broadcast(event, data)

    def _on_hotkey(self):
        threading.Thread(target=self.recorder.save_clip, daemon=True).start()

    # ------------------------------------------------------------ capture info
    def list_screens(self, refresh=False):
        if self.screens and not refresh:
            return self.screens
        screens = []
        if not self.ff.ok:
            return screens
        for i in range(8):
            out = self.live_dir / f"screen{i}.jpg"
            if IS_WIN:
                src, hw = ffmpeg_tools.screen_source(i, 10), True
            else:
                if i >= 2:
                    break
                src, hw = f"testsrc2=size=1920x1080:rate=10" if i == 0 else "smptebars=size=2560x1440:rate=10", False
            size = self.ff.grab_frame(src, out, hw=hw)
            if not size:
                break
            screens.append({"index": i, "label": f"Screen {i + 1}", "width": size[0], "height": size[1]})
        self.screens = screens
        return screens

    def live_preview(self, kind, key):
        """A fresh still of a screen or window for the capture page (cached for 2 seconds)."""
        out = self.live_dir / f"{kind}{key}.jpg"
        with self._live_lock:
            if out.exists() and time.time() - out.stat().st_mtime < 2:
                return out
            if not self.ff.ok:
                return None
            if kind == "screen":
                src, hw = (ffmpeg_tools.screen_source(key, 10), True) if IS_WIN else \
                    ("testsrc2=size=1920x1080:rate=10" if key == 0 else "smptebars=size=2560x1440:rate=10", False)
            else:
                if not IS_WIN:
                    src, hw = "smptehdbars=size=1280x720:rate=10", False
                elif self.ff.has_gfxcapture:
                    src, hw = f"gfxcapture=hwnd={key}:max_framerate=10:width=-2:height=-2", True
                else:
                    return None
            return out if self.ff.grab_frame(src, out, hw=hw) else (out if out.exists() else None)

    def list_windows(self):
        if not IS_WIN:
            return [{"hwnd": 101, "title": "Roblox", "exe": "RobloxPlayerBeta.exe", "width": 1600, "height": 900,
                     "minimized": False},
                    {"hwnd": 102, "title": "YouTube - Google Chrome", "exe": "chrome.exe", "width": 1920,
                     "height": 1040, "minimized": False},
                    {"hwnd": 103, "title": "Discord", "exe": "Discord.exe", "width": 1280, "height": 720,
                     "minimized": False}]
        return win32.list_windows()

    def install_ffmpeg(self):
        if not IS_WIN:
            raise ValueError("Install FFmpeg with your package manager")

        def work():
            self.setup_message = "Installing FFmpeg (this takes a minute or two)..."
            self.emit("state", None)
            verb = "upgrade" if self.ff.ok else "install"
            r = subprocess.run(["winget", verb, "--id", "Gyan.FFmpeg", "-e", "--silent",
                                "--accept-source-agreements", "--accept-package-agreements"],
                               capture_output=True, text=True, **no_window())
            log.info("winget %s: %s %s", verb, r.returncode, r.stdout[-500:])
            self.recorder.stop()
            self.ff = ffmpeg_tools.FFmpeg()
            self.library.ff = self.ff
            self.recorder.ff = self.ff
            (data_dir() / "encoders.json").unlink(missing_ok=True)
            self.booted = False
            self.boot()
            if not self.ff.ok:
                self.setup_message = ""
                self.emit("toast", {"kind": "error", "text": "FFmpeg install didn't work. Try: winget install Gyan.FFmpeg"})

        threading.Thread(target=work, daemon=True).start()


def _pythonw():
    exe = Path(sys.executable)
    w = exe.with_name("pythonw.exe")
    return str(w if w.exists() else exe)


class Api:
    """Everything the UI can ask for. Called as POST /api/<name> with JSON arguments."""

    def __init__(self, app):
        self.app = app

    def call(self, name, args):
        if name.startswith("_") or not hasattr(self, name):
            raise KeyError(f"Unknown API '{name}'")
        return getattr(self, name)(**(args or {}))

    # ------------------------------------------------------------- state
    def state(self):
        a = self.app
        return {
            "settings": a.settings.as_dict(),
            "status": a.recorder.status(),
            "ffmpeg": a.ff.info(),
            "booted": a.booted,
            "setup_message": a.setup_message,
            "hotkey_error": a.hotkey_error,
            "screens": a.screens,
            "update": a.update,
            "platform": "windows" if IS_WIN else "preview",
            "per_app_audio": audio.process_loopback_supported() or not IS_WIN,
            "choices": {"clip_lengths": CLIP_LENGTHS, "fps": FPS_CHOICES, "resolutions": RESOLUTIONS,
                        "quality": QUALITY_MBPS},
        }

    def save_settings(self, patch):
        a = self.app
        old_hotkey = a.settings["hotkey"]
        changed = a.settings.update(patch)
        if "hotkey" in changed:
            err = a.hotkey.set(a.settings["hotkey"])
            if err:
                a.settings.update({"hotkey": old_hotkey})
                a.hotkey.set(old_hotkey)
                raise ValueError(err)
            a.hotkey_error = None
        if "clips_dir" in changed:
            Path(a.settings["clips_dir"]).mkdir(parents=True, exist_ok=True)
            a.library.set_root(a.settings["clips_dir"])
            a.emit("library", None)
        if "start_with_windows" in changed:
            win32.set_start_with_windows(a.settings["start_with_windows"],
                                         f'"{_pythonw()}" "{APP_DIR / "clipper.py"}" --minimized')
        if changed & CAPTURE_KEYS and a.booted:
            threading.Thread(target=a.recorder.restart, daemon=True).start()
        return self.state()

    # ----------------------------------------------------------- capture
    def screens(self, refresh=False):
        return self.app.list_screens(refresh)

    def windows(self):
        return self.app.list_windows()

    def microphones(self):
        return audio.list_microphones() if IS_WIN else ["Default mic (preview)", "USB Headset Mic (preview)"]

    def running_apps(self):
        seen, out = set(), []
        for w in self.app.list_windows():
            exe = w["exe"]
            if exe.lower() in seen or exe.lower() in {e.lower() for e in audio.DISCORD_EXES}:
                continue
            seen.add(exe.lower())
            from .recorder import app_label
            out.append({"exe": exe, "name": app_label(w["title"], exe)})
        return out

    def set_recording(self, on):
        if on:
            threading.Thread(target=self.app.recorder.start, daemon=True).start()
        else:
            threading.Thread(target=self.app.recorder.stop, daemon=True).start()
        return True

    def clip_now(self):
        return self.app.recorder.save_clip()

    def status(self):
        return self.app.recorder.status()

    # ----------------------------------------------------------- library
    def library(self):
        return self.app.library.list()

    def rename(self, id, title):
        return self.app.library.rename(id, title)

    def favorite(self, id, value):
        return self.app.library.set_favorite(id, value)

    def delete(self, id):
        self.app.library.delete(id)
        return True

    def show_in_folder(self, id=None):
        win32.show_in_folder(self.app.library.path(id) if id else self.app.settings["clips_dir"])
        return True

    def open_clip(self, id):
        win32.open_file(self.app.library.path(id))
        return True

    def rescan(self):
        self.app.library.scan()
        return self.app.library.list()

    # ------------------------------------------------------------ editor
    def editor_load(self, id):
        return self.app.library.editor_assets(id)

    def export(self, project):
        return self.app.exporter.start(project)

    def export_cancel(self, job_id):
        self.app.exporter.cancel(job_id)
        return True

    # ------------------------------------------------------------- other
    def pick_folder(self):
        return self.app.window.pick_folder() if self.app.window else None

    def install_ffmpeg(self):
        self.app.install_ffmpeg()
        return True

    def check_update(self):
        return self.app.check_update()

    def restart(self):
        threading.Timer(0.3, self.app.request_exit, args=(3,)).start()
        return True

    def focus(self):
        if self.app.window:
            self.app.window.focus()
        return True

    def quit(self):
        threading.Timer(0.3, self.app.request_exit, args=(0,)).start()
        return True
