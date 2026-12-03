"""Auto-update against fake GitHub zipballs: install, removal of deleted files, path escapes, syntax-check refusal,
opt-out, dev checkouts and no network. Run from the repo root: python tests/updater_test.py"""
import io, json, os, shutil, sys, tempfile, zipfile
from pathlib import Path
src = Path(__file__).resolve().parents[1]
tmp = Path(tempfile.mkdtemp())
os.environ["XDG_CONFIG_HOME"] = str(tmp / "cfg")
copy = tmp / "installed"; shutil.copytree(src, copy, ignore=shutil.ignore_patterns("__pycache__", ".git", "tests"))
(copy / "app" / "old_file.py").write_text("x = 1\n")
sys.path.insert(0, str(copy))
from app import updater
print("APP_DIR:", updater.APP_DIR, "dev:", updater.is_dev_checkout())

def make_zip(sha, changes, drop=()):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for f in src.rglob("*"):
            if f.is_file() and "__pycache__" not in f.parts:
                rel = f.relative_to(src).as_posix()
                if rel in drop: continue
                z.writestr(f"b-neless-clipper-{sha[:7]}/{rel}", changes.get(rel, f.read_bytes()))
        for rel, data in changes.items():
            if not (src / rel).exists():
                z.writestr(f"b-neless-clipper-{sha[:7]}/{rel}", data)
        z.writestr(f"b-neless-clipper-{sha[:7]}/../evil.txt", b"nope")
    return buf.getvalue()

state = {"sha": "a" * 40, "zip": None}
def fake_get(url, timeout=20):
    if url.endswith("/commits/main"):
        return json.dumps({"sha": state["sha"], "commit": {"message": "Add cool stuff\n\nbody", "committer": {"date": "2026-12-03T14:00:00Z"}}}).encode()
    if "/zipball/" in url:
        return state["zip"]
    raise OSError("unexpected " + url)
updater._get = fake_get

# 1) first run: installs, records files; old_file.py is not ours yet so it stays
state["zip"] = make_zip(state["sha"], {"ui/new.txt": b"hello"})
print("check:", {k: updater.check()[k] for k in ("current", "latest", "available", "message")})
print("startup_update ->", updater.startup_update(say=lambda m: print("  say:", m)))
print("new file:", (copy / "ui/new.txt").read_text(), "| evil escaped?", (tmp / "evil.txt").exists())
print("installed:", updater.installed()["sha"][:7], "check now:", updater.check()["available"])
# 2) second commit removes ui/new.txt -> deleted locally
state["sha"] = "b" * 40; state["zip"] = make_zip(state["sha"], {}, drop=())
print("startup_update 2 ->", updater.startup_update(say=lambda m: None), "| new.txt still there?", (copy / "ui/new.txt").exists())
# 3) broken python in update is refused
state["sha"] = "c" * 40; state["zip"] = make_zip(state["sha"], {"app/core.py": b"def broken(:\n"})
print("broken update ->", updater.startup_update(say=lambda m: print("  say:", m)), "| still on", updater.installed()["sha"][:7])
# 4) auto-update off
(tmp / "cfg" / "Clipper").mkdir(parents=True, exist_ok=True)
(tmp / "cfg" / "Clipper" / "settings.json").write_text(json.dumps({"auto_update": False}))
state["sha"] = "d" * 40; state["zip"] = make_zip(state["sha"], {})
print("auto-update off ->", updater.startup_update(say=lambda m: None))
# 5) dev checkout is never touched
(copy / ".git").mkdir(); (tmp / "cfg" / "Clipper" / "settings.json").write_text("{}")
print("dev checkout ->", updater.startup_update(say=lambda m: None), updater.check()["dev"])
# 6) offline
def offline(url, timeout=20): raise OSError("no network")
updater._get = offline; shutil.rmtree(copy / ".git")
print("offline check:", updater.check()["error"], "| startup ->", updater.startup_update(say=lambda m: print("  say:", m)))
