"""Starts the app: local server + the app window."""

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


def _already_running():
    """If Clipper is already open, bring it to the front and return True."""
    try:
        info = json.loads(INSTANCE_FILE.read_text())
        req = urllib.request.Request(info["url"] + "api/focus", data=b"{}", method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=2) as r:
            return json.loads(r.read()).get("ok", False)
    except Exception:
        return False


class WebviewWindow:
    def __init__(self, webview, win):
        self.webview, self.win = webview, win

    def close(self):
        self.win.destroy()

    def focus(self):
        try:
            self.win.restore()
            self.win.show()
        except Exception:
            pass

    def pick_folder(self):
        kind = getattr(getattr(self.webview, "FileDialog", None), "FOLDER", None) or self.webview.FOLDER_DIALOG
        result = self.win.create_file_dialog(kind)
        return result[0] if result else None


class ProcessWindow:
    """Fallback: Microsoft Edge in app mode (no address bar), when pywebview isn't available."""

    def __init__(self, app, proc=None):
        self.app, self.proc = app, proc

    def close(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
        self.app.quit_event.set()

    def focus(self):
        pass

    def pick_folder(self):
        if not IS_WIN:
            return None
        script = ("Add-Type -AssemblyName System.Windows.Forms;"
                  "$d=New-Object System.Windows.Forms.FolderBrowserDialog;"
                  "if($d.ShowDialog() -eq 'OK'){$d.SelectedPath}")
        r = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", script],
                           capture_output=True, text=True, creationflags=0x08000000)
        return r.stdout.strip() or None


def _find_edge():
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
        if base:
            p = Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
            if p.exists():
                return str(p)
    return None


def _wait_while_page_open(app, server):
    """For browser windows we can't watch directly: quit once the page has been closed for a bit."""
    while not app.quit_event.wait(1):
        seen = server.last_client_seen
        if seen and not server.has_clients() and time.time() - seen > 8:
            break


def open_window(app, server, minimized=False):
    url = server.url
    try:
        import webview
        win = webview.create_window("Clipper", url, width=1440, height=900, min_size=(1100, 680),
                                    background_color="#09090d", minimized=minimized)
        app.window = WebviewWindow(webview, win)
        webview.start(storage_path=str(data_dir() / "webview"), private_mode=False)
        return
    except ImportError:
        log.info("pywebview not installed; using Edge app window")
    except Exception:
        log.exception("pywebview failed; using Edge app window")
    edge = _find_edge() if IS_WIN else None
    if edge:
        proc = subprocess.Popen([edge, f"--app={url}", f"--user-data-dir={data_dir() / 'window'}",
                                 "--window-size=1440,900", "--no-first-run", "--no-default-browser-check",
                                 "--disable-features=Translate"])
        app.window = ProcessWindow(app, proc)
        started = time.time()
        proc.wait()
        if time.time() - started > 4:
            return
    else:
        app.window = ProcessWindow(app)
        if os.environ.get("CLIPPER_NO_BROWSER") != "1":
            webbrowser.open(url)
        print(f"Clipper is running at {url}  (Ctrl+C to quit)")
    _wait_while_page_open(app, server)


def run():
    setup_logging()
    if _already_running():
        return 0
    log.info("starting Clipper from %s (Python %s)", APP_DIR, sys.version.split()[0])
    app = App()
    server = Server(app, APP_DIR / "ui")
    app.server = server
    server.start()
    INSTANCE_FILE.write_text(json.dumps({"url": server.url, "pid": os.getpid()}))
    threading.Thread(target=app.boot, daemon=True, name="boot").start()
    try:
        open_window(app, server, minimized="--minimized" in sys.argv)
    except KeyboardInterrupt:
        pass
    finally:
        app.shutdown()
        try:
            INSTANCE_FILE.unlink()
        except OSError:
            pass
    return app.exit_code
