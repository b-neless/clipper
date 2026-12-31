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

from . import clip_sounds, APP_NAME, BUILD, COMMIT, VERSION, audio, ffmpeg_tools, hardware, selftest, share, updater, win32, transitions
from .assets import Assets
from .editor import Exporter
from .games import GameDetector
from .library import Library
from .recorder import Recorder
from .settings import (CAPTURE_KEYS, CLIP_LENGTHS, CODECS, FPS_CHOICES, HOTKEY_ACTIONS, QUALITY_MBPS, RESOLUTIONS,
                       SOUND_PACKS, THEMES, Settings)
from .sounds import EVENTS, Sounds
from .util import APP_DIR, FROZEN, IS_WIN, data_dir, no_window, safe_name, unique_path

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
        self.sounds.ffmpeg = self.ff.path if self.ff.ok else None
        audio.FFMPEG = self.ff.path if self.ff.ok else None
        self.assets = Assets()
        threading.Thread(target=self.assets.ensure_stickers, name="stickers", daemon=True).start()  # draw the sticker pack early
        self.library = Library(self.settings["clips_dir"], self.ff, on_change=lambda: self.emit("library", None))
        self.games = GameDetector(self.settings, self._game_changed)
        self.recorder = Recorder(self)
        self.exporter = Exporter(self)
        self.share = share.AutoShare(self)   # optional auto-upload of buffer clips to a Discord webhook
        self.hotkeys = win32.Hotkeys(self._on_hotkey)
        self.hotkey_errors = {}
        self.notifications = []
        self.update = {"available": False, "current": updater.installed().get("sha", "")[:7] or "unknown",
                       "repo": updater.GITHUB_REPO, "dev": updater.is_dev_checkout()}
        self.screens = []
        self.live_dir = Path(tempfile.gettempdir()) / "waver_live"
        self.live_dir.mkdir(exist_ok=True)
        self._live_lock = threading.Lock()
        self._screens_lock = threading.Lock()   # one monitor probe at a time (boot and the Record picker can overlap)
        self._screens_at = 0.0                  # when the last probe finished, so a failed probe isn't redone on every call
        self.api = Api(self)
        self.pulse = None           # optional in-game notification window (main.py)
        self.tray = None            # system tray icon, when available (main.py)
        self.meters_until = 0.0     # live levels are sent until then (the UI renews it while a meter shows)
        threading.Thread(target=self._meter_loop, daemon=True, name="meters").start()

    # ----------------------------------------------------------- lifecycle
    def _meter_loop(self):
        """Live audio levels about 30 times a second, only while a meter is on screen (the UI keeps asking)."""
        while True:
            if time.time() < self.meters_until and self.recorder.audio_sources:
                try:
                    self.emit("levels", {a.id: round(a.meter(), 4) for a in list(self.recorder.audio_sources)})
                except Exception:
                    pass
                time.sleep(1 / 30)
            else:
                time.sleep(0.3)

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
                cache_file.write_text(json.dumps({"ffmpeg": self.ff.path, "version": self.ff.version, "method": 3,
                                                  "working": self.ff.working, "gpu_scale": self.ff.gpu_scale}))
                self.setup_message = "Looking for screens..."
                self.list_screens(refresh=True)
                valid = [s["index"] for s in self.screens]
                kept = [i for i in self.settings["screens"] if i in valid]
                if valid and kept != self.settings["screens"] and not self.settings["windows"]:
                    self.settings.update({"screens": kept or [valid[0]]})
                try:
                    self.smart_setup(apply=not self.settings["ui"]["onboarded"])
                except Exception:
                    log.exception("smart setup")
                self.setup_message = "Checking for unsaved recordings..."
                self.recorder.recover()
                self.games.run()
                self.recorder.start()  # capture runs from launch so a clip can always grab the last few minutes
                self._auto_cleanup()
                self.share.apply()
                threading.Thread(target=self._warm_clip_sound, daemon=True).start()
        except Exception:
            log.exception("boot")

    def _warm_clip_sound(self):
        """Render the selected clip sound once, in the background, so the first clip's chime isn't late.

        The clip sound is built with an FFmpeg reverb pass on first use; rendering it here (instead of on the
        playback thread of the first clip) means the first clip plays instantly like the rest."""
        try:
            if self.settings["sounds"]["enabled"]:
                self.sounds.file("clip")
        except Exception:
            log.exception("warming clip sound")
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
        st["exports_running"] = sum(1 for j in self.exporter.jobs.values() if j["state"] in ("queued", "running"))
        return st

    def _update_checker(self):
        if FROZEN:
            updater.clear_installed()
        time.sleep(20)
        n = 0
        while True:
            if self.settings["auto_update"]:
                if n % 30 == 0:
                    self.check_update(download=True)
                self._install_while_idle()
            n += 1
            if self.quit_event.wait(60):
                return

    def _install_while_idle(self):
        """Waver lives in the tray, so a downloaded update could wait forever for the next start. Install it when
        nothing can be lost: window in the tray, not recording or saving, and nobody has touched the PC for 10 minutes.
        Waver reopens in the tray by itself (the installer's /RELAUNCH=2)."""
        if not (FROZEN and IS_WIN) or getattr(self, "_updating", False):
            return False
        if not getattr(self.window, "resting", False) or self.recorder.recording or self.recorder.filling:
            return False
        if win32.idle_seconds() < 600 or time.time() - getattr(self.recorder, "last_save_at", 0) < 300:
            return False
        info = updater.pending()
        if not info or info.get("attempts", 0) >= 2:
            return False
        try:
            self._updating = True
            log.info("installing %s while idle in the tray", info.get("version"))
            updater.launch_installer(info, to_tray=True)
            time.sleep(0.4)
            self.request_exit(0)
            return True
        except Exception as e:
            self._updating = False
            log.warning("couldn't install the update while idle: %s", e)
            return False

    def check_update(self, download=False):
        self.update = updater.check()
        if FROZEN and download and self.update.get("available") and not self.update.get("ready"):
            try:  # fetch it in the background so "Restart to update" is instant
                updater.download_release()
                self.update = updater.check()
            except Exception as e:
                log.warning("update download failed: %s", e)
        if self.update.get("available"):
            self.emit("update", self.update)
        return self.update

    def apply_update(self):
        """Download (if needed) and install the newest version: Waver closes, the installer runs silently and
        reopens Waver. Runs in the background and reports progress with "update_progress" events."""
        if not FROZEN:
            self.request_exit(3)
            return "restarting"
        if self.recorder.recording:
            raise ValueError("Finish your recording first. Waver installs updates between recordings.")
        if self.recorder.filling:
            raise ValueError("A clip is still recording its last seconds. Update once it's saved.")
        if getattr(self, "_updating", False):
            return "busy"
        self._updating = True

        def progress(done, total):
            now = time.time()
            if now - progress.last > 0.25 or done >= total:
                progress.last = now
                self.emit("update_progress", {"stage": "download", "done": done, "total": total})
        progress.last = 0.0

        def work():
            try:
                self.emit("update_progress", {"stage": "download", "done": 0, "total": 0})
                try:
                    info = updater.download_release(progress=progress)
                except Exception as e:
                    info = updater.pending()  # offline, but a verified installer is already here
                    if not info:
                        raise e
                if not info:
                    self.emit("update_progress", {"stage": "none"})
                    self.notify("info", "Waver is up to date", f"You have the newest version ({VERSION}).")
                    return
                self.emit("update_progress", {"stage": "install", "version": info.get("version")})
                log.info("installing %s now (asked from the app)", info.get("version"))
                updater.launch_installer(info)
                time.sleep(0.4)
                self.request_exit(0)
            except Exception as e:
                log.warning("update failed: %s", e)
                self.emit("update_progress", {"stage": "error", "error": str(e)})
                self.notify("error", "The update didn't download", "Check your internet connection and try again.")
            finally:
                self._updating = False

        threading.Thread(target=work, daemon=True, name="update").start()
        return "started"

    def request_exit(self, code=0):
        self.exit_code = code
        self.quit_event.set()
        if self.window:
            self.window.close()

    def shutdown(self):
        self.quit_event.set()
        try:
            self.share.shutdown()
        except Exception:
            log.exception("stopping auto-share")
        try:  # don't leave an export's FFmpeg running after Waver closes
            for job in list(self.exporter.jobs.values()):
                if job.get("state") in ("queued", "running"):
                    self.exporter.cancel(job["id"])
        except Exception:
            log.exception("stopping exports")
        self.games.stop()
        try:
            self.recorder.stop()
        except Exception:
            log.exception("stopping recorder")

    def emit(self, event, data):
        if event == "clip_saved" and data.get("entries"):  # clips go in the notification history too (no badge)
            e0 = data["entries"][0]
            secs = int(round(e0.get("duration") or 0))
            self.notifications = (self.notifications + [{"kind": "clip", "title": f"Clip saved from {data.get('game') or 'your game'}",
                                                         "text": f"{secs // 60}:{secs % 60:02d}", "time": time.time(), "id": e0.get("id")}])[-50:]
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

    def toggle_recording(self, picks=None):
        if self.recorder.recording:
            self.recorder.stop_recording()
        else:
            if not self.recorder.running:
                self.recorder.start()   # no wait: the recording takes every piece from the capture's first frame
            self.recorder.start_recording("manual", picks=picks)

    def _game_changed(self, old, new):
        log.info("game: %s -> %s", old and old["name"], new and new["name"])
        if new and not self.recorder.running:
            self.recorder.start()  # capture should always be running; start it if it somehow isn't
        if new and self.settings["record_mode"] == "sessions":
            def later():
                time.sleep(4)  # give capture a moment to attach
                if self.games.current and not self.recorder.recording:
                    self.recorder.start_recording("session", game=new["name"])
            threading.Thread(target=later, daemon=True).start()
        if not new and old:
            if self.recorder.recording and self.recorder.recording.reason == "session":
                self.recorder.stop_recording()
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
        if not refresh and (self.screens or time.time() - self._screens_at < 60):
            return self.screens
        with self._screens_lock:
            if not refresh and (self.screens or time.time() - self._screens_at < 60):
                return self.screens   # another thread just probed
            try:
                return self._probe_screens()
            finally:
                self._screens_at = time.time()

    def _probe_screens(self):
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
            screens.append({"index": i, "label": f"Screen {i + 1}", "width": size[0], "height": size[1],
                            "primary": i == 0})
        if IS_WIN and not screens:  # Desktop Duplication can't run here: list monitors for GDI capture instead
            for i, rect in enumerate(win32.monitor_rects()):
                out = self.live_dir / f"screen{i}.jpg"
                if self.ff.grab_frame(ffmpeg_tools.gdi_source(rect, 10), out, hw=False):
                    screens.append({"index": i, "label": f"Screen {i + 1}", "width": rect["w"], "height": rect["h"],
                                    "x": rect["x"], "y": rect["y"], "primary": bool(rect.get("primary")), "compat": True})
                    self.recorder.compat_screens.add(i)
        if IS_WIN:
            # Attach each monitor's desktop position and which one is primary, from the Win32 enumeration
            # (win32.monitor_rects orders them the same way Desktop Duplication indexes them: primary first,
            # then left to right). NOTE: this geometry/primary mapping hasn't been run on a real multi-monitor PC.
            rects = win32.monitor_rects()
            for sc in screens:
                r = rects[sc["index"]] if sc["index"] < len(rects) else None
                if r:
                    sc["x"], sc["y"] = r["x"], r["y"]
                    sc["primary"] = bool(r.get("primary"))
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
                rect = self.recorder.compat_rect(key) if IS_WIN else None
                if rect:
                    src, hw = ffmpeg_tools.gdi_source(rect, 10), False
                else:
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

    def screen_at(self, x, y):
        """Index of the screen a desktop point is on (the nearest one if it's off every screen), or 0."""
        def dist(sc):
            if "x" not in sc:
                return 1e12
            dx = max(sc["x"] - x, 0, x - (sc["x"] + sc["width"]))
            dy = max(sc["y"] - y, 0, y - (sc["y"] + sc["height"]))
            return dx * dx + dy * dy
        screens = self.list_screens()
        return min(screens, key=dist)["index"] if screens else 0

    def focused_screen(self):
        """The screen the player is looking at: the focused window's. When that's Waver itself (Save clip pressed in
        the app), the game's window if one is running, else the most recent other app window."""
        if not IS_WIN:
            return 0
        fg = win32.foreground_point()
        if fg and fg[2] != os.getpid():
            return self.screen_at(fg[0], fg[1])
        game = self.games.current
        w = win32.find_window(game["exe"]) if game else None
        if not w:
            w = next(iter(win32.list_windows()), None)   # z-order: the app used last
        if w:
            return self.screen_at(w["cx"], w["cy"])
        return self.screen_at(fg[0], fg[1]) if fg else 0

    def list_windows(self):
        if not IS_WIN:
            wins = [{"hwnd": 101, "title": "Roblox", "exe": "RobloxPlayerBeta.exe", "width": 1600, "height": 900, "minimized": False, "screen": 0},
                    {"hwnd": 102, "title": "YouTube - Google Chrome", "exe": "chrome.exe", "width": 1920, "height": 1040, "minimized": False, "screen": 1},
                    {"hwnd": 103, "title": "Discord", "exe": "Discord.exe", "width": 1280, "height": 720, "minimized": False, "screen": 0}]
            return wins
        wins = win32.list_windows()
        for w in wins:   # NOTE: not yet run on a real multi-monitor PC
            w["screen"] = self.screen_at(w.get("cx", 0), w.get("cy", 0))
        return wins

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

    # ------------------------------------------------------------------ Smart Setup + Recording Doctor
    def smart_setup(self, apply=False):
        """Look at this PC and work out recording settings for it; apply them on first run or when asked."""
        hw = hardware.summary(self.ff, self.screens)
        rec = hardware.recommend(hw)
        info = {"hardware": hw, "recommended": rec, "checked_at": time.time(),
                "applied": bool(apply) or self.settings["smart_setup"].get("applied", False),
                "applied_at": time.time() if apply else self.settings["smart_setup"].get("applied_at")}
        if apply:
            self.settings.update(rec["settings"])
        self.settings.update({"smart_setup": info})
        return info

    def recording_doctor(self):
        """Test my recording: checks Waver's parts, then records a few real seconds from every source and inspects them."""
        steps = []

        def step(name, status, detail="", fix=""):
            steps.append({"name": name, "status": status, "detail": detail, "fix": fix})

        parts = selftest.checks(self.ff, encode=False)
        bad = [r for r in parts if not r["ok"]]
        step("Waver's files and video engine", "fail" if bad else "ok",
             "; ".join(f"{r['name']}: {r['detail']}" for r in bad) or f"FFmpeg {self.ff.version}",
             "Settings → About & help → Repair Waver" if bad else "")
        if not self.ff.ok:
            return self._doctor_result(steps)
        clips = Path(self.settings["clips_dir"])
        try:
            clips.mkdir(parents=True, exist_ok=True)
            (clips / ".waver-write-test").write_text("ok")
            (clips / ".waver-write-test").unlink()
            free = shutil.disk_usage(clips).free
            step("Clips folder", "ok" if free > 2e9 else "warn", f"{free / 1e9:.1f} GB free in {clips}",
                 "" if free > 2e9 else "Free some space or pick another drive in Settings → Storage")
        except OSError as e:
            step("Clips folder", "fail", f"Can't write to {clips}: {e}", "Pick another clips folder in Settings → Storage")
        if not self.recorder.running:
            self.recorder.start()
        if not self.recorder.runners:
            step("Capture sources", "fail", "Nothing is selected to record", "Pick a screen or window in Capture setup")
            return self._doctor_result(steps)
        deadline = time.time() + 45  # CPU encoding gets time to step down to a preset it can keep up with
        while time.time() < deadline and not all(r.settled() for r in self.recorder.runners):
            time.sleep(0.25)
        tmp = Path(tempfile.mkdtemp(prefix="waver-doctor-"))
        try:
            for r in list(self.recorder.runners):
                self._doctor_source(r, tmp, step)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
            # Capture is meant to run continuously, so the doctor leaves it running whether or not it started it.
        result = self._doctor_result(steps)
        if result["ok"]:
            keep = {k: self.settings[k] for k in CAPTURE_KEYS}
            self.settings.update({"smart_setup": dict(self.settings["smart_setup"], known_good=keep,
                                                      known_good_at=time.time())})
        return result

    def _doctor_source(self, r, tmp, step):
        label = r.spec.label
        if r.state != "recording":
            step(f"{label}: capture", "fail", r.detail or f"The source is {r.state}",
                 "Make sure the window isn't minimised, or pick a screen instead" if r.spec.kind == "window" else
                 "Update your graphics driver, or try another encoder in Settings → Video")
            return
        ts = tmp / f"{r.spec.id}.ts"
        if not r.snapshot(3, ts):
            step(f"{label}: test clip", "fail", "No video arrived from the encoder", "Try another encoder in Settings → Video")
            return
        info = self.ff.probe(ts)
        if not info.get("video"):
            step(f"{label}: test clip", "fail", "The test clip has no picture", "Try another encoder in Settings → Video")
            return
        dec = subprocess.run([self.ff.path, "-hide_banner", "-v", "error", "-i", str(ts), "-vf", "blackdetect=d=1.5:pix_th=0.06",
                              "-an", "-f", "null", "-"], capture_output=True, **no_window())
        err = dec.stderr.decode(errors="ignore")
        black = "black_start" in err
        h = r.health or {}
        step(f"{label}: picture", "warn" if black else "ok",
             f"{info.get('width')}x{info.get('height')} at {round(h.get('fps') or 0)} FPS" + (", but it's all black" if black else ""),
             "The game may block capture, or the window is minimised. Record the screen instead." if black else "")
        speed = h.get("speed") or 0
        if speed and speed < 0.92:
            step(f"{label}: encoder speed", "warn", f"{speed:.2f}× real time, so clips can come out short",
                 "Lower the resolution or FPS, or pick a GPU encoder in Settings → Video")
        tracks = [a.name for a in self.recorder.audio_sources]
        got = info.get("audio", [])
        if len(got) != len(tracks):
            step(f"{label}: audio tracks", "fail", f"Expected {len(tracks)} tracks, found {len(got)}",
                 "Check the audio tracks in Capture setup")
            return
        vstart = info.get("start", 0)
        for i, name in enumerate(tracks):
            vol = subprocess.run([self.ff.path, "-hide_banner", "-i", str(ts), "-map", f"0:a:{i}", "-af", "volumedetect",
                                  "-f", "null", "-"], capture_output=True, **no_window()).stderr.decode(errors="ignore")
            peak = next((float(l.split(":")[1].split()[0]) for l in vol.splitlines() if "max_volume" in l), -91.0)
            late = got[i].get("start", 0) - vstart
            if late > 0.15:
                step(f"{label}: {name}", "warn", f"Sound starts {late:.2f}s after the picture",
                     "Usually means the PC is overloaded: lower the recording settings")
            elif peak <= -90:
                step(f"{label}: {name}", "info", "Recorded, but silent during the test (nothing was playing?)")
            else:
                step(f"{label}: {name}", "ok", f"Peak level {peak:.0f} dB")

    def _doctor_result(self, steps):
        fails = [s for s in steps if s["status"] == "fail"]
        warns = [s for s in steps if s["status"] == "warn"]
        title = ("Recording isn't working yet" if fails else "Recording works, with something to check" if warns
                 else "Recording ready")
        return {"ok": not fails, "title": title, "steps": steps, "checked_at": time.time()}

    def repair(self):
        """Reinstall Waver over itself (restores the bundled FFmpeg and every other file). Keeps clips and settings."""
        if not FROZEN:
            raise ValueError("This is a developer copy running from source, so there's nothing to repair. "
                             "Put ffmpeg and ffprobe on PATH or in a ffmpeg folder next to clipper.py.")
        if self.recorder.recording:
            raise ValueError("Stop the recording first, so nothing is lost while Waver reinstalls itself.")

        def work():
            try:
                self.setup_message = "Downloading Waver to repair it..."
                self.emit("state", None)
                info = updater.download_release(force=True)
                updater.launch_installer(info)
                self.request_exit(0)
            except Exception as e:
                self.setup_message = ""
                self.notify("error", "Repair needs the internet", f"Couldn't download Waver ({e}). "
                            "You can also reinstall it with the installer from the Waver releases page.")

        threading.Thread(target=work, daemon=True).start()
        return True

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


