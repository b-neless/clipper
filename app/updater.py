"""Auto-update from GitHub.

Installed app (Waver.exe): every push to main makes the release workflow publish a new installer
(Waver-Setup.exe + its SHA-256) as a GitHub release. Waver downloads it in the background, checks the
hash, and installs it silently when you click "Restart to update" or the next time Waver opens.
It never installs in the middle of a recording.

Source copy (python clipper.py): new commits on main are downloaded as a zip before the app starts.
A git checkout (has .git) is never touched - that's a developer copy.
"""

import hashlib
import io
import json
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import PurePosixPath

from . import BUILD, GITHUB_BRANCH, GITHUB_REPO, VERSION
from .util import APP_DIR, FROZEN, IS_WIN, data_dir

log = logging.getLogger("updater")

VERSION_FILE = APP_DIR / ".version"
API = f"https://api.github.com/repos/{GITHUB_REPO}"


def _get(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "Waver-updater",
                                               "Accept": "application/vnd.github+json"})
    token = os.environ.get("CLIPPER_GITHUB_TOKEN")  # only needed if the repo is ever made private
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def installed():
    try:
        return json.loads(VERSION_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}


def is_dev_checkout():
    return (APP_DIR / ".git").exists()


def auto_update_enabled():
    try:
        return json.loads((data_dir() / "settings.json").read_text(encoding="utf-8")).get("auto_update", True)
    except (FileNotFoundError, ValueError):
        return True


def latest():
    data = json.loads(_get(f"{API}/commits/{GITHUB_BRANCH}"))
    return {"sha": data["sha"], "message": data["commit"]["message"].splitlines()[0][:120],
            "date": data["commit"]["committer"]["date"]}


def check():
    """What the app shows in Settings → Updates."""
    if FROZEN:
        return check_release()
    cur = installed()
    status = {"repo": GITHUB_REPO, "current": cur.get("sha", "")[:7] or "unknown",
              "installed_at": cur.get("date"), "dev": is_dev_checkout(), "available": False,
              "latest": None, "message": None, "error": None, "checked_at": time.time()}
    try:
        new = latest()
        status["latest"], status["message"] = new["sha"][:7], new["message"]
        status["available"] = new["sha"] != cur.get("sha") and not status["dev"]
    except Exception as e:
        status["error"] = f"Couldn't reach GitHub ({e.__class__.__name__})"
    return status


def apply(sha):
    """Download that commit of the repo and install it over this folder."""
    raw = _get(f"{API}/zipball/{sha}", timeout=90)
    files = {}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        for info in z.infolist():
            if info.is_dir() or "/" not in info.filename:
                continue
            rel = info.filename.split("/", 1)[1]
            p = PurePosixPath(rel)
            if not rel or p.is_absolute() or ".." in p.parts or p.parts[0] == ".git":
                continue
            files[rel] = z.read(info)
    if "clipper.py" not in files or "app/main.py" not in files:
        raise ValueError("The download doesn't look like Waver - not installing it")
    for rel, content in files.items():  # refuse an update with broken Python in it
        if rel.endswith(".py"):
            compile(content, rel, "exec")
    old = set(installed().get("files", []))
    for rel, content in files.items():
        target = APP_DIR / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".new")
        tmp.write_bytes(content)
        os.replace(tmp, target)
    for rel in old - set(files):  # files deleted from the repo
        try:
            (APP_DIR / rel).unlink()
        except OSError:
            pass
    VERSION_FILE.write_text(json.dumps({"sha": sha, "files": sorted(files),
                                        "date": datetime.now(timezone.utc).isoformat(timespec="seconds")}),
                            encoding="utf-8")
    log.info("updated to %s (%d files)", sha[:7], len(files))


def startup_update(say=print):
    """Install the newest version if there is one. Returns True if something was installed."""
    if FROZEN or is_dev_checkout() or not auto_update_enabled():
        return False
    try:
        new = latest()
        if new["sha"] == installed().get("sha"):
            return False
        say(f"Updating Waver: {new['message']}")
        apply(new["sha"])
        return True
    except Exception as e:
        log.warning("update skipped: %s", e)
        say(f"(Update skipped: {e.__class__.__name__})")
        return False


# ------------------------------------------------------------------ installed app: GitHub releases
UPDATES = data_dir() / "updates"
SETUP_NAME = "Waver-Setup.exe"


def _build_of(tag):
    """v2.1.57 -> 57 (the release workflow's run number)."""
    try:
        return int(str(tag).lstrip("v").split(".")[-1])
    except ValueError:
        return 0


def latest_release():
    rel = json.loads(_get(f"{API}/releases/latest"))
    assets = {a["name"]: a for a in rel.get("assets", [])}
    setup, digest = assets.get(SETUP_NAME), assets.get(SETUP_NAME + ".sha256")
    if not setup or not digest:
        raise ValueError("The newest release has no installer yet")
    return {"tag": rel["tag_name"], "build": _build_of(rel["tag_name"]), "version": rel["tag_name"].lstrip("v"),
            "message": next((l.strip() for l in (rel.get("body") or "").splitlines() if l.strip()), rel.get("name") or rel["tag_name"])[:120],
            "notes": (rel.get("body") or "")[:2000],
            "url": setup["browser_download_url"], "size": setup.get("size", 0), "sha_url": digest["browser_download_url"]}


