"""On-preview text and image handling, and preview-vs-export placement of text.

Drives the real editor with the mouse in preview mode: drag text (with centre snapping), scale from a corner, rotate
from the handle, double-click to type, delete with the ×, undo. Then compares where a white, scaled, rotated text sits
in the preview with where the export draws it (centre, angle and size of its pixels).
Needs Playwright and Chrome (WAVER_CHROME). Run from the repo root: python tests/gizmo_test.py"""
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


def green_stats(img):
    """Centre (fractions), principal-axis angle (degrees, clockwise) and sqrt(area fraction) of the white text pixels."""
    a = np.asarray(img.convert("RGB")).astype(int)
    m = (a.min(axis=2) > 225)
    ys, xs = np.nonzero(m)
    if len(xs) < 50:
        return None
    H, W = m.shape
    cx, cy = xs.mean(), ys.mean()
    cov = np.cov(np.vstack([xs - cx, ys - cy]))
    vals, vecs = np.linalg.eigh(cov)
    vx, vy = vecs[:, np.argmax(vals)]
    ang = np.degrees(np.arctan2(vy, vx))
    ang = (ang + 90) % 180 - 90
    return cx / W, cy / H, ang, (len(xs) / (W * H)) ** 0.5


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
        pg.wait_for_function("Ed.a && !Ed.loading", timeout=60000); pg.wait_for_timeout(800)
        pg.evaluate("seek(2); addText()"); pg.wait_for_timeout(500)
        tid = pg.evaluate("Ed.sel.id")
        T = f"Ed.texts.find(x => x.id === '{tid}')"
        check("new text is free-positioned", pg.evaluate(f"{T}.x === 0.5 && {T}.y === TEXT_SLOTS.bottom"))
        check("selection box shows", pg.evaluate("!$('#gz-box').hidden"))
        pg.screenshot(path=str(SHOTS / "gizmo_selected.png"))

        def el_box(sel):
            return pg.query_selector(sel).bounding_box()

        def centre(sel):
            bb = el_box(sel); return bb["x"] + bb["width"] / 2, bb["y"] + bb["height"] / 2

        frame = el_box("#ed-gizmo")
        # move: drag the text up and left by a known amount
        x0, y0 = centre(f'#ed-text-layer [data-id="{tid}"]')
        pg.mouse.move(x0, y0); pg.mouse.down(); pg.mouse.move(x0 - 60, y0 - 90, steps=8); pg.mouse.up(); pg.wait_for_timeout(200)
        t = pg.evaluate(T)
        check("drag moves the text", abs(t["x"] - (0.5 - 60 / frame["width"])) < 0.01 and abs(t["y"] - (0.86 - 90 / frame["height"])) < 0.01, f"{t['x']:.3f},{t['y']:.3f}")
        # snapping: drag back close to the centre lines
        x0, y0 = centre(f'#ed-text-layer [data-id="{tid}"]')
        tx, ty = frame["x"] + frame["width"] * 0.5 + 4, frame["y"] + frame["height"] * 0.5 - 3
        pg.mouse.move(x0, y0); pg.mouse.down(); pg.mouse.move(tx, ty, steps=10)
        guides = pg.evaluate("[!$('#gz-gv').hidden, !$('#gz-gh').hidden]")
        pg.screenshot(path=str(SHOTS / "gizmo_snap.png"))
        pg.mouse.up(); pg.wait_for_timeout(200)
        t = pg.evaluate(T)
        check("snaps to the centre lines with guides", t["x"] == 0.5 and t["y"] == 0.5 and guides == [True, True], f"{t['x']},{t['y']} guides {guides}")
        # scale from the bottom-right corner
        se = centre("#gz-box .gz-h.se"); cx, cy = frame["x"] + frame["width"] / 2, frame["y"] + frame["height"] / 2
        pg.mouse.move(*se); pg.mouse.down(); pg.mouse.move(cx + (se[0] - cx) * 1.5, cy + (se[1] - cy) * 1.5, steps=8); pg.mouse.up(); pg.wait_for_timeout(200)
        t = pg.evaluate(T)
        check("corner drag scales about the middle", abs(t["scale"] - 1.5) < 0.05 and t["x"] == 0.5, f"scale {t['scale']}")
        # rotate: drag the handle a quarter turn clockwise around the centre, nudged 2° off to test the snap
        rh = centre("#gz-box .gz-rot"); r = ((rh[0] - cx) ** 2 + (rh[1] - cy) ** 2) ** 0.5
        import math
        a0 = math.atan2(rh[1] - cy, rh[0] - cx)
        pg.mouse.move(*rh); pg.mouse.down()
        for k in range(1, 13):
            a = a0 + math.radians(92) * k / 12
            pg.mouse.move(cx + r * math.cos(a), cy + r * math.sin(a))
        badge = pg.evaluate("$('#gz-badge').hidden ? '' : $('#gz-badge').textContent")
        pg.mouse.up(); pg.wait_for_timeout(200)
        t = pg.evaluate(T)
        check("rotate handle turns it and snaps to 90°", t["rot"] == 90, f"rot {t['rot']} badge {badge!r}")
        pg.mouse.move(*centre("#gz-box .gz-rot")); pg.mouse.down()
        a1 = math.atan2(centre("#gz-box .gz-rot")[1] - cy, centre("#gz-box .gz-rot")[0] - cx)
        for k in range(1, 9):
            a = a1 - math.radians(60) * k / 8
            pg.mouse.move(cx + r * math.cos(a), cy + r * math.sin(a))
        pg.mouse.up(); pg.wait_for_timeout(200)
        t = pg.evaluate(T)
        check("free rotation between snaps", abs(t["rot"] - 30) < 1.5, f"rot {t['rot']}")
        pg.screenshot(path=str(SHOTS / "gizmo_rotated.png"))
        # double-click to type
        pg.mouse.dblclick(cx, cy); pg.wait_for_timeout(300)
        check("double-click starts typing on the video", pg.evaluate("!!Ed.textEditing && document.activeElement.isContentEditable"))
        pg.keyboard.type("WAVE 42"); pg.keyboard.press("Escape"); pg.wait_for_timeout(300)
        t = pg.evaluate(T)
        check("typed text replaces it", t["text"] == "WAVE 42", repr(t["text"]))
        check("typing didn't trigger shortcuts", pg.evaluate("Ed.pieces.length") == 1)
        pg.keyboard.press("Control+z"); pg.wait_for_timeout(200)
        check("undo restores the text", pg.evaluate(f"{T}.text") == "Nice shot")
        pg.keyboard.press("Control+y"); pg.wait_for_timeout(200)
        # delete with the × and undo
        pg.evaluate(f"Ed.sel = {{type: 'text', id: '{tid}'}}; renderTL(); renderGizmo()"); pg.wait_for_timeout(150)
        pg.click("#gz-box .gz-del"); pg.wait_for_timeout(200)
        check("× deletes it", pg.evaluate(f"!{T}"))
        pg.keyboard.press("Control+z"); pg.wait_for_timeout(300)
        check("undo brings it back", pg.evaluate(f"!!{T}"))
        # clicking the video away from it clears the selection
        pg.evaluate(f"Ed.sel = {{type: 'text', id: '{tid}'}}; renderTL(); renderGizmo()")
        pg.mouse.click(frame["x"] + 20, frame["y"] + 20); pg.wait_for_timeout(200)
        check("clicking empty video deselects", pg.evaluate("$('#gz-box').hidden && !Ed.sel"))

        # preview vs export: a white text, scaled and rotated, off-centre
        pg.evaluate(f"""Object.assign({T}, {{ text: 'WAVE 42', color: '#ffffff', x: 0.34, y: 0.42, scale: 1.6, rot: 30, font: 'bold', background: false, start: 1, end: 4 }});
                       Ed.sel = null; changed(); seek(2)""")
        pg.wait_for_timeout(1200)
        prev = SHOTS / "gizmo_preview_frame.png"
        pg.locator("#ed-box").screenshot(path=str(prev))
        sp = green_stats(Image.open(prev))
        pg.evaluate("Ed.exp.resolution = 'source'; startExport()")
        pg.wait_for_function("Ed.job && ['done','error'].includes(Ed.job.state)", timeout=300000)
        j = json.loads(pg.evaluate("JSON.stringify({s: Ed.job.state, e: Ed.job.error, path: Ed.job.path})"))
        check("export finished", j["s"] == "done", j["e"] or "")
        exp = SHOTS / "gizmo_export_frame.png"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "2.0", "-i", j["path"], "-frames:v", "1", str(exp)], check=True)
        se_ = green_stats(Image.open(exp))
        print("preview", sp, "\nexport ", se_)
        ok = sp and se_ and abs(sp[0] - se_[0]) < 0.015 and abs(sp[1] - se_[1]) < 0.015 and abs(sp[2] - se_[2]) < 2.5 and abs(sp[3] / se_[3] - 1) < 0.12
        check("export puts the text where the preview shows it", bool(ok))

        # keyframes: add one at 1.2 s, drag the text at 2.8 s (a second keyframe), check the middle and the export
        pg.evaluate(f"""Object.assign({T}, {{ text: 'KEY', color: '#ffffff', x: 0.25, y: 0.3, scale: 1.5, rot: 0, start: 1, end: 4, anim: undefined }}); delete {T}.anim;
                       Ed.sel = {{type: 'text', id: '{tid}'}}; changed(); seek(1.2); renderInspector('text')""")
        pg.wait_for_timeout(600)
        pg.click("#insp .kf-row .btn"); pg.wait_for_timeout(300)
        check("Add keyframe stores one", pg.evaluate(f"({T}.keys || []).length") == 1)
        pg.evaluate("seek(2.8)"); pg.wait_for_timeout(500)
        frame = el_box("#ed-gizmo")   # re-measure: the preview resizes when the timeline gains a track
        x0, y0 = centre(f'#ed-text-layer [data-id="{tid}"]')
        pg.mouse.move(x0, y0); pg.mouse.down(); pg.mouse.move(x0 + frame["width"] * 0.4, y0 + frame["height"] * 0.35, steps=8); pg.mouse.up(); pg.wait_for_timeout(300)
        keys = pg.evaluate(f"{T}.keys")
        check("dragging at another time adds a second keyframe", len(keys) == 2 and abs(keys[1]["x"] - 0.65) < 0.02, json.dumps(keys))
        mid = pg.evaluate(f"kfAt({T}, 2.0)")
        check("between keyframes it eases from one to the other", 0.3 < mid["x"] < 0.6 and abs(mid["x"] - 0.45) < 0.05, f"{mid['x']:.3f}")
        pg.evaluate("Ed.sel = null; renderTL(); seek(2.0)"); pg.wait_for_timeout(1200)
        kf_prev = SHOTS / "kf_preview.png"; pg.locator("#ed-box").screenshot(path=str(kf_prev))
        pg.evaluate("startExport()")
        pg.wait_for_function("Ed.job && Ed.job.state === 'running'", timeout=60000)
        pg.wait_for_function("Ed.job && ['done','error'].includes(Ed.job.state)", timeout=300000)
        jk = json.loads(pg.evaluate("JSON.stringify({s: Ed.job.state, e: Ed.job.error, path: Ed.job.path})"))
        kf_exp = SHOTS / "kf_export.png"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "2.0", "-i", jk["path"], "-frames:v", "1", str(kf_exp)], check=True)
        a_, b_ = green_stats(Image.open(kf_prev)), green_stats(Image.open(kf_exp))
        check("keyframed text exports where the preview shows it", bool(a_ and b_ and abs(a_[0] - b_[0]) < 0.02 and abs(a_[1] - b_[1]) < 0.02), f"{a_} {b_}")
        # text style: pick the Pop preset (pink outer outline) in the Style panel, then compare the outline with the export
        pg.evaluate(f"""Object.assign({T}, {{ text: 'POP', color: '#ffffff', x: 0.5, y: 0.55, scale: 2.4, rot: 0, start: 1, end: 4 }}); delete {T}.keys;
                       Ed.sel = {{type: 'text', id: '{tid}'}}; changed(); seek(2.0); renderInspector('text')""")
        pg.wait_for_timeout(600)
        pg.click('#insp .ts-pick[data-style="Pop"]'); pg.wait_for_timeout(400)
        check("the Pop style preset sets a pink second outline", pg.evaluate(f"({T}.style || {{}}).o2") == "#ff2d95")
        pg.evaluate("Ed.sel = null; renderTL(); seek(2.0)"); pg.wait_for_timeout(1200)
        st_prev = SHOTS / "style_preview.png"; pg.locator("#ed-box").screenshot(path=str(st_prev))
        pg.evaluate("startExport()")
        pg.wait_for_function("Ed.job && Ed.job.state === 'running'", timeout=60000)
        pg.wait_for_function("Ed.job && ['done','error'].includes(Ed.job.state)", timeout=300000)
        js_ = json.loads(pg.evaluate("JSON.stringify({s: Ed.job.state, e: Ed.job.error, path: Ed.job.path})"))
        st_exp = SHOTS / "style_export.png"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "2.0", "-i", js_["path"], "-frames:v", "1", str(st_exp)], check=True)

        def pink(path):
            a = np.asarray(Image.open(path).convert("RGB").resize((640, 360))).astype(int)
            m = (abs(a[..., 0] - 255) < 45) & (abs(a[..., 1] - 45) < 50) & (abs(a[..., 2] - 149) < 50)
            ys, xs = np.nonzero(m)
            return (len(xs) / m.size, xs.mean() / 640, ys.mean() / 360) if len(xs) > 30 else None
        pp, pe = pink(st_prev), pink(st_exp)
        check("the styled text's outer outline exports where and as thick as the preview shows it",
              bool(pp and pe and abs(pp[1] - pe[1]) < 0.02 and abs(pp[2] - pe[2]) < 0.02 and 0.6 < pp[0] / pe[0] < 1.6), f"{pp} {pe}")
        # and a gradient with a glow (the Fire preset): the export shows the same mix of its colours
        pg.evaluate(f"Ed.sel = {{type: 'text', id: '{tid}'}}; renderInspector('text')"); pg.wait_for_timeout(300)
        pg.click('#insp .ts-pick[data-style="Fire"]'); pg.wait_for_timeout(300)
        pg.evaluate("Ed.sel = null; renderTL(); seek(2.0)"); pg.wait_for_timeout(1200)
        fp, fe = SHOTS / "style_fire_preview.png", SHOTS / "style_fire_export.png"
        pg.locator("#ed-box").screenshot(path=str(fp))
        pg.evaluate("startExport()")
        pg.wait_for_function("Ed.job && Ed.job.state === 'running'", timeout=60000)
        pg.wait_for_function("Ed.job && ['done','error'].includes(Ed.job.state)", timeout=300000)
        jf = json.loads(pg.evaluate("JSON.stringify({s: Ed.job.state, e: Ed.job.error, path: Ed.job.path})"))
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "2.0", "-i", jf["path"], "-frames:v", "1", str(fe)], check=True)

        def fire(path):
            a = np.asarray(Image.open(path).convert("RGB").resize((640, 360))).astype(int)[150:250, 220:420]
            top = (a[..., 0] > 200) & (a[..., 1] > 200) & (a[..., 2] < 170) & (a[..., 2] > 60)    # the pale yellow top of the letters
            low = (a[..., 0] > 200) & (a[..., 1] > 40) & (a[..., 1] < 140) & (a[..., 2] < 80)      # the orange-red bottom and the glow
            return top.mean(), low.mean()
        fpv, fev = fire(fp), fire(fe)
        check("a gradient and glow style exports with the preview's colours", all(e > 0.002 and 0.4 < p_ / e < 2.5 for p_, e in zip(fpv, fev)), f"{fpv} {fev}")
        # a bubble behind the text, with letter and line spacing: the bubble exports where and about as big as the preview
        pg.evaluate(f"""Object.assign({T}, {{ text: 'BUB', color: '#ffffff', x: 0.5, y: 0.5, scale: 2.4, rot: 0, start: 1, end: 4,
                       bubble: {{ color: '#00ff66', opacity: 1, radius: 0.3, pad: 0.4 }}, tracking: 0.18, lh: 1.4 }});
                       delete {T}.style; delete {T}.keys; Ed.sel = {{type: 'text', id: '{tid}'}}; changed(); seek(2.0); renderInspector('text')""")
        pg.wait_for_timeout(500)
        tw = pg.evaluate(f"getComputedStyle(document.querySelector('#ed-text-layer [data-id=\\'{tid}\\'] span')).letterSpacing")
        check("letter spacing is applied in the preview", tw not in ("", "normal", "0px"), tw)
        pg.evaluate("Ed.sel = null; renderTL(); seek(2.0)"); pg.wait_for_timeout(1000)
        bp, be = SHOTS / "bubble_preview.png", SHOTS / "bubble_export.png"
        pg.locator("#ed-box").screenshot(path=str(bp))
        pg.evaluate("startExport()")
        pg.wait_for_function("Ed.job && Ed.job.state === 'running'", timeout=60000)
        pg.wait_for_function("Ed.job && ['done','error'].includes(Ed.job.state)", timeout=300000)
        jb = json.loads(pg.evaluate("JSON.stringify({s: Ed.job.state, e: Ed.job.error, path: Ed.job.path})"))
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "2.0", "-i", jb["path"], "-frames:v", "1", str(be)], check=True)

        def bubble(path):
            a = np.asarray(Image.open(path).convert("RGB").resize((640, 360))).astype(int)
            m = (a[..., 0] < 120) & (a[..., 1] > 150) & (a[..., 2] < 160) & (a[..., 2] > 40)
            ys, xs = np.nonzero(m)
            return (len(xs) / m.size, xs.mean() / 640, ys.mean() / 360) if len(xs) > 40 else None
        bpv, bev = bubble(bp), bubble(be)
        check("the bubble behind the text exports where and about as big as the preview",
              bool(bpv and bev and abs(bpv[1] - bev[1]) < 0.03 and abs(bpv[2] - bev[2]) < 0.03 and 0.55 < bpv[0] / bev[0] < 1.8), f"{bpv} {bev}")
        pg.evaluate(f"delete {T}.bubble; delete {T}.tracking; delete {T}.lh")
        pg.evaluate(f"Ed.texts = Ed.texts.filter(x => x.id !== '{tid}'); changed()")

        # duplicate: Ctrl+D copies the selected text straight after it, keyframes and all
        pg.evaluate("Ed.texts = []; addText()"); pg.wait_for_timeout(300)
        d0 = json.loads(pg.evaluate("JSON.stringify(Ed.texts[0])"))
        pg.evaluate("document.activeElement && document.activeElement.blur()")
        pg.keyboard.press("Control+d"); pg.wait_for_timeout(300)
        dd = json.loads(pg.evaluate("JSON.stringify({n: Ed.texts.length, b: Ed.texts[1], sel: Ed.sel})"))
        check("Ctrl+D duplicates the text straight after it", dd["n"] == 2 and abs(dd["b"]["start"] - d0["end"]) < 0.01 and dd["b"]["text"] == d0["text"]
              and dd["sel"]["id"] == dd["b"]["id"], json.dumps(dd)[:200])
        pg.evaluate("Ed.texts = []; Ed.sel = null; changed()")

        # opacity: a keyframed fade from 100% at 1.2 s to 0% at 2.8 s, set with the Opacity slider; check 2.0 s (half) and 2.75 s (gone)
        pg.evaluate("addText()"); pg.wait_for_timeout(200)
        oid = pg.evaluate("Ed.sel.id"); O = f"Ed.texts.find(x => x.id === '{oid}')"
        pg.evaluate(f"""Object.assign({O}, {{ text: 'FADE', color: '#ffffff', x: 0.5, y: 0.45, scale: 2.2, rot: 0, start: 1, end: 4 }});
                       {O}.keys = [{{t: 1.2, x: 0.5, y: 0.45, s: 2.2, rot: 0, o: 1}}]; Ed.sel = {{type: 'text', id: '{oid}'}}; changed(); seek(2.8); renderInspector('text')""")
        pg.wait_for_timeout(500)
        pg.locator('#insp input[aria-label="Opacity"]').fill("0"); pg.locator('#insp input[aria-label="Opacity"]').dispatch_event("change"); pg.wait_for_timeout(300)
        ok_keys = pg.evaluate(f"({O}.keys || []).map(k => [k.t, k.o])")
        check("the Opacity slider on a keyframed text sets a keyframe", len(ok_keys) == 2 and ok_keys[1][1] == 0, str(ok_keys))
        pg.evaluate("Ed.sel = null; renderTL()")
        shots_ = {}
        for tt in (2.0, 2.75):
            pg.evaluate(f"seek({tt})"); pg.wait_for_timeout(1000)
            fpath = SHOTS / f"opacity_preview_{tt}.png"; pg.locator("#ed-box").screenshot(path=str(fpath)); shots_[tt] = fpath
        pg.evaluate("startExport()")
        pg.wait_for_function("Ed.job && Ed.job.state === 'running'", timeout=60000)
        pg.wait_for_function("Ed.job && ['done','error'].includes(Ed.job.state)", timeout=300000)
        jo = json.loads(pg.evaluate("JSON.stringify({s: Ed.job.state, e: Ed.job.error, path: Ed.job.path})"))

        def crop(path):
            return np.asarray(Image.open(path).convert("RGB").resize((640, 360))).astype(float)[120:210, 220:420]
        eps = {}
        for tt in (2.0, 2.75):
            eps[tt] = SHOTS / f"opacity_export_{tt}.png"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(tt), "-i", jo["path"], "-frames:v", "1", str(eps[tt])], check=True)
        # at 2.75 s the text is almost gone, so the difference from 2.75 s to 2.0 s is how strongly the half-faded text shows
        dp = float(np.abs(crop(shots_[2.0]) - crop(shots_[2.75])).mean())
        de = float(np.abs(crop(eps[2.0]) - crop(eps[2.75])).mean())
        check("opacity fades the text the same in preview and export", de > 3 and 0.7 < dp / de < 1.4, f"preview {dp:.2f} export {de:.2f}")
        pg.evaluate("Ed.texts = []; Ed.sel = null; changed()")

        # timeline quick buttons: delete left / right, markers, mirror
        pg.evaluate(f"Ed.texts = []; Ed.sel = null; changed(); seek(3)"); pg.wait_for_timeout(300)
        pg.mouse.click(5, 5); pg.keyboard.press("q"); pg.wait_for_timeout(200)
        segs = pg.evaluate("keptSegs()")
        check("Q deletes left of the playhead", abs(segs[0]["a"] - 3) < 0.05, json.dumps(segs)[:120])
        pg.keyboard.press("Control+z"); pg.evaluate("seek(6)"); pg.wait_for_timeout(200)
        pg.click("#t-dr"); pg.wait_for_timeout(200)
        segs = pg.evaluate("keptSegs()")
        check("Delete right button cuts after the playhead", abs(segs[-1]["b"] - 6) < 0.05 and abs(segs[0]["a"]) < 0.05, json.dumps(segs)[:120])
        pg.keyboard.press("Control+z"); pg.evaluate("seek(2.5)"); pg.wait_for_timeout(200)
        pg.keyboard.press("n"); pg.evaluate("seek(7)"); pg.click("#t-mark"); pg.wait_for_timeout(200)
        check("markers added and drawn", pg.evaluate("Ed.marks.length === 2 && document.querySelectorAll('.ruler .marker.mine').length === 2"))
        pg.evaluate("seek(5)"); pg.keyboard.press("BracketLeft"); pg.wait_for_timeout(300)
        check("[ jumps to the previous marker", abs(pg.evaluate("video.currentTime") - 2.5) < 0.05, str(pg.evaluate("video.currentTime")))
        pg.evaluate("seek(1)"); pg.click("#t-mirror"); pg.wait_for_timeout(300)
        check("mirror flips the part in the preview", pg.evaluate("Ed.pieces[0].flip === 'h' && video.style.transform === 'scale(-1, 1)'"), pg.evaluate("video.style.transform"))
        pg.locator("#ed-box").screenshot(path=str(SHOTS / "mirror_preview.png"))
        pg.evaluate("startExport()")
        pg.wait_for_function("Ed.job && Ed.job.state === 'running'", timeout=60000)
        pg.wait_for_function("Ed.job && ['done','error'].includes(Ed.job.state)", timeout=300000)
        j = json.loads(pg.evaluate("JSON.stringify({s: Ed.job.state, e: Ed.job.error, path: Ed.job.path})"))
        out_f, src_f = SHOTS / "mirror_export.png", SHOTS / "mirror_source.png"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "1.0", "-i", j["path"], "-frames:v", "1", "-vf", "scale=320:180", str(out_f)], check=True)
        clip_path = str(tmp / "clips" / clip["path"])
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "1.0", "-i", clip_path, "-frames:v", "1", "-vf", "scale=320:180", str(src_f)], check=True)
        A = np.asarray(Image.open(out_f).convert("L")).astype(float); B = np.asarray(Image.open(src_f).convert("L")).astype(float)
        d_flip, d_same = np.abs(A - B[:, ::-1]).mean(), np.abs(A - B).mean()
        check("export mirrors that part", d_flip < d_same / 3, f"diff mirrored {d_flip:.1f} vs as-is {d_same:.1f}")
        b.close()
finally:
    app.terminate(); app.wait(15)
print("console errors:", errors[:6])
print("FAILED:" if fails else "ALL PASSED", fails)
sys.exit(1 if fails else 0)
