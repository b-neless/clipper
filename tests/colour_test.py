"""Colour: pick a look and move sliders in the Look panel, then check the export's colours match the preview's.
The browser and the encoder already differ a little on plain video, so the test compares the difference with a look
against the difference without one. Needs Playwright and Chrome (WAVER_CHROME). Run: python tests/colour_test.py"""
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
        pg.wait_for_function("Ed.a && !Ed.loading && COL.cat", timeout=60000); pg.wait_for_timeout(800)
        fps = pg.evaluate("trFps()")
        T = 3 + 4 / fps
        pg.evaluate(f"pause(); seek({T})"); pg.wait_for_timeout(1200)
        plain_prev = SHOTS / "colour_plain_preview.png"; pg.locator("#ed-box").screenshot(path=str(plain_prev))
        pg.click(".tabs [data-tab=look]"); pg.wait_for_timeout(400)
        pg.click('#insp .ta-pick[data-look="cyber"]'); pg.wait_for_timeout(600)
        pg.evaluate("Ed.exp.color.exposure = -0.2; Ed.exp.color.temp = 0.4; Ed.exp.color.fade = 0.3; changed(); COL.refresh()"); pg.wait_for_timeout(1500)
        check("the colour layer is drawn", pg.evaluate("COL.canvas && !COL.canvas.hidden"))
        pg.screenshot(path=str(SHOTS / "colour_panel.png"))
        look_prev = SHOTS / "colour_look_preview.png"; pg.locator("#ed-box").screenshot(path=str(look_prev))
        outs = {}
        for name, setup in (("look", ""), ("plain", "Ed.exp.color = colFromAny({}); changed();")):
            pg.evaluate(setup + "Ed.exp.resolution = 'source'; startExport()")
            pg.wait_for_function("Ed.job && Ed.job.state === 'running'", timeout=60000)
            pg.wait_for_function("Ed.job && ['done','error'].includes(Ed.job.state)", timeout=300000)
            j = json.loads(pg.evaluate("JSON.stringify({s: Ed.job.state, e: Ed.job.error, path: Ed.job.path})"))
            check(f"{name} export finished", j["s"] == "done", j["e"] or "")
            outs[name] = SHOTS / f"colour_{name}_export.png"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", j["path"], "-vf", f"select=eq(n\\,{int(round(T * fps))})", "-frames:v", "1", str(outs[name])], check=True)
        d_base = np.abs(small(plain_prev) - small(outs["plain"])).mean()
        d_look = np.abs(small(look_prev) - small(outs["look"])).mean()
        d_effect = np.abs(small(outs["look"]) - small(outs["plain"])).mean()
        check("the look changes the picture", d_effect > 15, f"{d_effect:.1f}")
        check("export colours match the preview as closely as plain video does", d_look < d_base + 3, f"with look {d_look:.1f}, plain {d_base:.1f}")
        b.close()
finally:
    app.terminate(); app.wait(15)
print("console errors:", errors[:6])
print("FAILED:" if fails else "ALL PASSED", fails)
sys.exit(1 if fails else 0)
