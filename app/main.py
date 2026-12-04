"""Starts the app: local server, the app window, the system tray and the optional Pulse overlay."""

import json
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

from . import VERSION, instances, updater, win32
from .core import App, _launch_command
from .server import Server
from .util import APP_DIR, FROZEN, IS_WIN, RES_DIR, data_dir, setup_logging

log = logging.getLogger("main")
INSTANCE_FILE = data_dir() / "instance.json"

FILE_TYPES = {
    "video": ("Videos and images (*.mp4;*.mkv;*.mov;*.webm;*.png;*.jpg;*.gif)", "All files (*.*)"),
    "asset": ("Sounds and images (*.wav;*.mp3;*.ogg;*.m4a;*.flac;*.png;*.jpg;*.jpeg;*.webp;*.gif)", "All files (*.*)"),
    "wav": ("WAV sound (*.wav)",),
}


def draw_logo(size=64):
    """The Waver wave for the tray icon (brand/tray-64.png, made from the supplied logo)."""
    from PIL import Image, ImageDraw
    icon = RES_DIR / "brand" / "tray-64.png"
    if icon.exists():
        return Image.open(icon).convert("RGBA").resize((size, size), Image.LANCZOS)
    s = size * 4
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, s - 1, s - 1), radius=s // 4, fill=(129, 140, 248, 255))
    pts = [(s * 0.18, s * 0.34), (s * 0.34, s * 0.70), (s * 0.50, s * 0.42), (s * 0.66, s * 0.70), (s * 0.82, s * 0.34)]
    d.line(pts, fill=(255, 255, 255, 255), width=int(s * 0.1), joint="curve")
    for x, y in (pts[0], pts[-1]):
        r = s * 0.05
        d.ellipse((x - r, y - r, x + r, y + r), fill=(255, 255, 255, 255))
    return img.resize((size, size), Image.LANCZOS)


class WebviewWindow:
    def __init__(self, webview, win, app, custom=False):
        self.webview, self.win, self.app, self.custom = webview, win, app, custom
        self.hwnd = None
        self.normal_rect = None    # where a frameless window goes back to after "maximise"
        self.maximized = False

    # ---- native window plumbing (Windows)
    def on_shown(self):
        if not IS_WIN:
            return
        for _ in range(20):
            hwnds = win32.own_windows("Waver")
            if hwnds:
                self.hwnd = hwnds[0]
                break
            time.sleep(0.1)
        if not self.hwnd:
            return
        if not FROZEN:  # the installed Waver.exe already carries the icon
            win32.set_window_icon(self.hwnd, RES_DIR / "brand" / "waver.ico")
        if not self.custom:
            win32.style_title_bar(self.hwnd)
        elif self.app.settings["window"].get("maximized"):
            self.toggle_maximize()

    def save_geometry(self):
        rect = win32.window_rect(self.hwnd) if self.hwnd else None
        if not rect or rect["minimized"]:
            return
        if self.custom and self.maximized and self.normal_rect:
            rect = dict(self.normal_rect, maximized=True)
        cur = self.app.settings["window"]
        if rect["maximized"] and not self.custom:  # keep the size it had before it was maximised
            rect = dict(cur, maximized=True)
        self.app.settings.update({"window": {k: rect[k] for k in ("x", "y", "w", "h", "maximized")}})

    def state(self):
        return {"custom": self.custom, "maximized": self.maximized, "fullscreen": getattr(self, "fullscreen", False)}

    def minimize(self):
        self.win.minimize()

    def toggle_maximize(self):
        """Frameless windows maximise to the monitor's work area, so the taskbar stays visible."""
        if not self.hwnd:
            return
        if self.maximized and self.normal_rect:
            r = self.normal_rect
            win32.move_window(self.hwnd, r["x"], r["y"], r["w"], r["h"])
            self.maximized = False
        else:
            self.normal_rect = win32.window_rect(self.hwnd)
            win32.move_window(self.hwnd, *win32.work_area(self.hwnd))
            self.maximized = True
        self.app.emit("window", self.state())

    def toggle_fullscreen(self):
        self.win.toggle_fullscreen()
        self.fullscreen = not getattr(self, "fullscreen", False)
        self.app.emit("window", self.state())

    def begin_resize(self, edge):
        if self.hwnd and not self.maximized:
            win32.begin_resize(self.hwnd, edge)

    def request_close(self):
        """The window's close button: same rules as the system close (tray or quit)."""
        self.win.destroy() if not self._to_tray() else None

    def _to_tray(self):
        if self.app.tray and self.app.settings["close_to_tray"] and not self.app.quit_event.is_set():
            self.save_geometry()
            self.win.hide()
            self.app.notify("info", "Waver is still recording", "It's in the system tray. Right-click it to quit.")
            return True
        return False

    def close(self):
        self.win.destroy()

    def focus(self):
        try:
            self.win.show()
            self.win.restore()
        except Exception:
            pass

    def hide(self):
        self.win.hide()

    def pick_folder(self):
        kind = getattr(getattr(self.webview, "FileDialog", None), "FOLDER", None) or self.webview.FOLDER_DIALOG
        result = self.win.create_file_dialog(kind)
        return result[0] if result else None

    def pick_files(self, what):
        kind = getattr(getattr(self.webview, "FileDialog", None), "OPEN", None) or self.webview.OPEN_DIALOG
        result = self.win.create_file_dialog(kind, allow_multiple=what != "wav", file_types=FILE_TYPES.get(what, ()))
        return list(result) if result else []


