"""Waver Health: quick checks that everything Waver needs is present and actually works.

Used three ways:
- `Waver.exe --self-test result.json` in the release workflow, so a broken build is never published;
- Settings → About & help → Check Waver's health;
- the first step of Recording Doctor.
Every check runs the real thing (imports the module, runs FFmpeg, encodes and decodes a test clip).
"""

import importlib
import json
import logging
import os
import sys
import tempfile
import time
from pathlib import Path

from . import BUILD, VERSION
from .util import FROZEN, IS_WIN, RES_DIR, data_dir, run

log = logging.getLogger("health")

MODULES = [("webview", "App window"), ("psutil", "Performance numbers"), ("numpy", "Transitions in exports")]
if IS_WIN:
    MODULES += [("pyaudiowpatch", "Microphone capture"), ("pystray", "Tray icon"), ("PIL", "Images and icons")]


def _check(results, name, ok, detail="", fix=""):
    results.append({"name": name, "ok": bool(ok), "detail": str(detail)[:400], "fix": fix})
    return ok


def _text_check(results):
    """Draw a rotated text the way exports draw moved, scaled or rotated text."""
    try:
        import tempfile
        from . import editor, textrender
        if not textrender.available():
            return _check(results, "Text drawing", False, "Pillow is missing: moved or rotated text exports without rotation", "Repair Waver")
        font = next((f for f in editor.FONTS["bold"] if Path(f).exists()), None)
        with tempfile.TemporaryDirectory() as d:
            size = textrender.render({"text": "GG", "size": 8, "scale": 1, "rot": 30}, 1920, 1080, font, Path(d) / "t.png")
            textrender.render_frame({"text": "GG", "size": 8, "x": 0.5, "y": 0.5}, 640, 360, font, "in_letterdrop", 0.5, 0, Path(d) / "a.png")
            framed = (Path(d) / "a.png").stat().st_size > 200
            styled = textrender.render({"text": "GG", "size": 8, "color": "#fff07a", "style": {"o2": "#ffffff", "shadow": "#000000", "glow": "#ff6a00",
                                                                                           "fill2": "#ff3b1a"}}, 1280, 720, font, Path(d) / "s.png")
            from . import stickers
            stickers.ensure(Path(d) / "stickers", font)
            drawn = len(list((Path(d) / "stickers").glob("*.png")))
        ok = bool(size) and size[0] > 40 and size[1] > 40 and framed and bool(styled) and styled[0] > size[0] * 0.3 and drawn == len(stickers.STICKERS)
        return _check(results, "Text drawing", ok, f"rotated text {size[0]}x{size[1]}, an animated frame, a styled text {styled[0]}x{styled[1]} "
                      f"and {drawn} stickers with {Path(font).name if font else 'the default font'}", "Repair Waver")
    except Exception as e:
        return _check(results, "Text drawing", False, e, "Repair Waver")


def _transition_check(results):
    """Render one frame of the Waver wave transition, the way exports do."""
    try:
        from . import transitions
        if transitions.np is None:
            return _check(results, "Transitions render", False, "numpy is missing", "Repair Waver")
        np = transitions.np
        a = np.zeros((36, 64, 3), np.float32)
        b = np.ones((36, 64, 3), np.float32)
        f = transitions.render_frame("signature", {}, a, b, 0.5, workers=1)
        ok = f.shape == (36, 64, 3) and 0.2 < float(f.mean()) < 0.9
        return _check(results, "Transitions render", ok, f"{len(transitions.CATALOGUE)} transitions, test frame mean {float(f.mean()):.2f}", "Repair Waver")
    except Exception as e:
        return _check(results, "Transitions render", False, e, "Repair Waver")


def checks(ff=None, encode=True):
    from .ffmpeg_tools import FFmpeg

    results = []
    for mod, label in MODULES:
        try:
            importlib.import_module(mod)
            _check(results, label, True, mod)
        except Exception as e:
            if FROZEN:  # the installed app must contain every module
                _check(results, label, False, f"{mod}: {e}", "Repair Waver")
            else:       # a source copy works without the optional ones (e.g. opens in the browser)
                _check(results, label, True, f"{mod} isn't installed in this developer copy (optional)")
    ui = RES_DIR / "ui"
    _transition_check(results)
    _text_check(results)
    _check(results, "Interface files", (ui / "index.html").exists() and (ui / "js" / "editor.js").exists(), ui, "Repair Waver")
    try:
        probe = data_dir() / ".write-test"
        probe.write_text("ok")
        probe.unlink()
        _check(results, "Settings folder can be written", True, data_dir())
    except OSError as e:
        _check(results, "Settings folder can be written", False, e, "Check that your user folder isn't read-only")
    ff = ff or FFmpeg()
    if not _check(results, "Video engine (FFmpeg)", ff.ok, ff.path or "missing", "Repair Waver"):
        return results
    _check(results, "Video engine version", True, ff.version)
    _check(results, "Media inspector (FFprobe)", bool(ff.probe_path), ff.probe_path or "missing", "Repair Waver")
    if IS_WIN:
        _check(results, "Screen capture (Desktop Duplication)", ff.has_ddagrab, "ddagrab", "Repair Waver")
        _check(results, "Window capture (Windows.Graphics.Capture)", ff.has_gfxcapture, "gfxcapture", "Repair Waver")
        _check(results, "Resizing on the graphics card", ff.has_scale_d3d11, "scale_d3d11", "Repair Waver")
    _check(results, "Software encoder (x264)", "libx264" in ff.built, "libx264", "Repair Waver")
    if encode:
        _encode_test(results, ff)
    return results


