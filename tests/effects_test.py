"""Effects track: add an effect from the Effects panel, check the preview draws it and the export frame matches the paused
preview, and that two effects can overlap. Needs Playwright and Chrome (WAVER_CHROME). Run: python tests/effects_test.py"""
import json, os, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
CHROME = os.environ.get("WAVER_CHROME", "/usr/bin/google-chrome")
SHOTS = ROOT / "tests" / "shots"; SHOTS.mkdir(exist_ok=True)
tmp = Path(tempfile.mkdtemp()); (tmp / "Waver").mkdir()
(tmp / "Waver" / "settings.json").write_text(json.dumps({"clips_dir": str(tmp / "clips"), "clip_seconds": 10, "fps": 30, "screens": [0],
                                                          "ui": {"onboarded": True}, "settings_version": 4}))
env = dict(os.environ, XDG_CONFIG_HOME=str(tmp), CLIPPER_NO_BROWSER="1")
app = subprocess.Popen([sys.executable, str(ROOT / "clipper.py"), "--app"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
inst = tmp / "Waver" / "instance.json"
for _ in range(150):
    time.sleep(0.2)
    if inst.exists():
        break
url = json.loads(inst.read_text())["url"]
fails, errors = [], []


def api(name, **k):
    req = urllib.request.Request(url + "api/" + name, data=json.dumps(k).encode(), method="POST", headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=60).read())["result"]


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name, detail)
    if not ok:
        fails.append(name)


def small(path):
    return np.asarray(Image.open(path).convert("RGB").resize((320, 180), Image.BILINEAR)).astype(float)


time.sleep(13); api("clip_now")
for _ in range(120):
    time.sleep(0.5)
    items = [e for e in api("library")["items"] if e["kind"] == "clip"]
    if items:
        break
clip = items[0]
try:
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, args=["--autoplay-policy=no-user-gesture-required", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
        pg = b.new_page(viewport={"width": 1440, "height": 900})
        pg.on("console", lambda m: errors.append(f"{m.type}: {m.text}") if m.type == "error" else None)
        pg.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        pg.goto(url); pg.wait_for_timeout(1500)
        pg.evaluate(f"setTimeout(() => openEditor('{clip['id']}'), 0)")
        pg.wait_for_function("Ed.a && !Ed.loading && FX.cat", timeout=60000); pg.wait_for_timeout(800)
        fps = pg.evaluate("trFps()")
        check("effects catalogue loaded", pg.evaluate("FX.cat.effects.length") >= 15, str(pg.evaluate("FX.cat.effects.length")))
        pg.evaluate("seek(1)"); pg.click(".tabs [data-tab=fx]"); pg.wait_for_timeout(500)
        pg.click('#insp .tr-tile[data-tr="fx_vignette"]'); pg.wait_for_timeout(600)
        e = pg.evaluate("Ed.effects[0]")
        check("clicking a tile adds the effect at the playhead", e and e["effect"] == "fx_vignette" and abs(e["start"] - 1) < 0.05, json.dumps(e))
        pg.evaluate("Ed.effects[0].params = {amount: 1}; Ed.effects[0].end = 4; changed()")
        pg.click('#insp .tr-tile[data-tr="fx_rgb"]'); pg.wait_for_timeout(400)
        pg.evaluate("Ed.effects[1].start = 2; Ed.effects[1].end = 5; Ed.effects[1].params = {amount: 0.02}; Ed.sel = null; changed(); renderTL()")
        check("both effects show on the timeline tracks", pg.evaluate("document.querySelectorAll('.lane[data-lane=ov] .blk.fx').length") == 2)
        T = 2 + 9 / fps
        pg.evaluate(f"pause(); seek({T})"); pg.wait_for_timeout(1500)
        check("the preview draws the effects", pg.evaluate("FX.shown && !FX.canvas.hidden"))
        prev = SHOTS / "fx_preview.png"; pg.locator("#ed-box").screenshot(path=str(prev))
        pg.screenshot(path=str(SHOTS / "fx_panel.png"))
        pg.evaluate("seek(6)"); pg.wait_for_timeout(800)
        check("outside its stretch the effect is gone", pg.evaluate("!FX.shown"))
        pg.evaluate("Ed.exp.resolution = 'source'; startExport()")
        pg.wait_for_function("Ed.job && Ed.job.state === 'running'", timeout=60000)
        pg.wait_for_function("Ed.job && ['done','error'].includes(Ed.job.state)", timeout=400000)
        j = json.loads(pg.evaluate("JSON.stringify({s: Ed.job.state, e: Ed.job.error, path: Ed.job.path})"))
        check("export finished", j["s"] == "done", j["e"] or "")
        exp, plain = SHOTS / "fx_export.png", SHOTS / "fx_plain.png"
        n = int(round(T * fps))
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", j["path"], "-vf", f"select=eq(n\\,{n})", "-frames:v", "1", str(exp)], check=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(tmp / "clips" / clip["path"]), "-vf", f"select=eq(n\\,{n})", "-frames:v", "1", str(plain)], check=True)
        P, E, S = small(prev), small(exp), small(plain)
        d_match, d_plain = np.abs(P - E).mean(), np.abs(S - E).mean()
        check("export frame matches the paused preview", d_match < d_plain / 2, f"preview vs export {d_match:.1f}, export vs no effect {d_plain:.1f}")
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", j["path"]], capture_output=True, text=True).stdout)
        check("the edit keeps its length", abs(dur - pg.evaluate("finalLength()")) < 0.1, f"{dur:.2f}s")
        b.close()
finally:
    app.terminate(); app.wait(15)
print("console errors:", errors[:6])
print("FAILED:" if fails else "ALL PASSED", fails)
sys.exit(1 if fails else 0)