class ProcessWindow:
    """Fallback: Microsoft Edge in app mode (no address bar), when pywebview isn't available."""

    def __init__(self, app, url):
        self.app, self.url, self.proc = app, url, None
        self.show_requested = threading.Event()

    def launch(self, edge):
        self.proc = subprocess.Popen([edge, f"--app={self.url}", f"--user-data-dir={data_dir() / 'window'}",
                                      "--window-size=1440,900", "--no-first-run", "--no-default-browser-check",
                                      "--disable-features=Translate"])

    def close(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
        self.app.quit_event.set()

    def focus(self):
        if not self.proc or self.proc.poll() is not None:
            self.show_requested.set()

    def hide(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()

    def _ps_dialog(self, script):
        r = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", script],
                           capture_output=True, text=True, creationflags=0x08000000)
        return r.stdout.strip()

    def pick_folder(self):
        if not IS_WIN:
            return None
        return self._ps_dialog("Add-Type -AssemblyName System.Windows.Forms;$d=New-Object System.Windows.Forms.FolderBrowserDialog;"
                               "if($d.ShowDialog() -eq 'OK'){$d.SelectedPath}") or None

    def pick_files(self, what):
        if not IS_WIN:
            return []
        flt = {"video": "Media|*.mp4;*.mkv;*.mov;*.webm;*.png;*.jpg;*.gif", "wav": "WAV|*.wav"}.get(
            what, "Sounds and images|*.wav;*.mp3;*.ogg;*.m4a;*.flac;*.png;*.jpg;*.jpeg;*.webp;*.gif")
        out = self._ps_dialog("Add-Type -AssemblyName System.Windows.Forms;$d=New-Object System.Windows.Forms.OpenFileDialog;"
                              f"$d.Filter='{flt}';$d.Multiselect=$true;if($d.ShowDialog() -eq 'OK'){{$d.FileNames}}")
        return [l for l in out.splitlines() if l.strip()]


def _find_edge():
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
        if base:
            p = Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
            if p.exists():
                return str(p)
    return None


def start_tray(app):
    """System tray icon: clip, screenshot, record, pause, open, quit. Optional (pystray + Pillow)."""
    try:
        import pystray
    except ImportError:
        log.info("pystray not installed; no tray icon")
        return None
    try:
        def toggle_buffer(*_):
            threading.Thread(target=app.recorder.stop if app.recorder.running else app.recorder.start, daemon=True).start()

        menu = pystray.Menu(
            pystray.MenuItem("Open Waver", lambda *_: app.window and app.window.focus(), default=True),
            pystray.MenuItem("Save clip", lambda *_: app._on_hotkey("clip")),
            pystray.MenuItem("Save long clip", lambda *_: app._on_hotkey("clip_long")),
            pystray.MenuItem("Screenshot", lambda *_: app._on_hotkey("screenshot")),
            pystray.MenuItem(lambda _: "Stop recording" if app.recorder.recording else "Start recording",
                             lambda *_: app._on_hotkey("record")),
            pystray.MenuItem(lambda _: "Pause replay buffer" if app.recorder.running else "Resume replay buffer",
                             toggle_buffer),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit Waver", lambda *_: app.request_exit(0)),
        )
        icon = pystray.Icon("Waver", draw_logo(64), "Waver", menu)
        icon.run_detached()
        return icon
    except Exception:
        log.exception("tray")
        return None


def _wait_while_page_open(app, server):
    """For browser windows we can't watch directly: quit once the page has been closed for a bit."""
    while not app.quit_event.wait(1):
        seen = server.last_client_seen
        if seen and not server.has_clients() and time.time() - seen > 8:
            break


def _window_geometry(app):
    """Last size and position, as long as that spot is still on a connected monitor."""
    g = app.settings["window"]
    out = {"width": g["w"], "height": g["h"]}
    if g["x"] is not None and g["y"] is not None and win32.point_on_screen(g["x"] + g["w"] // 2, g["y"] + 20):
        out.update(x=g["x"], y=g["y"])
    return out


def open_window(app, server, tray, minimized=False):
    url = server.url
    app.tray = tray
    try:
        import webview
        custom = bool(app.settings["custom_titlebar"]) and IS_WIN
        opts = dict(min_size=(1000, 640), background_color="#04080F", **_window_geometry(app))
        if minimized:  # started with Windows: live in the tray, or minimised to the taskbar if there's no tray
            opts["hidden" if tray else "minimized"] = True
        if custom:
            opts.update(frameless=True, easy_drag=False)
        elif app.settings["window"]["maximized"]:
            opts["maximized"] = True
        try:
            win = webview.create_window("Waver", url, **opts)
        except TypeError:  # older pywebview without some options
            for k in ("maximized", "x", "y", "easy_drag"):
                opts.pop(k, None)
            win = webview.create_window("Waver", url, **opts)
        app.window = WebviewWindow(webview, win, app, custom)

        def on_closing():
            if app.window._to_tray():
                return False
            app.window.save_geometry()
            return True

        try:
            win.events.closing += on_closing
            win.events.shown += lambda *_: threading.Thread(target=app.window.on_shown, daemon=True).start()
        except Exception:
            pass
        _make_pulse(webview, app, url)  # the clip card; the setting is checked each time it would show
        webview.start(storage_path=str(data_dir() / "webview"), private_mode=False)
        return
    except ImportError:
        log.info("pywebview not installed; using Edge app window")
    except Exception:
        log.exception("pywebview failed; using Edge app window")
    edge = _find_edge() if IS_WIN else None
    minimized = minimized and bool(tray)  # without a tray there'd be no way to open it
    if edge:
        w = ProcessWindow(app, url)
        app.window = w
        while not app.quit_event.is_set():
            started = time.time()
            if not minimized:
                w.launch(edge)
                w.proc.wait()
            minimized = False
            if app.quit_event.is_set():
                break
            if time.time() - started < 4 and not tray:  # Edge handed off to an existing window
                _wait_while_page_open(app, server)
                return
            if not (tray and app.settings["close_to_tray"]):
                return
            while not app.quit_event.is_set() and not w.show_requested.wait(0.5):  # living in the tray
                pass
            w.show_requested.clear()
        return
    app.window = ProcessWindow(app, url)
    if os.environ.get("CLIPPER_NO_BROWSER") != "1":
        webbrowser.open(url)
    print(f"Waver is running at {url}  (Ctrl+C to quit)")
    _wait_while_page_open(app, server)


def _make_pulse(webview, app, url):
    """The clip card: a small card in a corner of the game when a clip is saving and saved. Like NVIDIA's and Medal's
    in-game toasts, the overlay window is tied to the capture session, not to the app: nothing is created while Waver
    sits idle in the library. When a capture session starts the window is made once (off screen, hidden, already styled
    as a tool window that never activates, has no taskbar/Alt+Tab entry, stays topmost and is left out of screen captures
    where Windows supports it); it only appears, sliding in, when a clip is saving or saved, and is parked off screen the
    rest of the time. When the session ends the window is closed again so no second process lingers. (persist_overlay
    keeps it alive for the whole run instead, for anyone who hits trouble with the per-session window.)"""
    try:
        card = PulseCard(app, webview, url, 380, 104)
        app.pulse = card.event
        if app.settings["pulse"].get("persist_overlay"):
            card._ensure()  # eager, on the GUI thread, for anyone who opts back into a persistent overlay
    except Exception:
        log.exception("pulse overlay")


class PulseCard:
    HOLD = {"screenshot": 2.0, "bookmark": 1.8, "notify": 4.0}
    TEARDOWN_GRACE = 25.0  # seconds a session must stay stopped before the overlay window is closed (rides out restarts)
    OFFSCREEN = (-32000, -32000)

    def __init__(self, app, webview, url, base_w, base_h):
        self.app, self.webview, self.url, self.base = app, webview, url, (base_w, base_h)
        self.pw = None
        self.hwnd = None
        self.creating = False
        self.timer = None
        self.teardown_timer = None
        self.lock = threading.Lock()
        self.last_saved, self.count, self.shown_at = 0.0, 0, 0.0
        self.applied = {}

    def cfg(self):
        return self.app.settings["pulse"]

    # ---- window lifecycle (tied to the capture session) ---------------------------------------
    def _ensure(self):
        """Make the overlay window if it isn't there yet. Safe to call repeatedly; a no-op once it exists."""
        if self.pw is not None or self.creating:
            return
        self.creating = True
        bw, bh = self.base
        # On Windows it's born off every screen so there's no flash in a corner while pulse.html loads; the overlay styling
        # and real placement happen before it's ever shown. Elsewhere (dev preview) a normal on-screen spot is fine.
        bx, by = self.OFFSCREEN if win32.IS_WIN else (0, 0)
        try:
            pw = self.webview.create_window(
                "Waver Pulse", self.url + "ui/pulse.html", width=bw, height=bh, x=bx, y=by,
                frameless=True, on_top=True, transparent=True, focus=False, hidden=True,
                resizable=False, background_color="#000000")
            self.pw = pw
            try:  # style it the moment the page is up, not lazily on the first clip, so it's never a plain window
                pw.events.loaded += self._on_ready
            except Exception:
                pass
        except Exception:
            log.exception("creating the clip card")
            self.pw = None
        finally:
            self.creating = False

    def _on_ready(self, *_):
        try:
            self._hwnd()  # resolves the handle and applies the overlay styling + capture exclusion
        except Exception:
            log.exception("styling the clip card")

    def _schedule_teardown(self):
        with self.lock:
            if self.pw is None or self.cfg().get("persist_overlay"):
                return
            if self.teardown_timer:
                self.teardown_timer.cancel()
            self.teardown_timer = threading.Timer(self.TEARDOWN_GRACE, self._destroy)
            self.teardown_timer.daemon = True
            self.teardown_timer.start()

    def _cancel_teardown(self):
        if self.teardown_timer:
            self.teardown_timer.cancel()
            self.teardown_timer = None

    def _destroy(self):
        with self.lock:
            self.teardown_timer = None
            pw, self.pw, self.hwnd, self.applied = self.pw, None, None, {}
        if pw is None:
            return
        try:
            if self.timer:
                self.timer.cancel()
            pw.destroy()
            log.info("clip card window closed (session ended)")
        except Exception:
            log.exception("closing the clip card")

    def _hwnd(self):
        if self.hwnd and win32.user32.IsWindow(self.hwnd):
            return self.hwnd
        found = win32.own_windows("Waver Pulse")
        self.hwnd = found[0] if found else None
        if self.hwnd:
            self.applied = win32.make_overlay(self.hwnd)
            win32.park_overlay(self.hwnd)  # keep it off screen and hidden until a clip actually shows it
            log.info("clip card window ready: %s", self.applied)
        return self.hwnd

    def _spot(self, cfg, minimal):
        """Where the card goes (real pixels) and how big, on the chosen screen and at its scaling."""
        k = {"small": 0.85, "large": 1.2}.get(cfg.get("size"), 1.0)
        bw, bh = (280, 64) if minimal else self.base
        mons = win32.monitors()
        if not mons:
            return None
        pick = cfg.get("monitor", "game")
        i = win32.foreground_monitor_index(mons) if pick == "game" else (int(pick) - 1 if str(pick).isdigit() else 0)
        m = mons[min(max(i, 0), len(mons) - 1)]
        sc = m["scale"] * k
        w, h = round(bw * sc), round(bh * sc)
        x0, y0, ww, wh = m["work"]
        pad = round(14 * m["scale"])
        pos = cfg.get("position", "top-right")
        x = x0 + pad if "left" in pos else x0 + ww - w - pad
        y = y0 + pad if "top" in pos else y0 + wh - h - pad
        return x, y, w, h, k

    def event(self, event, data):
        cfg = self.cfg()
        if event == "status":  # the capture session started or stopped: bring the overlay up or close it, like Medal/NVIDIA
            if cfg.get("enabled", True) and cfg.get("style") != "sound" and not cfg.get("persist_overlay"):
                if data.get("recording"):
                    self._cancel_teardown()
                    self._ensure()
                else:
                    self._schedule_teardown()
            return
        if event not in ("saving", "clip_saved", "screenshot", "bookmark", "notify") or not cfg.get("enabled", True):
            return
        if event == "notify" and data.get("kind") not in ("error", "warning"):
            return
        style = cfg.get("style", "card")
        if style == "sound" or (event == "saving" and not cfg.get("show_saving", True)):
            return
        state = win32.fullscreen_state()
        if state == "exclusive" or (state == "busy" and cfg.get("suppress_fullscreen")):
            return  # nothing can be drawn over exclusive full screen; the clip sound still plays
        payload = {"kind": event, "data": data, "style": style, "animation": cfg.get("animation", "slide"),
                   "streamer": bool(cfg.get("streamer")), "show_duration": cfg.get("show_duration", True),
                   "show_thumb": cfg.get("show_thumb", True) and not cfg.get("streamer"),
                   "side": "left" if "left" in cfg.get("position", "top-right") else "right"}
        with self.lock:
            now = time.time()
            if event == "clip_saved":
                hold = min(max(float(cfg.get("duration") or 2.5), 1.0), 10.0)
                self.count = self.count + 1 if now - self.last_saved < hold + 0.6 else 1  # quick clips share one card
                self.last_saved = now
                payload["count"] = self.count
                if cfg.get("storage_warning", True):
                    try:
                        free = shutil.disk_usage(self.app.settings["clips_dir"]).free
                        if free < 5 * 1024 ** 3:
                            payload["low_space"] = free
                    except OSError:
                        pass
            elif event == "saving":
                hold = min(float(data.get("wait") or 0) + 6, 40)  # up until the clip is saved (that event replaces it)
            else:
                hold = self.HOLD[event]
            payload["ms"] = int(hold * 1000)
            spot = self._spot(cfg, style == "minimal") if win32.IS_WIN else None
            if spot:
                payload["zoom"] = spot[4]
            self.app.emit("pulse", payload)
            self._cancel_teardown()
            self._ensure()  # covers a clip fired before any session-start event (and the non-Windows dev preview)
            if self.timer:
                self.timer.cancel()
            try:
                if spot and self._hwnd():
                    win32.show_overlay(self.hwnd, *spot[:4])
                elif not win32.IS_WIN and self.pw is not None:
                    self.pw.show()  # dev preview; on Windows a card with no styled handle is skipped (the sound still plays)
            except Exception:
                log.exception("showing the clip card")
            self.shown_at = now
            self.timer = threading.Timer(hold + 0.4, self.hide, args=(now,))  # a moment for the card to slide out
            self.timer.daemon = True
            self.timer.start()

    def hide(self, token=None):
        with self.lock:
            if token is not None and token != self.shown_at:
                return  # a newer card took over while this timer was waiting
            try:
                if self.hwnd:
                    win32.park_overlay(self.hwnd)  # hide and move off screen, so a stray repaint never lands on the game
                elif self.pw is not None:
                    self.pw.hide()
            except Exception:
                log.exception("hiding the clip card")


def _headless_doctor(argv):
    """Boot the real app without a window, run Recording Doctor, write the report as JSON."""
    out = Path(argv[0]) if argv else data_dir() / "doctor.json"
    report = {"ok": False, "stage": "start"}
    app = None
    try:
        win32.dpi_aware()
        app = App()
        report["stage"] = "boot"
        app.boot()
        report["stage"] = "doctor"
        report.update(app.recording_doctor())
        report["hardware"] = app.settings["smart_setup"].get("hardware")
        report["recommended"] = app.settings["smart_setup"].get("recommended")
        report["ffmpeg"] = app.ff.info()
        st = app.recorder.status()
        report["sources"], report["tracks"] = st["sources"], st["tracks"]
        report["stage"] = "done"
    except Exception as e:
        log.exception("headless doctor")
        report["error"] = f"{e.__class__.__name__}: {e}"
    finally:
        if app:
            try:
                app.shutdown()
            except Exception:
                log.exception("shutdown")
    out.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    return 0 if report.get("ok") else 1


def run():
    setup_logging()
    log.info("starting Waver %s from %s (Python %s%s)", VERSION, APP_DIR, sys.version.split()[0], ", installed" if FROZEN else "")
    if "--self-test" in sys.argv:  # used by the release build to prove the packaged app works
        from .selftest import main as self_test
        return self_test(sys.argv[sys.argv.index("--self-test") + 1:])
    if "--doctor" in sys.argv:  # headless Recording Doctor (used by the release build on a Windows runner)
        return _headless_doctor(sys.argv[sys.argv.index("--doctor") + 1:])
    if "--update-test" in sys.argv:  # release build: run an installer the way the Update button does
        updater.install_test(sys.argv[sys.argv.index("--update-test") + 1])
        time.sleep(5)  # stay alive while it starts, like a real Waver shutting down
        return 0
    if updater.startup_install():  # a verified newer version is waiting: install it, it reopens Waver
        return 0
    quiet = "--minimized" in sys.argv
    if instances.hand_off(VERSION, show=not quiet):  # this version is already running: bring it up instead
        log.info("Waver %s is already running; %s", VERSION, "left it in the tray" if quiet else "showed its window")
        return 0
    try:  # opening Waver replaces any other copy that's running (older versions, source copies)
        instances.replace_running()
    except Exception:
        log.exception("couldn't close the running copy")
    win32.set_app_id()
    win32.dpi_aware()
    app = App()
    server = Server(app, RES_DIR / "ui")
    app.server = server
    server.start()
    INSTANCE_FILE.write_text(json.dumps({"url": server.url, "pid": os.getpid(), "version": VERSION}))
    try:  # keep the sign-in entry pointing at this copy (installs move, settings change)
        win32.set_start_with_windows(app.settings["start_with_windows"], _launch_command("--minimized"))
    except Exception:
        log.exception("couldn't update the start-with-Windows entry")
    threading.Thread(target=app.boot, daemon=True, name="boot").start()
    tray = start_tray(app) if IS_WIN else None
    try:
        open_window(app, server, tray, minimized=quiet)
    except KeyboardInterrupt:
        pass
    finally:
        if tray:
            try:
                tray.stop()
            except Exception:
                pass
        app.shutdown()
        try:
            if json.loads(INSTANCE_FILE.read_text()).get("pid") == os.getpid():
                INSTANCE_FILE.unlink()
        except (OSError, ValueError):
            pass
    if app.exit_code == 3 and FROZEN:  # "Restart": start a fresh Waver.exe
        subprocess.Popen([sys.executable], close_fds=True, creationflags=0x00000008 | 0x00000200 if IS_WIN else 0)
        return 0
    return app.exit_code
