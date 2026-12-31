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

    def rest(self, resting):
        """In the tray, ask WebView2 to give back the memory it can rebuild (caches, decoded images); back to normal
        when the window opens. Capture and the clip card don't use this window, so recording is unaffected.
        (WebView2's MemoryUsageTargetLevel; the page keeps running, nothing is unloaded.)"""
        if not IS_WIN or getattr(self, "resting", None) == resting:
            return
        self.resting = resting
        try:
            from System import Func, Type
            from Microsoft.Web.WebView2.Core import CoreWebView2MemoryUsageTargetLevel as Level
            form = self.win.native
            core = form.browser.webview.CoreWebView2

            def apply():
                core.MemoryUsageTargetLevel = Level.Low if resting else Level.Normal
            form.Invoke(Func[Type](apply))
            log.info("window memory: %s", "low (in the tray)" if resting else "normal")
        except Exception as e:   # an old WebView2 runtime without the setting: nothing changes
            log.info("couldn't change the window's memory level: %s", e)

    def _to_tray(self):
        if self.app.tray and self.app.settings["close_to_tray"] and not self.app.quit_event.is_set():
            self.save_geometry()
            self.win.hide()
            self.rest(True)
            self.app.notify("info", "Waver is still recording", "It's in the system tray. Right-click it to quit.")
            return True
        return False

    def close(self):
        self.win.destroy()

    def focus(self):
        try:
            self.rest(False)
            self.win.show()
            self.win.restore()
        except Exception:
            pass

    def hide(self):
        self.win.hide()
        self.rest(True)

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
            pystray.MenuItem(lambda _: f"Restart to update ({(app.update or {}).get('latest') or 'new version'})",
                             lambda *_: threading.Thread(target=app.apply_update, daemon=True).start(),
                             visible=lambda _: bool((app.update or {}).get("ready"))),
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
            if minimized and tray:   # started with Windows, straight into the tray
                win.events.loaded += lambda *_: threading.Thread(target=app.window.rest, args=(True,), daemon=True).start()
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
    """The clip card: a small card in a corner of the game when a clip is saving and saved. On Windows it's a tool window
    that never activates (no taskbar button, not in Alt+Tab, the game keeps focus), is left out of screen captures where
    Windows supports it, and only appears when a clip is saving or saved - the rest of the time it's hidden and parked off
    every screen. One window, created here at startup on the GUI thread (never on demand from a capture thread - doing
    that produced a white box). The window is fully OPAQUE: the page paints every pixel of the card's dark background, and
    the window's corners are rounded with a Win32 region, so it never relies on WebView2 per-pixel transparency and there
    can be no white behind or around it on any machine."""
    try:
        card = PulseCard(app, webview, url, 380, 104)
        app.pulse = card.event
        card._ensure()  # create it now, on the GUI thread, so it's loaded and ready for the first clip
        return card
    except Exception:
        log.exception("pulse overlay")
    return None


