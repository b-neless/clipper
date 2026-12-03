"""Auto-update from GitHub: when new commits land on the main branch, download and install them.

Runs before the app starts (so files are never swapped while the app is open). While the
app is running it only checks, and shows an "Update ready" button that restarts into it.
A folder that's a git checkout (has .git) is never touched - that's a developer copy.
"""

import io
import json
import logging
import os
import time
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import PurePosixPath

from . import GITHUB_BRANCH, GITHUB_REPO
from .util import APP_DIR, data_dir

log = logging.getLogger("updater")

VERSION_FILE = APP_DIR / ".version"
API = f"https://api.github.com/repos/{GITHUB_REPO}"


def _get(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "Clipper-updater",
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
        raise ValueError("The download doesn't look like Clipper - not installing it")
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
    if is_dev_checkout() or not auto_update_enabled():
        return False
    try:
        new = latest()
        if new["sha"] == installed().get("sha"):
            return False
        say(f"Updating Clipper: {new['message']}")
        apply(new["sha"])
        return True
    except Exception as e:
        log.warning("update skipped: %s", e)
        say(f"(Update skipped: {e.__class__.__name__})")
        return False
