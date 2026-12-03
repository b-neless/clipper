"""The app: ties capture, library, editor, hotkeys, games, sounds and updates together,
and exposes everything the UI can do as a JSON API (POST /api/<name>)."""

import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from datetime import datetime
from pathlib import Path

from . import APP_NAME, VERSION, audio, ffmpeg_tools, updater, win32
from .assets import Assets
from .editor import Exporter
from .games import GameDetector
from .library import Library
from .recorder import Recorder
from .settings import (CAPTURE_KEYS, CLIP_LENGTHS, CODECS, FPS_CHOICES, HOTKEY_ACTIONS, QUALITY_MBPS, RESOLUTIONS,
                       SOUND_PACKS, THEMES, Settings)
from .sounds import EVENTS, Sounds
from .util import APP_DIR, IS_WIN, data_dir, no_window

log = logging.getLogger("app")

try:
    import psutil
except ImportError:
    psutil = None


class App:
    def __init__(self):
        self.settings = Settings()
        self.server = None
        self.window = None          # set by main.py (close/focus/hide/show/pick_folder/pick_files)
        self.exit_code = 0
        self.quit_event = threading.Event()
        self.booted = False
        self.setup_message = "Starting up..."
        self.ff = ffmpeg_tools.FFmpeg()
        self.sounds = Sounds(self.settings)
        self.assets = Assets()
        self.library = Library(self.settings["clips_dir"], self.ff, on_change=lambda: self.emit("library", None))
        self.games = GameDetector(self.settings, self._game_changed)
        self.recorder = Recorder(self)
        self.exporter = Exporter(self)
        self.hotkeys = win32.Hotkeys(self._on_hotkey)
        self.hotkey_errors = {}
        self.notifications = []
        self.update = {"available": False, "current": updater.installed().get("sha", "")[:7] or "unknown",
                       "repo": updater.GITHUB_REPO, "dev": updater.is_dev_checkout()}
        self.screens = []
        self.live_dir = Path(tempfile.gettempdir()) / "waver_live"
        self.live_dir.mkdir(exist_ok=True)
        self._live_lock = threading.Lock()
        self.api = Api(self)
        self.pulse = None           # optional in-game notification window (main.py)

    # ----------------------------------------------------------- lifecycle
    def boot(self):
        """Slow start-up work, done after the window is already showing."""
        try:
            self.hotkey_errors = self.hotkeys.set_all(self.settings["hotkeys"])
            self.library.purge_expired(self.settings["trash_days"])
            if self.ff.ok:
                self.setup_message = "Finding the best video encoder for your PC..."
                self.emit("state", None)
                cache_file = data_dir() / "encoders.json"
                try:
                    cache = json.loads(cache_file.read_text())
                except (FileNotFoundError, ValueError):
                    cache = None
                codecs = {"h264", self.settings["codec"]}
                for codec in codecs:
                    self.ff.detect_encoders(codec, cache)
                cache_file.write_text(json.dumps({"ffmpeg": self.ff.path, "version": self.ff.version,
                                                  "working": self.ff.working}))
                self.setup_message = "Looking for screens..."
                self.list_screens(refresh=True)
                valid = [s["index"] for s in self.screens]
                kept = [i for i in self.settings["screens"] if i in valid]
                if valid and kept != self.settings["screens"] and not self.settings["windows"]:
                    self.settings.update({"screens": kept or [valid[0]]})
                self.setup_message = "Checking for unsaved recordings..."
                self.recorder.recover()
                self.games.run()
                if self.settings["record_on_start"] and self.settings["buffer_mode"] == "always":
                    self.recorder.start()
                self._auto_cleanup()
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
                self.emit("status", self.status())

    def status(self):
        st = self.recorder.status()
        st["game"] = self.games.current
        st["buffer_mode"] = self.settings["buffer_mode"]
        st["exports_running"] = sum(1 for j in self.exporter.jobs.values() if j["state"] in ("queued", "running"))
        return st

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
        self.games.stop()
        try:
            self.recorder.stop()
        except Exception:
            log.exception("stopping recorder")

    def emit(self, event, data):
        if self.server:
            self.server.broadcast(event, data)
        if self.pulse and event in ("clip_saved", "screenshot", "bookmark", "saving", "notify", "status"):
            try:
                self.pulse(event, data)
            except Exception:
                pass

    def notify(self, kind, title, text=""):
        item = {"kind": kind, "title": title, "text": text, "time": time.time()}
        self.notifications = (self.notifications + [item])[-50:]
        self.emit("notify", item)

    # ------------------------------------------------------------- triggers
    def _on_hotkey(self, action):
        target = {"clip": lambda: self.recorder.save_clip("clip"),
                  "clip_long": lambda: self.recorder.save_clip("clip_long"),
                  "screenshot": self.recorder.screenshot,
                  "bookmark": self.recorder.add_bookmark,
                  "record": self.toggle_recording}.get(action)
        if target:
            threading.Thread(target=target, daemon=True).start()

    def toggle_recording(self):
        if self.recorder.recording:
            self.recorder.stop_recording()
        else:
            if not self.recorder.running:
                self.recorder.start()
                time.sleep(2)
            self.recorder.start_recording("manual")

    def _game_changed(self, old, new):
        log.info("game: %s -> %s", old and old["name"], new and new["name"])
        if new and self.settings["buffer_mode"] == "games" and not self.recorder.running:
            self.recorder.start()
        if new and self.settings["record_mode"] == "sessions":
            def later():
                time.sleep(4)  # give the buffer a moment to start
                if self.games.current and not self.recorder.recording:
                    self.recorder.start_recording("session", game=new["name"])
            threading.Thread(target=later, daemon=True).start()
        if not new and old:
            if self.recorder.recording and self.recorder.recording.reason == "session":
                self.recorder.stop_recording()
            if self.settings["buffer_mode"] == "games" and not self.recorder.recording:
                self.recorder.stop()
        self.emit("status", self.status())

    def _auto_cleanup(self):
        c = self.settings["cleanup"]
        if not c["enabled"]:
            return
        plan = self.library.cleanup_plan(c["max_gb"], c["max_age_days"])
        if plan["items"]:
            self.library.delete([i["id"] for i in plan["items"]])
            gb = plan["bytes"] / 1024 ** 3
            self.notify("info", f"Moved {len(plan['items'])} old clips to Recently Deleted",
                        f"Freed {gb:.1f} GB under your storage rules. Favourites and folders were left alone.")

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
                src, hw = ("testsrc2=size=1920x1080:rate=10" if i == 0 else "smptebars=size=2560x1440:rate=10"), False
            size = self.ff.grab_frame(src, out, hw=hw)
            if not size:
                break
            screens.append({"index": i, "label": f"Screen {i + 1}", "width": size[0], "height": size[1]})
        self.screens = screens
        return screens

    def live_preview(self, kind, key):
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
            return [{"hwnd": 101, "title": "Roblox", "exe": "RobloxPlayerBeta.exe", "width": 1600, "height": 900, "minimized": False},
                    {"hwnd": 102, "title": "YouTube - Google Chrome", "exe": "chrome.exe", "width": 1920, "height": 1040, "minimized": False},
                    {"hwnd": 103, "title": "Discord", "exe": "Discord.exe", "width": 1280, "height": 720, "minimized": False}]
        return win32.list_windows()

    def performance(self):
        out = {"available": psutil is not None, "sources": [], "disk": {}}
        for s in self.recorder.status()["sources"]:
            out["sources"].append({"label": s["label"], "state": s["state"], **(s.get("health") or {})})
        try:
            du = shutil.disk_usage(self.settings["clips_dir"])
            out["disk"] = {"total": du.total, "free": du.free}
        except OSError:
            pass
        if psutil:
            # psutil measures CPU between calls on the same Process object, so keep them around
            cache = self.__dict__.setdefault("_perf_procs", {})
            me = cache.get(os.getpid()) or psutil.Process()
            try:
                procs = [me] + me.children(recursive=True)
            except psutil.Error:
                procs = [me]
            live = {}
            cpu = mem = 0.0
            for p in procs:
                p = cache.get(p.pid, p)
                live[p.pid] = p
                try:
                    cpu += p.cpu_percent(interval=None)
                    mem += p.memory_info().rss
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
            self._perf_procs = live
            out.update({"app_cpu": round(cpu / (psutil.cpu_count() or 1), 1), "app_ram": mem,
                        "system_cpu": psutil.cpu_percent(interval=None), "system_ram": psutil.virtual_memory().percent,
                        "processes": len(procs)})
        return out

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
                self.notify("error", "FFmpeg install didn't work", "Try running: winget install Gyan.FFmpeg")

        threading.Thread(target=work, daemon=True).start()

    def diagnostics(self):
        """Zip of logs + settings (no clips) for bug reports, saved to Downloads."""
        dest = Path.home() / "Downloads"
        dest.mkdir(exist_ok=True)
        out = dest / f"Waver diagnostics {datetime.now():%Y-%m-%d %H-%M-%S}.zip"
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for f in data_dir().glob("waver.log*"):
                z.write(f, f.name)
            for name in ("settings.json", "encoders.json"):
                if (data_dir() / name).exists():
                    z.write(data_dir() / name, name)
            for r in self.recorder.runners:
                if (r.dir / "ffmpeg.log").exists():
                    z.write(r.dir / "ffmpeg.log", f"ffmpeg-{r.spec.id}.log")
            z.writestr("system.json", json.dumps({"version": VERSION, "python": sys.version, "ffmpeg": self.ff.info(),
                                                  "windows_build": win32.windows_build(),
                                                  "status": self.recorder.status()}, indent=2, default=str))
        return str(out)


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
            "app": {"name": APP_NAME, "version": VERSION},
            "settings": a.settings.as_dict(),
            "status": a.status(),
            "ffmpeg": a.ff.info(),
            "booted": a.booted,
            "setup_message": a.setup_message,
            "hotkey_errors": a.hotkey_errors,
            "screens": a.screens,
            "update": a.update,
            "platform": "windows" if IS_WIN else "preview",
            "per_app_audio": audio.process_loopback_supported() or not IS_WIN,
            "has_psutil": psutil is not None,
            "notifications": a.notifications[-20:],
            "choices": {"clip_lengths": CLIP_LENGTHS, "fps": FPS_CHOICES, "resolutions": RESOLUTIONS, "quality": QUALITY_MBPS,
                        "codecs": CODECS, "themes": THEMES, "sound_packs": SOUND_PACKS, "sound_events": EVENTS,
                        "hotkey_actions": HOTKEY_ACTIONS},
        }

    def save_settings(self, patch):
        a = self.app
        old = a.settings.as_dict()
        changed = a.settings.update(patch)
        if "hotkeys" in changed:
            errors = a.hotkeys.set_all(a.settings["hotkeys"])
            if errors:
                bad = {k for k in errors if a.settings["hotkeys"].get(k) != old["hotkeys"].get(k)}
                if bad:  # put the keys that failed back to what they were
                    a.settings.update({"hotkeys": {k: old["hotkeys"][k] for k in bad}})
                    a.hotkeys.set_all(a.settings["hotkeys"])
                    a.hotkey_errors = {k: v for k, v in errors.items() if k not in bad}
                    raise ValueError(next(iter(errors[k] for k in bad)))
            a.hotkey_errors = errors
        if "clips_dir" in changed:
            Path(a.settings["clips_dir"]).mkdir(parents=True, exist_ok=True)
            a.library.set_root(a.settings["clips_dir"])
            a.emit("library", None)
        if "start_with_windows" in changed:
            win32.set_start_with_windows(a.settings["start_with_windows"],
                                         f'"{_pythonw()}" "{APP_DIR / "clipper.py"}" --minimized')
        if "codec" in changed and a.ff.ok:
            a.ff.detect_encoders(a.settings["codec"])
        if "sounds" in changed:
            a.sounds.play("clip")
        if "buffer_mode" in changed and a.booted:
            if a.settings["buffer_mode"] == "always" and not a.recorder.running:
                threading.Thread(target=a.recorder.start, daemon=True).start()
        if changed & CAPTURE_KEYS and a.booted:
            threading.Thread(target=a.recorder.restart, daemon=True).start()
        return self.state()

    def reset_settings(self, keys):
        self.app.settings.reset(keys)
        return self.save_settings({})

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
            name, _ = self.app.games.classify({"exe": exe, "title": w["title"]})
            out.append({"exe": exe, "name": name or exe})
        return out

    def set_recording(self, on):
        threading.Thread(target=self.app.recorder.start if on else self.app.recorder.stop, daemon=True).start()
        return True

    def clip_now(self, kind="clip"):
        threading.Thread(target=self.app.recorder.save_clip, args=(kind,), daemon=True).start()
        return True

    def screenshot(self):
        return self.app.recorder.screenshot()

    def bookmark(self):
        return self.app.recorder.add_bookmark()

    def record(self, on):
        if on:
            threading.Thread(target=self.app.toggle_recording if not self.app.recorder.recording else (lambda: None),
                             daemon=True).start()
        else:
            self.app.recorder.stop_recording()
        return True

    def status(self):
        return self.app.status()

    def performance(self):
        return self.app.performance()

    def games(self):
        return {"current": self.app.games.current, "custom": self.app.settings["games"],
                "ignored": self.app.settings["ignored_exes"], "recent": self.running_apps()}

    # ----------------------------------------------------------- library
    def library(self):
        return {"items": self.app.library.list(), "folders": self.app.library.folder_list()}

    def deleted(self):
        return self.app.library.list_deleted()

    def rename(self, id, title):
        return self.app.library.rename(id, title)

    def notes(self, id, text):
        return self.app.library.update(id, notes=str(text)[:5000])

    def favorite(self, ids, value):
        self.app.library.set_favorite(ids, value)
        if value:
            self.app.sounds.play("bookmark")
        return True

    def delete(self, ids):
        return self.app.library.delete(ids)

    def restore(self, ids):
        self.app.library.restore(ids)
        return True

    def purge(self, ids):
        self.app.library.purge(ids)
        return True

    def empty_trash(self):
        self.app.library.purge([e["id"] for e in self.app.library.list_deleted()])
        return True

    def show_in_folder(self, id=None, path=None):
        target = Path(path) if path else self.app.library.path(id) if id else self.app.settings["clips_dir"]
        win32.show_in_folder(target)
        return True

    def open_clip(self, id=None, path=None):
        win32.open_file(Path(path) if path else self.app.library.path(id))
        return True

    def copy_files(self, ids):
        paths = [self.app.library.path(i) for i in ids]
        if not win32.copy_files_to_clipboard(paths):
            raise ValueError("Couldn't copy to the clipboard on this PC")
        return len(paths)

    def rescan(self):
        self.app.library.scan()
        return self.library()

    def import_dialog(self):
        files = self.app.window.pick_files("video") if self.app.window else None
        if not files:
            return []
        return self.app.library.import_files(files)

    def set_thumbnail(self, id, t):
        self.app.library.thumbnail(id, at=float(t))
        return True

    def folder_create(self, name, ids=None):
        f = self.app.library.folder_create(name)
        if ids:
            self.app.library.folder_add(ids, f["id"])
        return f

    def folder_rename(self, id, name):
        self.app.library.folder_rename(id, name)
        return True

    def folder_delete(self, id):
        self.app.library.folder_delete(id)
        return True

    def folder_add(self, ids, folder, add=True):
        self.app.library.folder_add(ids, folder, add)
        return True

    # ------------------------------------------------------------ editor
    def editor_load(self, id):
        return self.app.library.editor_assets(id)

    def project_save(self, id, data):
        self.app.library.project_save(id, data)
        return True

    def projects(self):
        return self.app.library.projects_recent()

    def export(self, project):
        return self.app.exporter.start(project)

    def export_trim(self, id, a, b, title=None):
        return self.app.exporter.fast_trim(id, a, b, title)

    def export_montage(self, ids, opts=None):
        return self.app.exporter.montage(ids, opts or {})

    def export_batch(self, ids, export):
        return self.app.exporter.batch(ids, export)

    def export_cancel(self, job_id):
        self.app.exporter.cancel(job_id)
        return True

    def exports(self):
        return {"jobs": self.app.exporter.list(), "history": list(reversed(self.app.library.exports[-50:]))}

    def assets(self):
        return self.app.assets.list()

    def assets_import(self):
        files = self.app.window.pick_files("asset") if self.app.window else None
        return self.app.assets.import_files(files or [])

    def asset_delete(self, id):
        self.app.assets.delete(id)
        return True

    # ----------------------------------------------------------- storage
    def storage(self):
        return self.app.library.stats(self.app.recorder.buffer_dir)

    def cleanup_plan(self, max_gb=0, max_age_days=0):
        return self.app.library.cleanup_plan(float(max_gb or 0), int(max_age_days or 0))

    def cleanup_apply(self, ids):
        return self.app.library.delete(ids)

    def clear_cache(self):
        self.app.library.clear_cache()
        return True

    # ------------------------------------------------------------- other
    def sound_file(self, event, pack=None):
        path = self.app.sounds.file(event, pack)
        return f"sound/{path.parent.name}/{path.name}" if path.parent.name != "custom" else f"sound/custom/{path.name}"

    def sound_import(self, event):
        files = self.app.window.pick_files("wav") if self.app.window else None
        if not files:
            return False
        dest = data_dir() / "sounds" / "custom"
        dest.mkdir(parents=True, exist_ok=True)
        shutil.copy(files[0], dest / f"{event}.wav")
        return True

    def sound_reset(self, event):
        (data_dir() / "sounds" / "custom" / f"{event}.wav").unlink(missing_ok=True)
        return True

    def diagnostics(self):
        path = self.app.diagnostics()
        win32.show_in_folder(path)
        return path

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

    def hide(self):
        if self.app.window:
            self.app.window.hide()
        return True

    def quit(self):
        threading.Timer(0.3, self.app.request_exit, args=(0,)).start()
        return True

    def dismiss_notifications(self):
        self.app.notifications = []
        return True