def _encode_test(results, ff):
    """Encode 2 s of test picture + tone, then inspect and decode it: proves recording output is playable."""
    out = Path(tempfile.gettempdir()) / f"waver-health-{os.getpid()}.mp4"
    started = time.time()
    r = run([ff.path, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=60",
             "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", "2", "-c:v", "libx264",
             "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", str(out)], timeout=120)
    took = time.time() - started
    if not _check(results, "Test recording encodes", r.returncode == 0 and out.exists(),
                  r.stderr.decode(errors="ignore")[-300:] or f"{took:.1f}s", "Repair Waver"):
        return
    info = ff.probe(out)
    good = info.get("video") and len(info.get("audio", [])) == 1 and abs(info.get("duration", 0) - 2) < 0.2
    _check(results, "Test recording plays back", good,
           f"{info.get('width')}x{info.get('height')}, {info.get('duration', 0):.2f}s, {len(info.get('audio', []))} audio track(s)")
    d = run([ff.path, "-hide_banner", "-loglevel", "error", "-i", str(out), "-f", "null", "-"], timeout=120)
    _check(results, "Test recording decodes cleanly", d.returncode == 0, d.stderr.decode(errors="ignore")[-300:] or "no errors")
    out.unlink(missing_ok=True)


def summary(results):
    bad = [r for r in results if not r["ok"]]
    return {"ok": not bad, "version": VERSION, "build": BUILD, "installed": FROZEN, "checked_at": time.time(),
            "results": results, "problems": len(bad)}


def _startup_entry_test():
    """Release build only: write, read back and remove a throwaway sign-in entry (the Waver one is left alone)."""
    from . import win32
    results, cmd = [], '"C:\\Program Files\\Waver\\Waver.exe" --minimized'
    try:
        win32.set_start_with_windows(True, cmd, name="WaverSelfTest")
        wrote = win32.start_with_windows_command("WaverSelfTest")
        win32.set_start_with_windows(False, cmd, name="WaverSelfTest")
        gone = win32.start_with_windows_command("WaverSelfTest") is None
        _check(results, "Start with Windows entry", wrote == cmd and gone, f"wrote {wrote!r}, removed {gone}")
    except Exception as e:
        _check(results, "Start with Windows entry", False, e)
    return results


def _overlay_test():
    """Windows: make two throwaway windows into clip cards (one plain, one see-through like the real card) and check what
    Windows reports: tool window (no taskbar button, not in Alt+Tab), never activated, on top, left out of captures."""
    import ctypes
    from ctypes import wintypes
    from . import win32
    results = []
    u = win32.user32
    u.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int, ctypes.c_int,
                                  ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
    u.CreateWindowExW.restype = wintypes.HWND
    u.DestroyWindow.argtypes = [wintypes.HWND]
    for name, layered in (("plain", False), ("see-through", True)):
        hwnd = None
        try:
            hwnd = u.CreateWindowExW(0x80000 if layered else 0, "STATIC", "Waver card test", 0x80000000, 40, 40, 380, 104, None, None, None, None)  # WS_POPUP
            if not hwnd:
                _check(results, f"Clip card window ({name})", False, f"couldn't create a test window ({ctypes.get_last_error()})")
                continue
            if layered:
                u.SetLayeredWindowAttributes.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_ubyte, wintypes.DWORD]
                u.SetLayeredWindowAttributes(hwnd, 0, 255, 0x2)
            fg_before = u.GetForegroundWindow()
            applied = win32.make_overlay(hwnd)
            win32.show_overlay(hwnd, 40, 40, 380, 104)
            ex = u.GetWindowLongW(hwnd, win32.GWL_EXSTYLE) & 0xFFFFFFFF
            shown = bool(u.IsWindowVisible(hwnd))
            stole = u.GetForegroundWindow() == hwnd
            affinity = win32.display_affinity(hwnd)
            win32.hide_overlay(hwnd)
            hidden = not u.IsWindowVisible(hwnd)
            bits = {"tool window": bool(ex & win32.WS_EX_TOOLWINDOW), "no-activate": bool(ex & win32.WS_EX_NOACTIVATE),
                    "on top": bool(ex & win32.WS_EX_TOPMOST), "no app window": not ex & win32.WS_EX_APPWINDOW,
                    "click-through": bool(ex & win32.WS_EX_TRANSPARENT)}
            need = ["tool window", "no-activate", "on top", "no app window"] + (["click-through"] if layered else [])
            capture = {0x11: "left out of captures", 0x1: "blacked out in captures", 0: "visible in captures (Windows too old)"}.get(affinity, str(affinity))
            ok = all(bits[k] for k in need) and shown and hidden and not stole
            _check(results, f"Clip card window ({name})", ok,
                   f"{', '.join(k for k, v in bits.items() if v)}; shown {shown}, took focus {stole}, hid {hidden}; {capture}; "
                   f"focus before {bool(fg_before)}; {applied.get('excluded_from_capture')}")
        except Exception as e:
            _check(results, f"Clip card window ({name})", False, e)
        finally:
            if hwnd:
                u.DestroyWindow(hwnd)
    try:
        mons = win32.monitors()
        _check(results, "Screens for the clip card", bool(mons), "; ".join(f"{m['w']}x{m['h']} at {m['scale']:.2f}x, work area {m['work']}" for m in mons)
               + f"; full screen: {win32.fullscreen_state()}")
    except Exception as e:
        _check(results, "Screens for the clip card", False, e)
    return results


def main(argv):
    """`--self-test [path]`: writes the report as JSON (stdout isn't available in the windowed app)."""
    results = checks()
    if IS_WIN:
        results += _startup_entry_test()
        results += _overlay_test()
    report = summary(results)
    text = json.dumps(report, indent=2)
    if argv:
        Path(argv[0]).write_text(text, encoding="utf-8")
    else:
        try:
            sys.stdout.write(text + "\n")
        except Exception:
            pass
    return 0 if report["ok"] else 1