def _launch_command(*args):
    """How Windows should start Waver: the installed Waver.exe, or pythonw + clipper.py for a source copy."""
    if FROZEN:
        return " ".join([f'"{sys.executable}"', *args])
    return " ".join([f'"{_pythonw()}"', f'"{APP_DIR / "clipper.py"}"', *args])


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
            "app": {"name": APP_NAME, "version": VERSION, "build": BUILD, "installed": FROZEN, "commit": COMMIT},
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
                        "codecs": CODECS, "themes": THEMES, "sound_packs": SOUND_PACKS, "sound_events": EVENTS, "clip_sounds": clip_sounds.catalogue(),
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
            win32.set_start_with_windows(a.settings["start_with_windows"], _launch_command("--minimized"))
        if "codec" in changed and a.ff.ok:
            a.ff.detect_encoders(a.settings["codec"])
        if "sounds" in changed:
            a.sounds.play("clip")
        if "auto_share" in changed:
            a.share.apply()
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

    def mic_test_start(self, device=""):
        """Start a "Let's check" test of one mic (the one picked in the list, "" = Windows default)."""
        old = getattr(self, "_mictest", None)
        if old:
            try:
                old.stop()
            except Exception:
                log.exception("mic test stop")
        self._mic_n = getattr(self, "_mic_n", 0) + 1
        from .util import data_dir
        out = data_dir() / "sounds" / "mictest" / f"test{self._mic_n}.wav"
        for f in out.parent.glob("test*.wav"):
            f.unlink(missing_ok=True)
        self._mictest = audio.MicTest(device, out)
        return {"ok": True}

    def mic_test_level(self):
        t = getattr(self, "_mictest", None)
        return t.level() if t else {"level": 0, "seconds": 0, "state": "off", "detail": "", "full": False}

    def mic_test_stop(self):
        t, self._mictest = getattr(self, "_mictest", None), None
        if not t:
            return {"ok": False, "detail": "No test running"}
        r = t.stop()
        r["url"] = f"sound/mictest/{t.out.name}" if r["ok"] else None
        return r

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

    def save_now(self):
        """Finish a clip that's still recording its remaining seconds, with what's recorded so far."""
        return self.app.recorder.save_now()

    def screenshot(self):
        return self.app.recorder.screenshot()

    def bookmark(self):
        return self.app.recorder.add_bookmark()

    def record(self, on, picks=None):
        """Start or stop a recording. picks: the screens/app windows to record, chosen in the Record picker; they're
        remembered, so the Record hotkey (which can't show the picker over a game) records the same things next time."""
        if on:
            if self.app.recorder.recording:
                raise ValueError("Waver is already recording. Stop that recording first.")
            if picks:
                self.app.settings.update({"record_picks": picks})

            def start():
                try:
                    self.app.toggle_recording(picks or None)
                    if not self.app.recorder.recording:
                        self.app.notify("error", "Recording didn't start", "Capture isn't running. Capture setup shows why.")
                except Exception as e:
                    log.exception("start recording")
                    self.app.notify("error", "Recording didn't start", str(e) or e.__class__.__name__)
            threading.Thread(target=start, daemon=True).start()
        else:
            self.app.recorder.stop_recording()
        return True

    def record_sources(self):
        """For the Record picker: each monitor, the app windows on each, what was picked last time, what's captured now."""
        wins = self.app.list_windows()
        return {"screens": self.app.list_screens(), "windows": wins,
                # the screen to open on: the one with the app you used last before switching to Waver
                "focus_screen": next((w["screen"] for w in wins if not w.get("minimized")), None),
                "picks": self.app.settings["record_picks"] or [],
                "capturing": [r.spec.id for r in self.app.recorder.runners]}

    def status(self):
        return self.app.status()

    def performance(self):
        return self.app.performance()

    # ----------------------------------------------------------- auto-share (Discord webhook)
    def share_test(self):
        """Post a short text message to the webhook to confirm it works."""
        return self.app.share.test()

    def share_now(self):
        """Send one clip of the last few minutes to the webhook right now."""
        return self.app.share.send_now()

    def share_status(self):
        return self.app.share.status()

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

    def grab_frame(self, id, t):
        """Save the clip's frame at source time t as a PNG in the library's Screenshots (a still of this moment)."""
        entry = self.app.library.get(id)
        if not entry:
            raise KeyError("Clip not found")
        src = self.app.library.path(id)
        game = entry.get("game") or "Clip"
        folder = Path(self.app.settings["clips_dir"]) / "Screenshots" / safe_name(game, "Desktop")
        folder.mkdir(parents=True, exist_ok=True)
        out = unique_path(folder / f"{safe_name(entry['title'])} frame.png")
        cmd = [self.app.ff.path, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{max(0.0, float(t)):.3f}",
               "-i", str(src), "-frames:v", "1", str(out)]
        if subprocess.run(cmd, **no_window()).returncode != 0 or not out.exists() or out.stat().st_size == 0:
            out.unlink(missing_ok=True)
            raise ValueError("Couldn't grab that frame.")
        e = self.app.library.add(out, title=f"{entry['title']} frame", game=game, source="Grabbed frame", kind="screenshot")
        self.app.emit("screenshot", {"entries": [e]})
        return e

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

    def editor_strip(self, id):
        return self.app.library.editor_strip(id)

    def meters(self):
        """A meter is visible: keep sending live levels for a few more seconds."""
        self.app.meters_until = time.time() + 4
        return True

    def project_save(self, id, data):
        self.app.library.project_save(id, data)
        return True

    def project_exists(self, id):
        return self.app.library.has_project(id)

    def projects(self):
        return self.app.library.projects_recent()

    def export(self, project):
        return self.app.exporter.start(project)

    def export_check(self, project):
        return self.app.exporter.check(project)

    def copy_text(self, text):
        if not win32.copy_text_to_clipboard(str(text)):
            raise ValueError("Couldn't copy to the clipboard on this PC")
        return True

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
        return self.app.library.stats(self.app.recorder.buffer_base)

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

    def clip_sound_file(self, id):
        path = self.app.sounds.clip_file(id)
        return f"sound/{path.parent.name}/{path.name}"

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

    def repair(self):
        return self.app.repair()

    def health(self):
        return selftest.summary(selftest.checks(self.app.ff))

    def recording_doctor(self):
        return self.app.recording_doctor()

    def smart_setup(self, apply=False):
        info = self.app.smart_setup(apply=apply)
        if apply:
            threading.Thread(target=self.app.recorder.restart, daemon=True).start()
        return info

    def restore_known_good(self):
        good = self.app.settings["smart_setup"].get("known_good")
        if not good:
            raise ValueError("There's no saved working setup yet. Run Test my recording once it works.")
        return self.save_settings(good)

    def apply_update(self):
        return self.app.apply_update()

    def check_update(self):
        return self.app.check_update()

    def restart(self):
        threading.Timer(0.3, self.app.request_exit, args=(3,)).start()
        return True

    def focus(self):
        if self.app.window:
            self.app.window.focus()
        return True

    # ----------------------------------------------------------- window buttons (Waver title bar)
    def _win(self, method, *args):
        fn = getattr(self.app.window, method, None)
        if not fn:
            raise ValueError("This window can't do that")
        return fn(*args)

    def win_state(self):
        fn = getattr(self.app.window, "state", None)
        return fn() if fn else {"custom": False}

    def win_minimize(self):
        return self._win("minimize")

    def win_maximize(self):
        return self._win("toggle_maximize")

    def win_fullscreen(self):
        return self._win("toggle_fullscreen")

    def win_close(self):
        return self._win("request_close")

    def win_resize(self, edge):
        return self._win("begin_resize", edge)

    def hide(self):
        if self.app.window:
            self.app.window.hide()
        return True

    def quit(self):
        threading.Timer(0.3, self.app.request_exit, args=(0,)).start()
        return True

    _transitions = None

    _animations = None

    def animations(self):
        """Every clip animation (In, Out, Combo): metadata, parameters and its preview shader."""
        if Api._animations is None:
            from . import animations
            Api._animations = animations.catalogue()
        return Api._animations

    def effects(self):
        """Every video effect: metadata, parameters and its preview shader."""
        from . import effects
        return effects.catalogue()

    def colour_catalogue(self):
        from . import colour
        return colour.catalogue()

    def colour_lut(self, colour=None):
        """The 3D lookup table for colour settings, as the editor's preview uses it (the export uses the same table)."""
        from . import colour as c
        return c.for_editor(colour or {})

    def text_animations(self):
        """Text In / Out / Loop animations (app/textanim.py); the editor runs the same formulas."""
        from . import textanim
        return {"animations": textanim.catalogue()}

    def transitions(self):
        """Every transition: metadata, parameters and its preview shader (the export runs the same formulas)."""
        if Api._transitions is None:
            Api._transitions = transitions.catalogue()
        return Api._transitions

    def show_window(self, show=True):
        """Another launch of the same version hands over to this one (it brings the window up)."""
        if show and self.app.window:
            self.app.window.focus()
        return True

    def dismiss_notifications(self):
        self.app.notifications = []
        return True
