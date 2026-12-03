"""Only one Waver runs at a time.

Opening Waver closes every copy that's already running, whatever its version (older Waver builds,
source copies started with `python clipper.py`, and the Clipper 1.x app it grew out of). Each copy is
first asked to quit properly, so a recording in progress is finished and saved; anything still running
after that is closed, along with FFmpeg processes those copies left behind.
"""

import json
import logging
import os
import time
import urllib.request

from .util import IS_WIN, data_dir, no_window, run

log = logging.getLogger("instances")

try:
    import psutil
except ImportError:  # optional; without it only copies that registered an instance file are closed
    psutil = None

APP_EXES = {"waver.exe", "clipper.exe"}
BUFFER_MARKERS = ("waver_buffer", "clipper_buffer")


def _instance_files():
    here = data_dir()
    return [d / "instance.json" for d in (here, here.parent / "Clipper") if (d / "instance.json").exists()]


def _ask_to_quit(url):
    try:
        req = urllib.request.Request(url.rstrip("/") + "/api/quit", data=b"{}", method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=3) as r:
            return json.loads(r.read()).get("ok", False)
    except Exception:
        return False


def _alive(pid):
    if psutil:
        try:
            return psutil.pid_exists(pid) and psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
        except psutil.Error:
            return False
    if IS_WIN:
        r = run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], timeout=10)
        return str(pid) in r.stdout.decode(errors="ignore")
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _own_family():
    """This process, its parents (a source copy's supervisor) and its children: never close these."""
    pids = {os.getpid()}
    if psutil:
        try:
            me = psutil.Process()
            pids |= {p.pid for p in me.parents()}
            pids |= {p.pid for p in me.children(recursive=True)}
        except psutil.Error:
            pass
    else:
        pids.add(os.getppid())
    return pids


def _is_waver(proc):
    info = proc.info
    name = (info.get("name") or "").lower()
    if name in APP_EXES:
        return True
    cmd = " ".join(info.get("cmdline") or []).lower()
    return "python" in name and ("clipper.py" in cmd or "-m app.main" in cmd)


def _is_leftover_ffmpeg(proc):
    info = proc.info
    name = (info.get("name") or "").lower()
    cmd = " ".join(info.get("cmdline") or []).lower()
    return name.startswith("ffmpeg") and any(m in cmd for m in BUFFER_MARKERS)


def _scan(kind):
    if not psutil:
        return []
    out = []
    family = _own_family()
    for p in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            if p.pid not in family and kind(p):
                out.append(p)
        except psutil.Error:
            continue
    return out


def _kill(pid):
    if psutil:
        try:
            proc = psutil.Process(pid)
            for child in proc.children(recursive=True):
                try:
                    child.kill()
                except psutil.Error:
                    pass
            proc.kill()
        except psutil.Error:
            pass
    elif IS_WIN:
        run(["taskkill", "/F", "/T", "/PID", str(pid)], timeout=15)


def hand_off(version, show=True):
    """If this same version of Waver is already running, ask it to show its window (unless `show` is False).

    Returns True when the running copy answered, so this launch should just exit. A copy that's a different
    version, or doesn't answer, is replaced by replace_running() as before."""
    try:
        info = json.loads((data_dir() / "instance.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    pid, url = int(info.get("pid") or 0), info.get("url")
    if not (pid and url) or pid in _own_family() or info.get("version") != version or not _alive(pid):
        return False
    try:
        req = urllib.request.Request(url.rstrip("/") + "/api/show_window", data=json.dumps({"show": bool(show)}).encode(),
                                     method="POST", headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=3) as r:
            return json.loads(r.read()).get("result") is True
    except Exception:
        return False


def replace_running(grace=15.0):
    """Close every other running Waver/Clipper. Returns how many were closed."""
    family = _own_family()
    targets = {}
    for f in _instance_files():
        try:
            info = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        pid = int(info.get("pid") or 0)
        if pid and pid not in family and _alive(pid):
            targets[pid] = info.get("url")
    for p in _scan(_is_waver):
        targets.setdefault(p.pid, None)
    if not targets:
        _close_leftover_ffmpeg()
        return 0
    log.info("closing %d running copies of Waver: %s", len(targets), sorted(targets))
    for pid, url in targets.items():
        if url:
            _ask_to_quit(url)  # lets it finish a recording and save clips first
    end = time.time() + grace
    while time.time() < end and any(_alive(pid) for pid in targets):
        time.sleep(0.25)
    for pid in targets:
        if _alive(pid):
            log.warning("copy %s didn't close in time; ending it", pid)
            _kill(pid)
    _close_leftover_ffmpeg()
    for f in _instance_files():
        try:
            info = json.loads(f.read_text(encoding="utf-8"))
            if int(info.get("pid") or 0) in targets:
                f.unlink()
        except (OSError, ValueError):
            pass
    return len(targets)


def _close_leftover_ffmpeg():
    for p in _scan(_is_leftover_ffmpeg):
        log.info("ending leftover FFmpeg %s", p.pid)
        _kill(p.pid)