class PulseCard:
    HOLD = {"screenshot": 2.0, "bookmark": 1.8, "notify": 4.0}
    OFFSCREEN = (-32000, -32000)

    def __init__(self, app, webview, url, base_w, base_h):
        self.app, self.webview, self.url, self.base = app, webview, url, (base_w, base_h)
        self.pw = None
        self.hwnd = None
        self.creating = False
        self.timer = None
        self.lock = threading.Lock()
        self.last_saved, self.count, self.shown_at = 0.0, 0, 0.0
        self.card_kind, self.card_quick = None, False   # what the card on screen is showing
        self.applied = {}

    def cfg(self):
        return self.app.settings["pulse"]

    def _ensure(self):
        """Create the one overlay window. Made at startup on the GUI thread (creating it on demand from a background
        thread produced a white box); then kept hidden and parked off screen until a clip shows it. The window is
        opaque - its dark background_color covers it until the page paints, and the page then fills every pixel - so it
        never depends on WebView2 transparency and can never show white."""
        if self.pw is not None or self.creating:
            return
        self.creating = True
        bw, bh = self.base
        bx, by = self.OFFSCREEN if win32.IS_WIN else (0, 0)  # born off every screen so there's no flash while it loads
        try:
            pw = self.webview.create_window(
                "Waver Pulse", self.url + "ui/pulse.html", width=bw, height=bh, x=bx, y=by,
                frameless=True, on_top=True, focus=False, hidden=True,
                resizable=False, background_color="#060F1B")
            self.pw = pw
            try:  # style it the moment the page is up, not on the first clip, so it's never briefly a plain window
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
            self._hwnd()  # resolve the handle, apply the overlay styling + capture exclusion, and park it off screen
        except Exception:
            log.exception("styling the clip card")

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

    def _hidden_from_captures(self):
        """True only if the card is left out of every capture right now. Checked before EVERY show, not just when the
        handle was found: the 'saving' card is on screen during the post-roll, i.e. inside the very clip being saved,
        and the 'saved' card ends up in the next clip's buffer, so a card that can be captured must never be shown."""
        if win32.is_excluded_from_capture(self.hwnd):
            return True
        self.applied.update(win32.exclude_window_from_capture(self.hwnd))  # lost (new handle, reset)? put it back once
        if not self.applied.get("excluded_from_capture"):
            log.warning("clip card not shown: it can't be left out of captures here (%s)", self.applied)
            return False
        return True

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
            # the clip's file is ready while its "Clipped" card is still up: fill that card in instead of sliding in again
            update = event == "clip_saved" and self.card_kind == "saving" and self.card_quick
            payload["update"] = update
            self.card_kind, self.card_quick = event, event == "saving" and not float(data.get("wait") or 0) > 0.5
            spot = self._spot(cfg, style == "minimal") if win32.IS_WIN else None
            if spot:
                payload["zoom"] = spot[4]
            self.app.emit("pulse", payload)
            if self.timer:
                self.timer.cancel()
            self.shown_at = now  # set before showing so a slide started below can tell if a newer card takes over
            try:
                if update:
                    pass   # already on screen, in place
                elif spot and self._hwnd() and self._hidden_from_captures():
                    self._present(spot, style, payload["animation"], payload["side"], now)
                elif not win32.IS_WIN and self.pw is not None:
                    self.pw.show()  # dev preview; on Windows a card with no styled handle is skipped (the sound still plays)
            except Exception:
                log.exception("showing the clip card")
            self.timer = threading.Timer(hold + 0.4, self.hide, args=(now,))  # a moment for the card to fade out
            self.timer.daemon = True
            self.timer.start()

    def _present(self, spot, style, animation, side, token):
        """Show the opaque card at its spot and round the window's corners to a card shape. For the 'slide' animation
        the whole (opaque) window is stepped in from the screen edge - there's no transparency to slide the card
        against within the window, so the window itself moves. Other animations just place it and let the page fade in."""
        x, y, w, h, _k = spot
        minimal = style == "minimal"
        bw = 280 if minimal else self.base[0]
        radius = round((22 if minimal else 14) * w / bw)  # match the page's corner radius, in real pixels
        win32.round_window(self.hwnd, w, h, radius)
        if animation == "slide":
            off = (-1 if side == "left" else 1) * max(24, round(w * 0.5))
            win32.show_overlay(self.hwnd, x + off, y, w, h)  # appear just off to the side, then step across
            threading.Thread(target=self._slide, args=(x, y, w, h, off, token), daemon=True).start()
        else:
            win32.show_overlay(self.hwnd, x, y, w, h)

    def _slide(self, x, y, w, h, off, token):
        """Ease the opaque window from (x+off) to its resting x over ~0.25s. Bails the moment a newer card (or a hide)
        replaces it, so it never fights whatever is on screen now."""
        frames = 14
        for i in range(1, frames + 1):
            if token != self.shown_at:
                return
            e = 1 - (1 - i / frames) ** 3  # ease-out cubic
            win32.place_overlay(self.hwnd, round(x + off * (1 - e)), y, w, h)
            time.sleep(0.016)
        if token == self.shown_at:
            win32.place_overlay(self.hwnd, x, y, w, h)  # land exactly on the spot

    def hide(self, token=None):
        with self.lock:
            if token is not None and token != self.shown_at:
                return  # a newer card took over while this timer was waiting
            self.card_kind = None
            try:
                if self.hwnd:
                    win32.park_overlay(self.hwnd)  # hide and move off screen, so a stray repaint never lands on the game
                elif self.pw is not None:
                    self.pw.hide()
            except Exception:
                log.exception("hiding the clip card")