def pending():
    """A downloaded, verified installer that's newer than this build, if any."""
    try:
        info = json.loads((UPDATES / "pending.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return None
    path = UPDATES / info.get("file", "")
    if info.get("build", 0) <= BUILD or not path.is_file() or _sha256(path) != info.get("sha256"):
        return None
    return info


def check_release():
    status = {"repo": GITHUB_REPO, "current": VERSION, "build": BUILD, "dev": False, "available": False,
              "ready": False, "latest": None, "message": None, "error": None, "checked_at": time.time(), "installed": True}
    try:
        rel = latest_release()
        status.update(latest=rel["version"], message=rel["message"], notes=rel["notes"], size=rel["size"])
        status["available"] = rel["build"] > BUILD
        p = pending()
        status["ready"] = bool(p and p["build"] >= rel["build"])
    except Exception as e:
        status["error"] = f"Couldn't check for updates ({e.__class__.__name__})"
        p = pending()
        if p:
            status.update(available=True, ready=True, latest=p["version"], message=p.get("message"))
    return status


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


_download_lock = threading.Lock()


def download_release(progress=None, force=False):
    """Download the newest installer and verify it against the published SHA-256. Returns pending info.

    One download at a time: the background check and an Update click used to download into the same file
    together and fail with "being used by another process".
    """
    with _download_lock:
        return _download_release(progress, force)


def _download_release(progress, force):
    rel = latest_release()
    if rel["build"] <= BUILD and not force:
        return None
    p = pending()
    if p and p["build"] == rel["build"]:
        return p
    UPDATES.mkdir(parents=True, exist_ok=True)
    expected = _get(rel["sha_url"]).decode("utf-8", "ignore").split()[0].strip().lower()
    if len(expected) != 64:
        raise ValueError("The release's checksum file is malformed")
    target = UPDATES / f"Waver-Setup-{rel['version']}.exe"
    part = target.with_suffix(".part")
    req = urllib.request.Request(rel["url"], headers={"User-Agent": "Waver-updater"})
    h, done = hashlib.sha256(), 0
    with urllib.request.urlopen(req, timeout=60) as r, open(part, "wb") as f:
        while True:
            block = r.read(1 << 20)
            if not block:
                break
            f.write(block)
            h.update(block)
            done += len(block)
            if progress:
                progress(done, rel["size"])
    if h.hexdigest() != expected:
        part.unlink(missing_ok=True)
        raise ValueError("The downloaded installer didn't match its checksum, so it was thrown away")
    os.replace(part, target)
    for old in UPDATES.glob("Waver-Setup-*.exe"):  # keep only the newest
        if old != target:
            old.unlink(missing_ok=True)
    info = {"file": target.name, "build": rel["build"], "version": rel["version"], "message": rel["message"],
            "sha256": expected, "downloaded": time.time(), "attempts": 0, "repair": force and rel["build"] <= BUILD}
    (UPDATES / "pending.json").write_text(json.dumps(info), encoding="utf-8")
    log.info("update %s downloaded and verified", rel["version"])
    return info


def launch_installer(info, relaunch=True, to_tray=False):
    """Start the verified installer silently. The caller must exit right after so files can be replaced."""
    path = UPDATES / info["file"]
    if _sha256(path) != info["sha256"]:
        raise ValueError("The update file changed on disk; download it again")
    info["attempts"] = info.get("attempts", 0) + 1
    (UPDATES / "pending.json").write_text(json.dumps(info), encoding="utf-8")
    args = [str(path), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-", f"/RELAUNCH={(2 if to_tray else 1) if relaunch else 0}"]
    flags = 0x00000008 | 0x00000200 if IS_WIN else 0  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(args, close_fds=True, creationflags=flags)
    log.info("installer started for %s", info["version"])


def install_test(installer):
    """Release-build check: start a given installer exactly the way an update does, from a running Waver."""
    UPDATES.mkdir(parents=True, exist_ok=True)
    target = UPDATES / "Waver-Setup-test.exe"
    shutil.copyfile(installer, target)
    info = {"file": target.name, "build": BUILD, "version": "test", "sha256": _sha256(target), "attempts": 0}
    launch_installer(info, relaunch=False)


def startup_install():
    """At launch of the installed app: if a verified newer installer is waiting, run it and return True."""
    if not FROZEN or not auto_update_enabled() or "--no-update" in sys.argv:
        return False
    info = pending()
    if not info or info.get("attempts", 0) >= 2:  # don't loop if an install keeps failing
        return False
    try:
        launch_installer(info)
        return True
    except Exception as e:
        log.warning("couldn't start the update: %s", e)
        return False


def clear_installed():
    """After an update has installed, tidy the downloads folder."""
    p = UPDATES / "pending.json"
    try:
        info = json.loads(p.read_text(encoding="utf-8"))
        if info.get("build", 0) <= BUILD:
            (UPDATES / info["file"]).unlink(missing_ok=True)
            p.unlink(missing_ok=True)
    except (FileNotFoundError, ValueError, KeyError):
        pass
