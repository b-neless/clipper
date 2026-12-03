"""Starts the app: local server, the app window, the system tray and the optional Pulse overlay."""

import json
import logging
import os
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

from .core import App
from .server import Server
from .util import APP_DIR, IS_WIN, data_dir, setup_logging

log = logging.getLogger("main")
INSTANCE_FILE = data_dir() / "instance.json"

FILE_TYPES = {
    "video": ("Videos and images (*.mp4;*.mkv;*.mov;*.webm;*.png;*.jpg;*.gif)", "All files (*.*)"),
    "asset": ("Sounds and images (*.wav;*.mp3;*.ogg;*.m4a;*.flac;*.png;*.jpg;*.jpeg;*.webp;*.gif)", "All files (*.*)"),
    "wav": ("WAV sound (*.wav)",),
}


def _already_running():
    """If Waver is already open, bring it to the front and return True."""
    try:
        info = json.loads(INSTANCE_FILE.read_text())
        req = urllib.request.Request(info["url"] + "api/focus", data=b"{}", method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=2) as r:
            return json.loads(r.read()).get("ok", False)
    except Exception:
        return False


def draw_logo(size=64):
    """The Waver mark (a flowing W on periwinkle) for the tray icon."""
    from PIL import Image, ImageDraw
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
    def __init__(self, webview, win):
        self.webview, self.win = webview, win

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


def open_window(app, server, tray, minimized=False):
    url = server.url
    try:
        import webview
        win = webview.create_window("Waver", url, width=1480, height=920, min_size=(1100, 680),
                                    background_color="#090A0F", minimized=minimized)
        app.window = WebviewWindow(webview, win)

        def on_closing():
            if tray and app.settings["close_to_tray"] and not app.quit_event.is_set():
                win.hide()
                app.notify("info", "Waver is still recording", "It's in the system tray. Right-click it to quit.")
                return False
            return True

        try:
            win.events.closing += on_closing
        except Exception:
            pass
        if app.settings["pulse"]["enabled"]:
            _make_pulse(webview, app, url)
        webview.start(storage_path=str(data_dir() / "webview"), private_mode=False)
        return
    except ImportError:
        log.info("pywebview not installed; using Edge app window")
    except Exception:
        log.exception("pywebview failed; using Edge app window")
    edge = _find_edge() if IS_WIN else None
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
    """Pulse: a small always-on-top notification for when a game covers the Waver window."""
    try:
        screen = webview.screens[0]
        w, h = 360, 96
        pos = app.settings["pulse"]["position"]
        x = 24 if "left" in pos else screen.width - w - 24
        y = 24 if "top" in pos else screen.height - h - 64
        pw = webview.create_window("Waver Pulse", url + "ui/pulse.html", width=w, height=h, x=x, y=y, frameless=True,
                                   on_top=True, transparent=True, focus=False, hidden=True, resizable=False,
                                   background_color="#000000")
        timer = {"t": None}

        def pulse(event, data):
            if event not in ("clip_saved", "screenshot", "bookmark", "notify"):
                return
            pw.show()
            if timer["t"]:
                timer["t"].cancel()
            timer["t"] = threading.Timer(3.2, pw.hide)
            timer["t"].start()

        app.pulse = pulse
    except Exception:
        log.exception("pulse overlay")


def run():
    setup_logging()
    if _already_running():
        return 0
    log.info("starting Waver from %s (Python %s)", APP_DIR, sys.version.split()[0])
    app = App()
    server = Server(app, APP_DIR / "ui")
    app.server = server
    server.start()
    INSTANCE_FILE.write_text(json.dumps({"url": server.url, "pid": os.getpid()}))
    threading.Thread(target=app.boot, daemon=True, name="boot").start()
    tray = start_tray(app) if IS_WIN else None
    try:
        open_window(app, server, tray, minimized="--minimized" in sys.argv)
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
            INSTANCE_FILE.unlink()
        except OSError:
            pass
    return app.exit_code