def _pulse_test(argv):
    """Release-build check that the clip card really draws its page. Opens the real card window, shows a card and reads
    its pixels: a card that's only its background colour (or white) has no text in it. The card shipped like that twice,
    and nothing caught it because no check ever opened a real WebView2 window. Shows it once the old way (SetWindowPos
    only) for comparison, then the app's way, and saves both pictures next to the JSON report.

    Then proves the opposite with the card's capture exclusion back on: the card is shown the app's way and the screen is
    captured the ways Waver captures it (PIL/GDI, FFmpeg gdigrab, FFmpeg ddagrab where the runner can) - the card's spot
    must look exactly like the desktop with the card hidden. Exclusion is then dropped again and the same capture must
    show the card, so a pass can't come from a card that simply wasn't there."""
    out = Path(argv[0]) if argv else data_dir() / "pulse_test.json"
    report = {"ok": False, "stage": "start"}
    app = None
    try:
        win32.dpi_aware()
        app = App()
        server = Server(app, RES_DIR / "ui")
        app.server = server
        server.start()
        report["fullscreen_state"] = win32.fullscreen_state()
        win32.fullscreen_state = lambda: "normal"   # the runner's own state shouldn't stop the card from showing
        import webview
        card = _make_pulse(webview, app, server.url)
        if card is None:
            raise RuntimeError("the clip card window couldn't be created")
        look = app.settings["pulse"]   # a copy: change it for this check only, nothing is saved
        look.update(enabled=True, style="card", animation="none", position="top-right", monitor="1",
                    show_saving=True, streamer=False, show_thumb=True, show_duration=True, storage_warning=False)
        card.cfg = lambda: look

        def measure(tag):
            from PIL import ImageGrab
            time.sleep(1.8)
            r = win32.window_rect(card.hwnd)
            inset = 18  # stay inside the rounded corners, where the desktop shows through
            box = (r["x"] + inset, r["y"] + inset, r["x"] + r["w"] - inset, r["y"] + r["h"] - inset)
            img = ImageGrab.grab(bbox=box)
            img.save(out.with_name(f"pulse_{tag}.png"))
            px = list(img.convert("RGB").getdata())
            bright = sum(1 for p in px if sum(p) > 450) / max(1, len(px))   # light text on the dark card
            return {"rect": r, "bright": round(bright, 4), "colours": len(set(px)), "visible": bool(win32.user32.IsWindowVisible(card.hwnd))}

        def grabs(rect, tag):
            """The card's spot, captured the ways Waver captures a screen. None for a way this PC can't do."""
            from PIL import Image, ImageGrab
            from . import ffmpeg_tools
            box = (rect["x"], rect["y"], rect["x"] + rect["w"] // 2 * 2, rect["y"] + rect["h"] // 2 * 2)
            shots = {"imagegrab": ImageGrab.grab(bbox=box, all_screens=True).convert("RGB")}
            mon = win32.monitors()[0]   # look["monitor"] = "1": the card is on the main screen, ddagrab output 0
            for way, src, hw in (("gdigrab", ffmpeg_tools.gdi_source(rect, 10), False),   # Waver's compatibility capture
                                 ("ddagrab", ffmpeg_tools.screen_source(0, 10), True)):   # Waver's normal screen capture
                f = out.with_name(f"pulse_hidden_{way}_{tag}.png")
                f.unlink(missing_ok=True)
                img = None
                if (way != "ddagrab" or app.ff.has_ddagrab) and app.ff.grab_frame(src, f, height=0, hw=hw):
                    img = Image.open(f).convert("RGB")
                    if way == "ddagrab":   # the whole monitor: cut out the card's spot
                        img = img.crop((box[0] - mon["x"], box[1] - mon["y"], box[2] - mon["x"], box[3] - mon["y"]))
                shots[way] = img
            shots["imagegrab"].save(out.with_name(f"pulse_hidden_imagegrab_{tag}.png"))
            return shots

        def changed(a, b):
            """Share of pixels that differ clearly between two pictures of the same spot (the card's text is far
            brighter than anything behind it, so a visible card changes well over 1% of them)."""
            if a is None or b is None or a.size != b.size:
                return None
            from PIL import ImageChops
            d = ImageChops.difference(a, b).getdata()
            return round(sum(1 for p in d if sum(p) > 60) / max(1, len(d)), 4)

        def hidden_check(clip, rect):
            res = {"ok": False}
            card.hide()
            time.sleep(1.0)
            before = grabs(rect, "before")                      # the desktop with no card
            del card._hidden_from_captures                      # back to the app's own rule: shown only if excluded
            card.event("clip_saved", clip)
            time.sleep(1.8)
            res["visible"] = bool(win32.user32.IsWindowVisible(card.hwnd))
            res["rect"] = win32.window_rect(card.hwnd)
            res["affinity"] = win32.display_affinity(card.hwnd)
            res["applied"] = dict(card.applied)
            during = grabs(rect, "during")                      # card on screen, left out of captures
            win32.allow_capture(card.hwnd)
            time.sleep(0.6)
            control = grabs(rect, "control")                    # same card, capturable: must show up
            card.hide()
            ways = {}
            for way in ("imagegrab", "gdigrab", "ddagrab"):
                hid, shown = changed(during.get(way), before.get(way)), changed(control.get(way), before.get(way))
                if hid is None or shown is None:
                    ways[way] = {"available": False}
                    continue
                ways[way] = {"available": True, "changed_hidden": hid, "changed_shown": shown,
                             "ok": hid < 0.002 and shown > 0.01}
            res["ways"] = ways
            avail = [v for v in ways.values() if v.get("available")]
            # A capture way proves something only if it can see the card at all (the capturable "control" changed).
            # On the CI runner even the capturable card didn't show up in screen grabs, so the pixels can't decide
            # there: then the result rests on Windows reporting the exclusion back, and says so ("pixels": False).
            seen = [v for v in avail if v["changed_shown"] > 0.01]
            leaked = any(v["changed_hidden"] >= 0.002 and v["changed_shown"] > 0.01 for v in avail)
            res["pixels"] = bool(seen)
            res["ok"] = (res["visible"] and res["rect"] == rect and res["affinity"] == win32.WDA_EXCLUDEFROMCAPTURE
                         and not leaked and all(v["changed_hidden"] < 0.002 for v in seen))
            return res

        def drive():
            try:
                report["stage"] = "loading"
                t0 = time.time()
                while time.time() - t0 < 60 and not (card.pw is not None and card._hwnd()):
                    time.sleep(0.5)
                if not card.hwnd:
                    raise RuntimeError("the clip card window never got a handle")
                while time.time() - t0 < 60 and not server.has_clients():
                    time.sleep(0.3)
                report["page_connected"] = server.has_clients()
                win32.allow_capture(card.hwnd)
                # these first two looks read the card's own pixels, so keep it capturable while they show it
                card._hidden_from_captures = lambda: win32.allow_capture(card.hwnd) or True
                clip = {"game": "Pulse Check", "entries": [{"id": "none", "duration": 42, "game": "Pulse Check"}], "failed": []}
                report["stage"] = "old way"
                real_show = win32.show_overlay
                win32.show_overlay = win32.show_overlay_legacy
                try:
                    card.event("clip_saved", clip)
                    report["old_way"] = measure("old")
                finally:
                    win32.show_overlay = real_show
                card.hide()
                time.sleep(0.8)
                report["stage"] = "app way"
                card.event("clip_saved", clip)
                report["app_way"] = measure("app")
                a = report["app_way"]
                draws = a["visible"] and a["bright"] > 0.004 and a["colours"] > 12
                report["stage"] = "left out of captures"
                report["capture"] = hidden_check(clip, a["rect"])
                report["ok"] = bool(draws and report["capture"]["ok"])
                report["stage"] = "done"
            except Exception as e:
                log.exception("clip card check")
                report["error"] = f"{e.__class__.__name__}: {e}"
            finally:
                out.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
                try:
                    card.pw.destroy()
                except Exception:
                    pass

        webview.start(drive, storage_path=str(data_dir() / "webview"), private_mode=False)
    except Exception as e:
        log.exception("clip card check")
        report["error"] = f"{e.__class__.__name__}: {e}"
        out.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    return 0 if report.get("ok") else 1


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
    if "--pulse-test" in sys.argv:  # release build: open the real clip card and prove it draws its text
        return _pulse_test(sys.argv[sys.argv.index("--pulse-test") + 1:])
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
