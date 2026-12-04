"""Clip animations in the editor: pick one from the panel, see it in the preview, export it, and check the exported
frame matches what the paused preview showed at the same moment. Needs Playwright and Chrome (WAVER_CHROME).
Run from the repo root: python tests/anim_test.py"""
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
        pg.wait_for_function("Ed.a && !Ed.loading && AN.cat", timeout=60000); pg.wait_for_timeout(800)
        n_in = pg.evaluate("AN.cat.animations.filter(a => a.kind === 'in').length")
        check("animation catalogue loaded", n_in >= 15, f"{n_in} In animations")
        # split at 4 s so there are two parts; select the second and give it an In animation from the panel
        pg.evaluate("seek(4); splitAt(4); Ed.sel = {type: 'piece', i: 1}; renderTL(); renderInspector('part')"); pg.wait_for_timeout(500)
        pg.click("#insp .seg button:has-text('In')"); pg.wait_for_timeout(300)
        pg.click('#insp .tr-tile[data-tr="in_zoomin"]'); pg.wait_for_timeout(2500)
        anim = pg.evaluate("Ed.pieces[1].anim")
        check("picking a tile sets the part's In animation", anim and anim.get("in", {}).get("id") == "in_zoomin", json.dumps(anim))
        pg.screenshot(path=str(SHOTS / "anim_panel.png"))
        fps = pg.evaluate("trFps()")
        t = 4 + 8 / fps                       # frame 8 of the In animation
        pg.evaluate(f"pause(); seek({t})"); pg.wait_for_timeout(1500)
        check("the preview draws the animation", pg.evaluate("AN.shown && !AN.canvas.hidden"))
        prev = SHOTS / "anim_preview_frame.png"
        pg.locator("#ed-box").screenshot(path=str(prev))
        pg.evaluate("seek(5.5)"); pg.wait_for_timeout(1200)
        check("after its length the part plays normally", pg.evaluate("!AN.shown"))
        pg.evaluate("Ed.exp.resolution = 'source'; startExport()")
        pg.wait_for_function("Ed.job && ['done','error'].includes(Ed.job.state)", timeout=300000)
        j = json.loads(pg.evaluate("JSON.stringify({s: Ed.job.state, e: Ed.job.error, path: Ed.job.path})"))
        check("export finished", j["s"] == "done", j["e"] or "")
        exp, plain = SHOTS / "anim_export_frame.png", SHOTS / "anim_export_plain.png"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", j["path"], "-vf", f"select=eq(n\\,{int(round(4 * fps)) + 8})", "-frames:v", "1", str(exp)], check=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(tmp / "clips" / clip["path"]), "-vf", f"select=eq(n\\,{int(round(4 * fps)) + 8})", "-frames:v", "1", str(plain)], check=True)
        P, E, S = small(prev), small(exp), small(plain)
        d_match, d_plain = np.abs(P - E).mean(), np.abs(S - E).mean()
        # the browser's video colours differ a little from the encoder's, so judge against the unanimated frame
        check("export frame matches the paused preview", d_match < d_plain / 3, f"preview vs export {d_match:.1f}, export vs unanimated {d_plain:.1f}")
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", j["path"]], capture_output=True, text=True).stdout)
        check("the edit keeps its length", abs(dur - pg.evaluate("finalLength()")) < 0.1, f"{dur:.2f}s")

        # text animations: a whole-text Pop and a per-letter Drop, compared mid-animation with the export
        pg.evaluate("Ed.pieces[1].anim = null; changed(); seek(1); addText()"); pg.wait_for_timeout(400)
        tid = pg.evaluate("Ed.sel.id")
        T = f"Ed.texts.find(x => x.id === '{tid}')"
        pg.click("#insp .seg button:has-text('In') >> nth=-1"); pg.wait_for_timeout(200)
        pg.click('#insp .ta-pick[data-ta="in_pop"]'); pg.wait_for_timeout(1500)
        check("picking a text animation sets it", pg.evaluate(f"{T}.anim && {T}.anim.in.id") == "in_pop")
        pg.evaluate(f"""Object.assign({T}, {{ text: 'GO GO', color: '#ffffff', x: 0.4, y: 0.45, scale: 1.8, rot: 0, font: 'bold', start: 1, end: 3,
                       anim: {{ in: {{ id: 'in_pop', dur: 0.6 }}, out: {{ id: 'out_letterdrop', dur: 0.6 }} }} }}); Ed.sel = null; changed();""")

        def white_stats(path):
            a = np.asarray(Image.open(path).convert("RGB")).astype(int)
            m = a.min(axis=2) > 225
            ys, xs = np.nonzero(m)
            if len(xs) < 30:
                return None
            return xs.mean() / m.shape[1], ys.mean() / m.shape[0], (len(xs) / m.size) ** 0.5
        frames = {"pop": 1 + 6 / fps, "drop": 3 - 0.6 + 9 / fps}
        shots = {}
        for k, tt in frames.items():
            pg.evaluate(f"pause(); seek({tt})"); pg.wait_for_timeout(1200)
            shots[k] = SHOTS / f"textanim_{k}_preview.png"
            pg.locator("#ed-box").screenshot(path=str(shots[k]))
        pg.evaluate("startExport()")
        pg.wait_for_function("Ed.job && Ed.job.state === 'running'", timeout=60000)
        pg.wait_for_function("Ed.job && ['done','error'].includes(Ed.job.state)", timeout=300000)
        j2 = json.loads(pg.evaluate("JSON.stringify({s: Ed.job.state, e: Ed.job.error, path: Ed.job.path})"))
        check("text animation export finished", j2["s"] == "done", j2["e"] or "")
        for k, tt in frames.items():
            ef = SHOTS / f"textanim_{k}_export.png"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", j2["path"], "-vf", f"select=eq(n\\,{int(round(tt * fps))})", "-frames:v", "1", str(ef)], check=True)
            sp_, se_ = white_stats(shots[k]), white_stats(ef)
            ok = sp_ and se_ and abs(sp_[0] - se_[0]) < 0.02 and abs(sp_[1] - se_[1]) < 0.02 and abs(sp_[2] / se_[2] - 1) < 0.2
            check(f"text {k} animation: export matches the preview", bool(ok), f"preview {sp_} export {se_}")
        b.close()
finally:
    app.terminate(); app.wait(15)
print("console errors:", errors[:6])
print("FAILED:" if fails else "ALL PASSED", fails)
sys.exit(1 if fails else 0)
