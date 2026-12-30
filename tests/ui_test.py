"""End-to-end UI walk-through in preview mode with Playwright. Screenshots land in tests/shots/.
Needs: pip install playwright, and a Chrome/Chromium (set WAVER_CHROME to its path).
Run from the repo root: python tests/ui_test.py"""
import json, re, os, subprocess, sys, tempfile, time
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
CHROME = os.environ.get("WAVER_CHROME", "/usr/bin/google-chrome")

tmp = Path(tempfile.mkdtemp())
env = dict(os.environ, XDG_CONFIG_HOME=str(tmp), CLIPPER_NO_BROWSER="1")
(tmp / "Waver").mkdir()
(tmp / "Waver" / "settings.json").write_text(json.dumps({
    "clips_dir": str(tmp / "clips"), "clip_seconds": 10, "fps": 30, "screens": [0, 1],
    "windows": [{"exe": "RobloxPlayerBeta.exe", "title": "Roblox"}]}))
app = subprocess.Popen([sys.executable, str(ROOT / "clipper.py"), "--app"], env=env,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
url = None
for _ in range(150):
    time.sleep(0.2)
    f = tmp / "Waver" / "instance.json"
    if f.exists():
        url = json.loads(f.read_text())["url"]; break
print("url", url)
shots = ROOT / "tests" / "shots"; shots.mkdir(exist_ok=True)
for old in shots.glob("*.png"): old.unlink()
errors = []
STEP = [0]
_css = re.sub(r"/\*.*?\*/", "", (ROOT / "ui" / "style.css").read_text(), flags=re.S)   # an unclosed block silently swallows every rule after it
if _css.count("{") != _css.count("}"): errors.append(f"style.css has unbalanced braces: {_css.count('{')} open, {_css.count('}')} close")


def shot(pg, name, full=False):
    STEP[0] += 1
    pg.screenshot(path=str(shots / f"{STEP[0]:02d}_{name}.png"), full_page=full)


def wait_js(pg, expr, timeout=60):
    pg.wait_for_function(expr, timeout=timeout * 1000)


try:
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, args=["--autoplay-policy=no-user-gesture-required", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
        pg = b.new_page(viewport={"width": 1440, "height": 900})
        pg.on("console", lambda m: errors.append(f"{m.type}: {m.text}") if m.type in ("error", "warning") else None)
        pg.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        pg.goto(url)
        wait_js(pg, "document.querySelector('.onb')", 20)
        time.sleep(0.8)
        shot(pg, "onboarding_1")
        for i in range(2, 7):
            pg.click(".onb .foot .btn.primary"); time.sleep(0.4)
            if pg.query_selector(".onb .preset"): pg.click(".onb .preset:has-text('Low-end PC')"); time.sleep(0.2)
            shot(pg, f"onboarding_{i}")
            if not pg.query_selector(".onb"): break
        if pg.query_selector(".onb"):
            pg.click(".onb .foot .btn.primary"); time.sleep(0.6)
        print("onboarded:", pg.evaluate("S.state.settings.ui.onboarded"))
        # onboarding ends with "Test my recording" (Recording Doctor)
        wait_js(pg, "document.querySelector('.modal h3') && !/Testing/.test(document.querySelector('.modal h3').textContent)", 90)
        time.sleep(0.5)
        shot(pg, "recording_doctor")
        print("doctor:", pg.inner_text(".modal h3"), "|", pg.evaluate("S.doctor && S.doctor.steps.map(s => s.status + ':' + s.name).join(', ')"))
        pg.click(".modal .btn.primary"); time.sleep(0.5)
        time.sleep(1)
        shot(pg, "home_empty")
        wait_js(pg, "S.status && S.status.recording && S.status.sources.every(s => s.state === 'recording')", 30)
        print("buffer warming up...")
        time.sleep(12)
        pg.evaluate("api('clip_now', {kind: 'clip'})"); time.sleep(5)
        shot(pg, "home_after_clip")
        pg.evaluate("api('screenshot')"); time.sleep(2)
        pg.evaluate("api('record', {on: true})"); time.sleep(3)
        pg.evaluate("api('bookmark')"); time.sleep(3)
        shot(pg, "recording_pill")
        pg.evaluate("api('record', {on: false})"); time.sleep(6)
        pg.evaluate("api('clip_now', {kind: 'clip'})"); time.sleep(5)
        print("library size:", pg.evaluate("S.lib.items.length"))

        pg.click("[data-nav=library]"); time.sleep(1.5)
        shot(pg, "library")
        pg.wait_for_selector("[data-page=library] .card")
        print("cards:", len(pg.query_selector_all("[data-page=library] .card")))
        # the library can re-render in the background (thumbnails arriving); re-query and retry the hover so it doesn't
        # race with a detach
        for _attempt in range(5):
            try:
                pg.locator("[data-page=library] .card").first.hover(timeout=2000); break
            except Exception:
                time.sleep(0.4)
        time.sleep(1.2)
        shot(pg, "library_hover")
        # select two cards
        pg.click("[data-page=library] .card >> nth=0 >> .sel", force=True) if pg.query_selector(".card .sel") else None
        pg.keyboard.down("Control"); pg.click("[data-page=library] .card >> nth=1"); pg.keyboard.up("Control")
        time.sleep(0.5)
        shot(pg, "library_selection")
        pg.keyboard.press("Escape"); time.sleep(0.3)
        print("selection after Esc:", pg.evaluate("LV.sel.size"))
        pg.fill(".lib-bar input[type=search]", "longer than 15s"); time.sleep(0.6)
        print("smart search 'longer than 15s':", pg.evaluate("visibleItems().map(e => Math.round(e.duration))"))
        pg.fill(".lib-bar input[type=search]", ""); time.sleep(0.4)
        pg.click("[data-page=library] .card >> nth=0", button="right"); time.sleep(0.4)
        shot(pg, "library_context_menu")
        pg.keyboard.press("Escape"); pg.mouse.click(700, 20); time.sleep(0.3)

        for nav in ("recordings", "screenshots", "favorites", "trash", "capture", "exports", "storage", "performance", "settings"):
            pg.click(f"[data-nav={nav}]"); time.sleep(2.2 if nav == "performance" else 1.2)
            shot(pg, nav, full=nav in ("settings", "capture"))

        # Mic: pick the mic Waver records and test it Discord-style (preview: the mic is a test tone)
        pg.click("[data-nav=capture]"); time.sleep(1)
        pg.click("[data-mic-test]"); time.sleep(0.6)
        opts = pg.evaluate("[...document.querySelectorAll('[data-mt=select] option')].map(o => o.value)")
        pg.select_option("[data-mt=select]", "USB Headset Mic (preview)"); time.sleep(0.2)
        pg.click("[data-mt=go]"); time.sleep(1)
        lvl = pg.evaluate("""new Promise(r => { let m = 0; const t = setInterval(() => m = Math.max(m, parseFloat(document.querySelector('[data-mt=level]').style.width) || 0), 30);
            setTimeout(() => { clearInterval(t); r(m); }, 1500); })""")   # the preview tone beeps, so watch the bar for a moment
        shot(pg, "mic_test_listening")
        pg.click("[data-mt=go]")
        wait_js(pg, "!!document.querySelector('[data-mt=player] audio')", 15)
        played = pg.evaluate("""new Promise(r => { const a = document.querySelector('[data-mt=player] audio');
            const ok = () => r({dur: a.duration, err: !!a.error}); if (a.readyState >= 1) ok(); else { a.onloadedmetadata = ok; a.onerror = ok; } })""")
        msg = pg.evaluate("document.querySelector('[data-mt=status]').textContent")
        shot(pg, "mic_test_result")
        pg.click("[data-mt=use]"); time.sleep(0.8)
        saved_mic = pg.evaluate("S.state.settings.mic_device")
        use_txt = pg.evaluate("document.querySelector('[data-mt=use]').textContent")
        print("mic test: options", opts, "| level while talking", lvl, "| playback", played, "|", msg, "| saved", saved_mic, "|", use_txt)
        assert "USB Headset Mic (preview)" in opts and lvl > 5 and not played["err"] and played["dur"] > 1.5 and "Heard you" in msg
        assert saved_mic == "USB Headset Mic (preview)" and use_txt == "Waver records this mic"
        pg.click(".modal .btn.ghost"); time.sleep(0.4)
        desc = pg.evaluate("[...document.querySelectorAll('.ritem .desc')].map(d => d.textContent).find(t => t.includes('USB Headset'))")
        assert desc == "Records USB Headset Mic (preview)", desc

        pg.keyboard.press("Control+k"); time.sleep(0.5)
        pg.keyboard.type("theme"); time.sleep(0.4)
        shot(pg, "palette")
        pg.keyboard.press("Escape"); time.sleep(0.3)

        # Editor
        pg.click("[data-nav=library]"); time.sleep(1)
        clip_id = pg.evaluate("S.lib.items.find(e => e.kind === 'clip').id")
        pg.evaluate(f"openEditor('{clip_id}')")
        wait_js(pg, "document.querySelectorAll('.lane.audio').length > 0", 60)
        time.sleep(2)
        shot(pg, "editor_open")
        # the same save recorded several screens: the editor shows a switcher, and switching keeps the edit
        scr = pg.eval_on_selector_all("#ed-screens .ed-scr", "e => e.map(b => [b.textContent, b.classList.contains('on'), b.dataset.screen])")
        print("screen switcher:", [s[:2] for s in scr])
        if len(scr) < 2: errors.append(f"a clip recorded on several screens should show a screen switcher, got {scr}")
        else:
            other = next(s[2] for s in scr if not s[1])
            pg.evaluate("Ed.texts=[{id:'sw',text:'SWITCH',start:1,end:2,x:0.5,y:0.5,scale:1,size:8,font:'impact',color:'#fff'}]; changed()")
            pg.click(f'#ed-screens [data-screen="{other}"]')
            wait_js(pg, f"Ed.id === '{other}' && !!Ed.a", 60); time.sleep(1)
            moved = pg.evaluate("JSON.stringify({id: Ed.id, texts: Ed.texts.map(t => t.text), on: document.querySelector('#ed-screens .ed-scr.on')?.dataset.screen})")
            print("after switching screen:", moved)
            if "SWITCH" not in moved or other not in moved: errors.append(f"switching screen should keep the edit and mark the new screen: {moved}")
            pg.click(f'#ed-screens [data-screen="{clip_id}"]'); time.sleep(0.6)   # back: that one has its own edit, so it asks
            asked = pg.query_selector("button:has-text('Bring this edit')")
            if not asked: errors.append("switching to a screen that has its own edit should ask first")
            else: asked.click()
            wait_js(pg, f"Ed.id === '{clip_id}' && !!Ed.a", 60); time.sleep(1)
            pg.evaluate("Ed.texts=[]; changed()")
        canvas = pg.query_selector("#tl-canvas").bounding_box()
        canvas = pg.query_selector("#tl-canvas").bounding_box()
        W = canvas["width"]; D = pg.evaluate("Ed.D")
        x = lambda t: pg.query_selector("#tl-canvas").bounding_box()["x"] + pg.evaluate(f"xOf({t})")   # where source time t sits on the (play-order) timeline
        ry = canvas["y"] + 12
        vb = pg.query_selector("#tl-video").bounding_box(); vy = vb["y"] + vb["height"] / 2   # the video track sits under the track stack
        pg.mouse.click(x(2), ry); pg.keyboard.press("s")
        pg.mouse.click(x(4), ry); pg.keyboard.press("s")
        pg.mouse.click(x(3), vy); pg.keyboard.press("Delete")
        time.sleep(0.2)
        del_state = json.loads(pg.evaluate("JSON.stringify({sel: Ed.sel, off: Ed.pieces.filter(p => p.off).length})"))
        print("after deleting a part:", del_state)
        if del_state["off"] != 1 or del_state["sel"] is not None: errors.append(f"deleting a part should remove it and leave nothing selected: {del_state}")
        pg.mouse.click(x(6), ry); pg.keyboard.press("s")
        pg.mouse.click(x(7), vy)
        pg.click(".tabs [data-tab=part]"); time.sleep(0.3)
        pg.click("#insp .seg button:has-text('0.5×')"); time.sleep(0.3)
        shot(pg, "editor_speed")
        sped = json.loads(pg.evaluate("JSON.stringify(Ed.pieces.map(p => [Math.round(p.a*10)/10, p.speed||1, !!p.off]))"))
        print("parts after split/cut/speed:", sped)
        if any(sp != 1 and off for _, sp, off in sped): errors.append(f"speed was applied to a deleted part: {sped}")
        if not any(sp == 0.5 and not off for _, sp, off in sped): errors.append(f"0.5x didn't land on a playing part: {sped}")
        pg.evaluate("$('#tl-scroll').scrollLeft = Math.max(0, finalLength() * Ed.pps - 300)"); time.sleep(0.2)   # bring the end of the clips into view
        end_x = pg.query_selector("#tl-canvas").bounding_box()["x"] + pg.evaluate("finalLength() * Ed.pps") + 40
        pg.mouse.click(end_x, vy); time.sleep(0.2)
        if pg.evaluate("Ed.sel") is not None: errors.append("clicking empty video track past the end should deselect")
        pg.evaluate("$('#tl-scroll').scrollLeft = 0"); time.sleep(0.1)
        pg.mouse.click(x(1), ry); pg.keyboard.press("t"); time.sleep(0.3)
        pg.fill("#insp textarea", "CLUTCH"); pg.locator("#insp textarea").dispatch_event("change"); time.sleep(0.3)
        shot(pg, "editor_text")
        # timeline snapping: dragging a text block near the playhead should snap its start onto it.
        # Run on a clean single-part clip so output time == source time (the snap feature is independent of cuts);
        # restore the cut/speed state afterwards for the tests that follow.
        sv_pieces = pg.evaluate("JSON.stringify(Ed.pieces)"); sv_zoom = pg.evaluate("Ed.zoom")
        pg.evaluate("Ed.pieces=[{a:0,b:Ed.D,speed:1,flip:'',tr:null,anim:null}]; Ed.texts=[{id:'snp',text:'SNAP',start:1,end:2.2,x:0.5,y:0.86,scale:1,size:8,font:'impact',color:'#fff'}]; Ed.sel=null; Ed.multi=[]; Ed.snap=true; changed(); renderTL(); seek(5.0)")
        time.sleep(0.4)
        # keep px/sec moderate so the 7px snap band maps to a time gap larger than our 0.03s tolerance (so Alt-bypass is measurable)
        pps = pg.evaluate("Ed.pps")
        if pps > 110: pg.evaluate(f"Ed.zoom *= {100.0/pps}; buildTimeline(); seek(5.0)"); time.sleep(0.3)
        pps = pg.evaluate("Ed.pps")                # true px/sec (the canvas now extends past the clip, so don't derive it from the canvas width)
        off = min(0.09, 0.6 * 7 / pps)             # inside the 7px snap threshold
        blk = pg.query_selector('[data-blk=text][data-id=snp]').bounding_box()
        cx, cy = blk["x"] + blk["width"] / 2, blk["y"] + blk["height"] / 2
        dx = ((5.0 - off) - 1) * pps               # move so the start lands just left of the playhead
        pg.mouse.move(cx, cy); pg.mouse.down(); pg.mouse.move(cx + dx, cy, steps=12); pg.mouse.up(); time.sleep(0.3)
        snapped = pg.evaluate("Ed.texts[0].start")
        print("snap start:", round(snapped, 3))
        if abs(snapped - 5.0) > 0.05: errors.append(f"timeline snap failed: start={snapped} expected ~5.0")
        # holding Alt must bypass snapping
        pg.evaluate("Ed.texts[0].start=1; Ed.texts[0].end=2.2; renderTL(); seek(5.0)"); time.sleep(0.2)
        blk = pg.query_selector('[data-blk=text][data-id=snp]').bounding_box()
        pg.keyboard.down("Alt"); pg.mouse.move(blk["x"] + blk["width"] / 2, blk["y"] + blk["height"] / 2); pg.mouse.down()
        pg.mouse.move(blk["x"] + blk["width"] / 2 + dx, blk["y"] + blk["height"] / 2, steps=12); pg.mouse.up(); pg.keyboard.up("Alt"); time.sleep(0.3)
        no_snap = pg.evaluate("Ed.texts[0].start")
        print("alt start:", round(no_snap, 3))
        if abs(no_snap - 5.0) < 0.03: errors.append(f"Alt should bypass snap but start={no_snap}")
        pg.evaluate(f"Ed.pieces=JSON.parse({sv_pieces!r}); Ed.zoom={sv_zoom}; Ed.texts=[]; Ed.sel=null; changed(); buildTimeline()"); time.sleep(0.2)

        # UNIFIED overlay timeline (CapCut-style): text and images share ONE stack of tracks. An image and a text both on
        # track 0 -> a single overlay-lane stack (track 0 + a phantom "new track" lane on top), and both blocks share it.
        pg.evaluate("Ed.overlays=[{id:'o1',asset:'images/a.png',start:1,end:3,x:0.3,y:0.3,w:0.3,track:0}]; Ed.texts=[{id:'t1',text:'TOP',start:5,end:7,x:0.5,y:0.5,scale:1,size:8,font:'impact',color:'#fff',track:0}]; Ed.sel=null; Ed.multi=[]; changed(); buildTimeline(); seek(2)")
        time.sleep(0.3)
        ov_lanes0 = pg.eval_on_selector_all('.lane[data-lane=ov]', "els => els.length")
        if ov_lanes0 != 3: errors.append(f"there should always be at least 3 tracks, got {ov_lanes0}")
        mixed = pg.eval_on_selector('.lane[data-lane=ov][data-track="0"]', "l => !!l.querySelector('[data-blk=img][data-id=o1]') && !!l.querySelector('[data-blk=text][data-id=t1]')")
        if not mixed: errors.append("image and text blocks should share the one track-0 overlay lane")
        # drag the image up onto the phantom lane -> it gets its own higher track and a new phantom appears
        blk = pg.query_selector('[data-blk=img][data-id=o1]').bounding_box()
        phantom = pg.query_selector('.lane[data-lane=ov][data-track="1"]').bounding_box()
        pg.mouse.move(blk["x"] + blk["width"] / 2, blk["y"] + blk["height"] / 2); pg.mouse.down()
        pg.mouse.move(blk["x"] + blk["width"] / 2 + 4, phantom["y"] + phantom["height"] / 2, steps=14); pg.mouse.up(); time.sleep(0.3)
        tr = pg.evaluate("Ed.overlays.find(o=>o.id==='o1').track")
        ov_lanes1 = pg.eval_on_selector_all('.lane[data-lane=ov]', "els => els.length")
        print("o1 track after drag to new lane:", tr, "| overlay lanes:", ov_lanes0, "->", ov_lanes1)
        if tr != 1: errors.append(f"drag to new track failed: o1.track={tr} expected 1")
        if ov_lanes1 != 3: errors.append(f"tracks 1-2 used plus an empty one on top = 3, got {ov_lanes1}")
        in_lane = pg.eval_on_selector('.lane[data-lane=ov][data-track="1"]', "l => !!l.querySelector('[data-id=o1]')")
        if not in_lane: errors.append("o1 block not placed in its new track lane")
        # z-order parity: the image now on track 1 paints ABOVE the track-0 text in the preview (computeOvZ), and
        # app/editor.py composites images/texts in that SAME unified order (track asc, image before text, array order).
        zimg = pg.evaluate("(()=>{const Z=computeOvZ();return Z.get(Ed.overlays[0]);})()")
        ztext = pg.evaluate("(()=>{const Z=computeOvZ();return Z.get(Ed.texts[0]);})()")
        print("preview z image(track1) vs text(track0):", zimg, ztext)
        if not (zimg and ztext and zimg > ztext): errors.append(f"higher-track image should have higher preview z: img={zimg} text={ztext}")
        pg.evaluate("Ed.overlays=[]; Ed.texts=[]; Ed.sel=null; changed(); buildTimeline()"); time.sleep(0.2)
        # dropping onto the empty top track makes another appear above it
        pg.evaluate("Ed.overlays=[{id:'o1',asset:'images/a.png',start:1,end:3,x:0.3,y:0.3,w:0.3,track:1}]; Ed.texts=[{id:'t1',text:'TOP',start:5,end:7,x:0.5,y:0.5,scale:1,size:8,font:'impact',color:'#fff',track:0}]; Ed.sel=null; Ed.multi=[]; changed(); buildTimeline()"); time.sleep(0.3)
        top = pg.query_selector('.lane[data-lane=ov][data-track="2"]').bounding_box()
        blk = pg.query_selector('[data-blk=text][data-id=t1]').bounding_box()
        pg.mouse.move(blk["x"] + blk["width"] / 2, blk["y"] + blk["height"] / 2); pg.mouse.down()
        pg.mouse.move(blk["x"] + blk["width"] / 2 + 4, top["y"] + top["height"] / 2, steps=14); pg.mouse.up(); time.sleep(0.3)
        t1_tr = pg.evaluate("Ed.texts.find(o=>o.id==='t1').track")
        ov_lanes2 = pg.eval_on_selector_all('.lane[data-lane=ov]', "els => els.length")
        print("text dragged to the top track:", t1_tr, "| tracks now:", ov_lanes2)
        if t1_tr != 2 or ov_lanes2 != 4: errors.append(f"dropping on the top track should add one more: track={t1_tr} tracks={ov_lanes2}")
        # effects and sounds live in the same tracks and can be moved between them too
        pg.evaluate("Ed.overlays=[]; Ed.texts=[]; Ed.effects=[{id:'f1',effect:Object.keys(FX.byId)[0],start:1,end:3,params:{}}]; Ed.sfx=[{id:'s1',asset:'originals/none.wav',start:1,volume:1,dur:1}]; Ed.sel=null; changed(); buildTimeline()"); time.sleep(0.3)
        placed = pg.evaluate("JSON.stringify({f: Ed.effects[0].track, s: Ed.sfx[0].track, fl: !!document.querySelector('.lane[data-lane=ov] [data-blk=fx][data-id=f1]'), sl: !!document.querySelector('.lane[data-lane=ov] [data-blk=sfx][data-id=s1]')})")
        print("effect + sound placed on tracks:", placed)
        if '"fl":true' not in placed or '"sl":true' not in placed: errors.append(f"effects and sounds should sit in the shared tracks: {placed}")
        blk = pg.query_selector('[data-blk=fx][data-id=f1]').bounding_box(); dest = pg.query_selector('.lane[data-lane=ov][data-track="2"]').bounding_box()
        pg.mouse.move(blk["x"] + blk["width"] / 2, blk["y"] + blk["height"] / 2); pg.mouse.down()
        pg.mouse.move(blk["x"] + blk["width"] / 2 + 3, dest["y"] + dest["height"] / 2, steps=12); pg.mouse.up(); time.sleep(0.3)
        f_tr = pg.evaluate("Ed.effects[0].track")
        print("effect dragged to track 3:", f_tr)
        if f_tr != 2: errors.append(f"an effect should drag to another track like anything else, got track {f_tr}")
        pg.evaluate("Ed.effects=[]; Ed.sfx=[]; changed(); buildTimeline()"); time.sleep(0.2)
        # Sound panel in the player bar: each recorded source's volume, mute and solo
        pg.click("#tp-sound"); time.sleep(0.3)
        rows = pg.eval_on_selector_all("#sound-pop .sp-row", "e => e.length"); n_tr = pg.evaluate("Ed.tracks.length")
        pg.eval_on_selector('#sound-pop input[type=range][data-track="0"]', "el => { el.dispatchEvent(new PointerEvent('pointerdown')); el.value = 0.5; el.dispatchEvent(new Event('input')); el.dispatchEvent(new Event('change')); }")
        vol = pg.evaluate("Ed.tracks[0].volume")
        shot(pg, "editor_sound_panel")
        pg.click("#tp-sound"); time.sleep(0.2)
        print("sound panel rows:", rows, "of", n_tr, "| first source volume after slider:", vol)
        if rows != n_tr or n_tr == 0: errors.append(f"sound panel should list every recorded source: {rows} rows for {n_tr}")
        if abs(vol - 0.5) > 0.01: errors.append(f"sound panel volume slider didn't change the source volume: {vol}")
        pg.evaluate("Ed.tracks[0].volume = 1; changed(); buildHeads()")

        # resize a text block on the timeline: data, the timeline block AND the preview all update together (no stale).
        # Playhead sits at 6.5s; the text ends at 7 (shown), then we drag its right edge so it ends before 6 (gone).
        pg.evaluate("Ed.texts=[{id:'rz',text:'RSZ',start:1,end:7,x:0.5,y:0.5,scale:1,size:8,font:'impact',color:'#fff'}]; Ed.sel={type:'text',id:'rz'}; changed(); buildTimeline(); seek(6.5)")
        time.sleep(0.3)
        vis_before = pg.eval_on_selector_all('#ed-text-layer [data-id=rz]', "e=>e.length")
        blk = pg.query_selector('[data-blk=text][data-id=rz]').bounding_box()
        rx = blk["x"] + blk["width"] - 3; ry = blk["y"] + blk["height"] / 2
        tx = pg.query_selector("#tl-canvas").bounding_box()["x"] + pg.evaluate("xOf(5.4)")   # drag the end to ~5.4s (the timeline is in play order, part of it slow-mo)
        pg.mouse.move(rx, ry); pg.mouse.down(); pg.mouse.move(tx, ry, steps=14); pg.mouse.up(); time.sleep(0.3)
        end_after = pg.evaluate("Ed.texts[0].end")
        vis_after = pg.eval_on_selector_all('#ed-text-layer [data-id=rz]', "e=>e.length")
        blk_n = pg.eval_on_selector_all('[data-blk=text][data-id=rz]', "e=>e.length")
        print("resize end:", round(end_after, 2), "| timeline blocks:", blk_n, "| preview @6.5 before/after:", vis_before, vis_after)
        if end_after > 6.0: errors.append(f"resize did not shorten block: end={end_after}")
        if blk_n != 1: errors.append(f"stale timeline block after resize: {blk_n}")
        if vis_before != 1 or vis_after != 0: errors.append(f"preview not updated after resize: before={vis_before} after={vis_after} (expected 1 then 0)")

        # the preview loop must survive a throwing WebGL draw. A GL exception in FX.update used to skip the RAF
        # reschedule and freeze the preview on the old frame -> "resize doesn't resize, you still see how it used to be".
        pg.evaluate("""() => { window.__rt = 0; window.__rtOld = renderTextLayer;
            renderTextLayer = (t) => { window.__rt++; return window.__rtOld(t); };
            window.__fxOld = FX.update; FX.update = () => { throw new Error('boom'); }; }""")
        time.sleep(0.5)
        rt = pg.evaluate("window.__rt")
        pg.evaluate("renderTextLayer = window.__rtOld; FX.update = window.__fxOld;")
        print("preview frames after FX.update throws (0.5s):", rt)
        if rt < 3: errors.append(f"preview loop stalled when FX.update threw: only {rt} frames in 0.5s (resize-freeze bug)")

        # CapCut-style: right-click a clip in the PREVIEW (not just the timeline) opens the clip menu
        pg.evaluate("Ed.overlays=[{id:'rc',asset:'images/a.png',start:0,end:5,x:0.5,y:0.5,w:0.4,track:0}]; Ed.texts=[]; Ed.sel=null; changed(); seek(2)")
        time.sleep(0.4)
        if not pg.eval_on_selector_all('#ed-ov-layer [data-id=rc]', "els => els.length"):
            errors.append("overlay image not rendered in preview for right-click test")
        else:
            pg.eval_on_selector('#ed-ov-layer [data-id=rc]', "el => el.dispatchEvent(new MouseEvent('contextmenu', {bubbles:true, cancelable:true, clientX:120, clientY:120}))")
            time.sleep(0.3)
            menu_items = pg.eval_on_selector_all('#layer .menu button', "els => els.length")
            print("preview right-click menu items:", menu_items)
            if menu_items < 1: errors.append("preview right-click did not open a clip menu")
            pg.keyboard.press("Escape"); time.sleep(0.2)
        # Ctrl+ArrowUp moves the selected overlay up a track
        pg.evaluate("Ed.sel={type:'img',id:'rc'}; changed()"); time.sleep(0.2)
        pg.keyboard.press("Control+ArrowUp"); time.sleep(0.3)
        tk = pg.evaluate("Ed.overlays.find(o=>o.id==='rc').track")
        print("overlay track after Ctrl+ArrowUp:", tk)
        if tk != 1: errors.append(f"Ctrl+ArrowUp did not move the overlay up a track: track={tk}")

        pg.evaluate("Ed.texts=[]; Ed.overlays=[]; Ed.sel=null; changed(); buildTimeline()"); time.sleep(0.2)

        # reorder: on two parts (different speeds so they don't merge), move the first later -> output order swaps.
        # Save and restore the real piece state so the later transition/animation tests still see the earlier splits.
        pg.evaluate("window.__svPieces = JSON.stringify({p: Ed.pieces, i: Ed.inT, o: Ed.outT})")
        pg.evaluate("(() => { const D = Ed.D; Ed.pieces = [{a:0,b:D/2,speed:1},{a:D/2,b:D,speed:2}]; Ed.inT = 0; Ed.outT = D; Ed.sel = null; changed(); buildTimeline(); })()")
        time.sleep(0.2)
        reorder = json.loads(pg.evaluate("(() => { const r = (v) => Math.round(v*100)/100; const b4 = keptSegs().map(s=>r(s.a)); movePart(0,1); const af = keptSegs().map(s=>r(s.a)); return JSON.stringify({b4, af, half: r(Ed.D/2)}); })()"))
        print("reorder keptSegs a-values before:", reorder["b4"], "after:", reorder["af"])
        if not (len(reorder["af"]) == 2 and reorder["af"][0] == reorder["half"] and reorder["af"][1] == 0):
            errors.append(f"movePart did not reorder the output: {reorder}")
        # mouse DRAG reorder (the real interaction): grab the first part and drop it past the second -> output order swaps
        pg.evaluate("(() => { const D=Ed.D; Ed.pieces=[{a:0,b:D/2,speed:1},{a:D/2,b:D,speed:2}]; Ed.inT=0; Ed.outT=D; Ed.sel=null; changed(); buildTimeline(); })()"); time.sleep(0.3)
        drag_b4 = pg.evaluate("keptSegs().map(s=>Math.round(s.a*100)/100)")
        p0 = pg.query_selector('[data-piece="0"]').bounding_box(); p1 = pg.query_selector('[data-piece="1"]').bounding_box()
        pg.mouse.move(p0["x"] + p0["width"] / 2, p0["y"] + p0["height"] / 2); pg.mouse.down()
        pg.mouse.move(p1["x"] + p1["width"] - 4, p0["y"] + p0["height"] / 2, steps=16); pg.mouse.up(); time.sleep(0.3)
        drag_af = pg.evaluate("keptSegs().map(s=>Math.round(s.a*100)/100)")
        print("mouse-drag reorder keptSegs a:", drag_b4, "->", drag_af)
        if drag_af == drag_b4: errors.append(f"mouse-drag reorder did not change output order: {drag_b4} -> {drag_af}")
        pg.evaluate("undo()"); time.sleep(0.2)        # the drag is one undo step that restores the original order
        drag_undo = pg.evaluate("keptSegs().map(s=>Math.round(s.a*100)/100)")
        print("mouse-drag reorder after undo:", drag_undo)
        if drag_undo != drag_b4: errors.append(f"undo did not restore order after drag reorder: {drag_undo} != {drag_b4}")

        # CapCut clip handles: selecting a part shows a handle on each edge, ON TOP of the transition button at the cut
        pg.evaluate("(() => { const D=Ed.D; Ed.pieces=[{a:0,b:D/2,speed:1},{a:D/2,b:D,speed:1,flip:'h'}]; Ed.inT=0; Ed.outT=D; Ed.sel={type:'piece',i:0}; changed(); buildTimeline(); })()"); time.sleep(0.3)
        n_grips = pg.eval_on_selector_all(".pgrip", "e => e.length")
        g = pg.query_selector('.pgrip.r').bounding_box()
        top_el = pg.evaluate(f"(() => {{ const el = document.elementFromPoint({g['x'] + g['width']/2}, {g['y'] + g['height']/2}); return el ? el.className : ''; }})()")
        print("clip handles:", n_grips, "| element on top at right handle:", top_el)
        if n_grips != 2: errors.append(f"selected clip should show 2 edge handles, got {n_grips}")
        if "pgrip" not in str(top_el): errors.append(f"clip edge handle is covered by another element: {top_el}")
        b0 = pg.evaluate("Ed.pieces[0].b")
        gx, gy = g["x"] + g["width"] / 2, g["y"] + g["height"] / 2
        pg.mouse.move(gx, gy); pg.mouse.down(); pg.mouse.move(gx - 80, gy, steps=12); pg.mouse.up(); time.sleep(0.3)
        b1 = pg.evaluate("Ed.pieces[0].b")
        g = pg.query_selector('.pgrip.r').bounding_box(); gx, gy = g["x"] + g["width"] / 2, g["y"] + g["height"] / 2
        pg.keyboard.down("Alt"); pg.mouse.move(gx, gy); pg.mouse.down(); pg.mouse.move(gx + 40, gy, steps=10); pg.mouse.up(); pg.keyboard.up("Alt"); time.sleep(0.3)
        b2 = pg.evaluate("Ed.pieces[0].b")
        print("right handle trim b:", round(b0, 2), "-> in", round(b1, 2), "-> back out", round(b2, 2))
        if not (b1 < b0 - 0.1): errors.append(f"dragging the right handle in did not trim: {b0} -> {b1}")
        if not (b2 > b1 + 0.05): errors.append(f"dragging the right handle back out did not restore footage: {b1} -> {b2}")
        pg.evaluate("$('#tl-scroll').scrollLeft = 0"); time.sleep(0.2)   # the drag above may have auto-scrolled at the edge; the first clip starts at 0
        g = pg.query_selector('.pgrip.l').bounding_box(); gx, gy = g["x"] + g["width"] / 2, g["y"] + g["height"] / 2
        print("at the left handle:", pg.evaluate(f"(() => {{ const e = document.elementFromPoint({gx}, {gy}); return e ? e.tagName + '.' + e.className + '#' + e.id : 'none'; }})()"), "| sel:", pg.evaluate("JSON.stringify(Ed.sel)"))
        a0 = pg.evaluate("Ed.pieces[0].a")
        pg.mouse.move(gx, gy); pg.mouse.down(); pg.mouse.move(gx + 50, gy, steps=10)
        mid_left = pg.query_selector('.pgrip.l').bounding_box()["x"]   # while dragging, the left edge follows the cursor
        pg.mouse.up(); time.sleep(0.3)
        a1 = pg.evaluate("Ed.pieces[0].a")
        print("left handle trim a:", round(a0, 2), "->", round(a1, 2), "| left edge followed cursor:", round(mid_left - g["x"]))
        if not (a1 > a0 + 0.1): errors.append(f"dragging the left handle in did not trim the start: {a0} -> {a1}")
        if mid_left - g["x"] < 30: errors.append(f"left edge didn't follow the cursor while trimming (moved {mid_left - g['x']}px of 50)")
        # an old clip-wide in-point is folded into the clip, and the footage it hid can be pulled back with the handle
        pg.evaluate("(() => { const D=Ed.D; Ed.pieces=[{a:0,b:D,speed:1}]; Ed.inT=2; Ed.outT=D; Ed.sel={type:'piece',i:0}; changed(); buildTimeline(); $('#tl-scroll').scrollLeft = 0; })()"); time.sleep(0.3)
        g = pg.query_selector('.pgrip.l').bounding_box(); gx, gy = g["x"] + g["width"] / 2, g["y"] + g["height"] / 2
        pg.mouse.move(gx, gy); pg.mouse.down(); pg.mouse.move(gx - 120, gy, steps=12); pg.mouse.up(); time.sleep(0.3)
        st = json.loads(pg.evaluate("JSON.stringify({a: Ed.pieces[0].a, inT: Ed.inT})"))
        print("pull back trimmed start:", st)
        if not (st["a"] < 2 - 0.1 and st["inT"] == 0): errors.append(f"could not pull trimmed footage back with the left handle: {st}")
        # a duplicated part gets its own slot (it used to draw on top of the original)
        pg.evaluate("(() => { const D=Ed.D; Ed.pieces=[{a:0,b:D/2,speed:1}]; Ed.inT=0; Ed.outT=D; Ed.sel=null; changed(); buildTimeline(); duplicatePart(0); })()"); time.sleep(0.3)
        lefts = pg.eval_on_selector_all("#tl-pieces .piece", "els => els.map(e => Math.round(e.getBoundingClientRect().left))")
        trail_ok = pg.evaluate("(() => { const ps = [...document.querySelectorAll('#tl-pieces .piece')].map(e => e.getBoundingClientRect().right); const t = document.querySelector('.tl-trail').getBoundingClientRect().left; return Math.abs(t - Math.max(...ps)) < 4; })()")
        print("duplicate slots:", lefts, "| end shade starts at the real end:", trail_ok)
        if len(lefts) != 2 or lefts[0] == lefts[1]: errors.append(f"duplicated part should sit in its own slot: {lefts}")
        if not trail_ok: errors.append("the dimmed 'past the end' shade doesn't start at the end of the clips")
        # a deleted part is gone from the timeline (no 'Cut' sliver), and arrow-stepping crosses the cut in play order
        pg.evaluate("(() => { const D=Ed.D; Ed.pieces=[{a:0,b:2,speed:1},{a:2,b:4,speed:1,off:true},{a:4,b:D,speed:1}]; Ed.inT=0; Ed.outT=D; Ed.sel=null; changed(); buildTimeline(); seekOut(1.5); })()"); time.sleep(0.3)
        n_cut = pg.eval_on_selector_all('#tl-pieces [data-piece="1"]', "e => e.length")
        pg.keyboard.down("Shift"); pg.keyboard.press("ArrowRight"); pg.keyboard.up("Shift"); time.sleep(0.2)
        after_step = pg.evaluate("video.currentTime")
        print("deleted part elements:", n_cut, "| shift+right from 1.5s across the cut ->", round(after_step, 2))
        if n_cut != 0: errors.append("a deleted part still shows on the timeline")
        if not (4.3 < after_step < 4.7): errors.append(f"stepping should cross the cut to ~4.5s of footage, got {after_step}")
        # no right-hand limit: drag a text past the end of the video; the edit carries on in black until it ends
        pg.evaluate("(() => { const D=Ed.D; Ed.pieces=[{a:0,b:D,speed:1}]; Ed.inT=0; Ed.outT=D; Ed.texts=[{id:'aft',text:'AFTER',start:1,end:2,x:0.5,y:0.5,scale:1,size:8,font:'impact',color:'#fff',track:0}]; Ed.sel=null; changed(); buildTimeline(); seekOut(0); })()"); time.sleep(0.3)
        w0 = pg.evaluate("Ed.W"); pps = pg.evaluate("Ed.pps"); F = pg.evaluate("finalLength()")
        blk = pg.query_selector('[data-blk=text][data-id=aft]').bounding_box()
        bx, by = blk["x"] + blk["width"] / 2, blk["y"] + blk["height"] / 2
        pg.evaluate("$('#tl-scroll').scrollLeft = 0")
        pg.mouse.move(bx, by); pg.mouse.down()
        target = min(pg.query_selector("#tl-scroll").bounding_box()["x"] + pg.query_selector("#tl-scroll").bounding_box()["width"] - 20, bx + (F + 1.0 - 1) * pps)
        pg.mouse.move(target, by, steps=12); time.sleep(1.2)   # held near the right edge: the timeline keeps scrolling
        pg.mouse.up(); time.sleep(0.3)
        aft = json.loads(pg.evaluate("JSON.stringify({start: Ed.texts[0].start, D: Ed.D, end: projectEnd(), F: finalLength(), W: Ed.W})"))
        print("text dragged past the end:", aft, "| canvas", round(w0), "->", round(aft["W"]))
        if not (aft["start"] > aft["D"] and aft["end"] > aft["F"] + 0.5): errors.append(f"dragging past the end of the video should be allowed and extend the edit: {aft}")
        pg.evaluate(f"seekOut({aft['F']} + (Ed.texts[0].start - Ed.D) + 0.3)"); time.sleep(0.3)
        tail = json.loads(pg.evaluate("JSON.stringify({tail: Ed.tailT != null, black: $('#ed-box').classList.contains('tail'), text: document.querySelectorAll('#ed-text-layer [data-id=aft]').length, dur: $('#tp-dur').textContent, want: fmt(projectEnd())})"))
        print("playhead in the black after the video:", tail)
        if not (tail["tail"] and tail["black"] and tail["text"] == 1): errors.append(f"after the video the preview should be black with the text on it: {tail}")
        if tail["dur"] != tail["want"]: errors.append(f"the time readout should show the whole edit's length: {tail}")
        shot(pg, "editor_after_end")
        pg.evaluate(f"seekOut({aft['F']} - 0.3); play()"); time.sleep(1.4)
        run = json.loads(pg.evaluate("JSON.stringify({tail: Ed.tailT, playing: Ed.playing, D: Ed.D})"))
        pg.evaluate("pause()")
        print("played on from the end of the video:", run)
        if not (run["tail"] is not None and run["tail"] > run["D"] + 0.5): errors.append(f"playback should carry on into the black after the video: {run}")
        pg.evaluate("Ed.texts=[]; seekOut(0); changed(); buildTimeline()"); time.sleep(0.2)
        pg.evaluate("(() => { const D=Ed.D; Ed.pieces=[{a:0,b:D/2,speed:1},{a:D/2,b:D,speed:2}]; Ed.inT=0; Ed.outT=D; Ed.sel=null; changed(); buildTimeline(); })()"); time.sleep(0.2)
        dup = json.loads(pg.evaluate("(() => { const n0 = keptSegs().length; duplicatePart(0); const n1 = keptSegs().length; return JSON.stringify({n0, n1}); })()"))
        print("duplicate part keptSegs length:", dup["n0"], "->", dup["n1"])
        if dup["n1"] != dup["n0"] + 1: errors.append(f"duplicatePart did not add an output segment: {dup}")
        # clean 2-part state for the reverse + keyboard-reorder checks
        pg.evaluate("(() => { const D=Ed.D; Ed.pieces=[{a:0,b:D/2,speed:1},{a:D/2,b:D,speed:2}]; Ed.inT=0; Ed.outT=D; Ed.sel=null; changed(); buildTimeline(); })()"); time.sleep(0.2)
        rev = json.loads(pg.evaluate("(() => { toggleReverse(0); return JSON.stringify({rev: !!Ed.pieces[0].rev, badge: !!document.querySelector('.piece .rev')}); })()"))
        print("reverse part:", rev)
        if not (rev["rev"] and rev["badge"]): errors.append(f"reverse did not flag the part / show a badge: {rev}")
        pg.evaluate("toggleReverse(0)")  # back to forwards
        # Ctrl+[ reorders the selected part earlier, through the global keyboard handler
        pg.evaluate("Ed.sel = {type:'piece', i:1}; renderTL()"); time.sleep(0.1)
        ord_before = pg.evaluate("keptSegs().map(s=>Math.round(s.a*100)/100)")
        pg.keyboard.press("Control+["); time.sleep(0.2)
        ord_after = pg.evaluate("keptSegs().map(s=>Math.round(s.a*100)/100)")
        print("Ctrl+[ reorder:", ord_before, "->", ord_after)
        if ord_before == ord_after: errors.append(f"Ctrl+[ did not reorder the selected part: {ord_before} -> {ord_after}")
        pg.evaluate("(() => { const s = JSON.parse(window.__svPieces); Ed.pieces = s.p; Ed.inT = s.i; Ed.outT = s.o; Ed.sel = null; changed(); buildTimeline(); })()"); time.sleep(0.2)
        pg.click(".tabs [data-tab=media]"); time.sleep(1)
        shot(pg, "editor_media")
        # the Media panel search filters the asset lists (CapCut-style browsable panel)
        total_assets = pg.eval_on_selector_all('#insp .asset', "els => els.length")
        if total_assets > 0:
            pg.fill('#insp .asset-search', 'zzqqxxnope'); time.sleep(0.3)
            vis_none = pg.eval_on_selector_all('#insp .asset:not([hidden])', "els => els.length")
            pg.fill('#insp .asset-search', ''); time.sleep(0.3)
            vis_all = pg.eval_on_selector_all('#insp .asset:not([hidden])', "els => els.length")
            print("asset search: total", total_assets, "| no-match visible", vis_none, "| cleared visible", vis_all)
            if vis_none != 0: errors.append(f"asset search did not hide non-matches: {vis_none} still visible")
            if vis_all != total_assets: errors.append(f"asset search did not restore on clear: {vis_all}/{total_assets}")
        pg.click("#insp .asset >> nth=0"); time.sleep(0.5)
        pg.click(".tabs [data-tab=look]"); time.sleep(0.3)
        pg.click('#insp .ta-pick[data-look="cinematic"]'); time.sleep(0.6)
        shot(pg, "editor_look")
        pg.click(".cut-chip >> nth=0"); time.sleep(1.5)
        pg.click('.tr-tile[data-tr="whip"] >> nth=0'); time.sleep(0.6)
        shot(pg, "editor_transitions")
        pg.evaluate("seek(keptSegs()[0].b - 0.05)"); time.sleep(1.5)
        print("transition:", pg.evaluate("JSON.stringify(trPlan().map(x => [x.tr.id, +x.d.toFixed(3)]))"), "preview drawn:", pg.evaluate("!!(TR.canvas && !TR.canvas.hidden)"))
        # transition indicator on the timeline + drag its grip to resize
        print("tr indicator:", pg.evaluate("!!document.querySelector('.tr-ind') && (document.querySelector('.tr-ind .tr-len')||{}).textContent"))
        d0 = pg.evaluate("Ed.pieces[0].tr.dur || TR.byId['whip'].duration.default")
        gb = pg.query_selector(".tr-ind .tr-grip.r")
        if gb:
            bb = gb.bounding_box(); pg.mouse.move(bb["x"]+3, bb["y"]+bb["height"]/2); pg.mouse.down(); pg.mouse.move(bb["x"]+34, bb["y"]+bb["height"]/2, steps=6); pg.mouse.up(); time.sleep(0.3)
            print("transition dur grew on drag:", pg.evaluate(f"Ed.pieces[0].tr.dur > {d0} - 0.001"))
        # animation indicator: add In+Out to the last part and drag the In grip
        pg.evaluate("const p=Ed.pieces[Ed.pieces.length-1]; p.anim={in:{id:'in_zoomin',dur:0.6},out:{id:'out_zoomout',dur:0.6}}; renderTL()"); time.sleep(0.3)
        print("anim indicators:", pg.evaluate("[...document.querySelectorAll('.anim-ind .anim-tag')].map(e=>e.textContent)"))
        ig = pg.query_selector(".anim-ind.in .anim-grip")
        if ig:
            ib = ig.bounding_box(); a0 = pg.evaluate("Ed.pieces[Ed.pieces.length-1].anim.in.dur"); pg.mouse.move(ib["x"]+3, ib["y"]+ib["height"]/2); pg.mouse.down(); pg.mouse.move(ib["x"]+38, ib["y"]+ib["height"]/2, steps=6); pg.mouse.up(); time.sleep(0.3)
            print("in anim dur changed on drag:", pg.evaluate(f"Ed.pieces[Ed.pieces.length-1].anim.in.dur !== {a0}"))
        pg.evaluate("Ed.pieces[Ed.pieces.length-1].anim=null; renderTL()")
        shot(pg, "editor_indicators")
        # preset round-trip: save a text style preset and a (vignette) effect preset via saveSettings, then apply
        pg.evaluate("""(async () => {
          await saveSettings({ ui: { text_presets: [{ name: 'TP', color: '#ff00aa', style: { glow: '#ff00aa' }, tracking: 0.2 }],
                                     fx_presets: [{ name: 'FP', effect: 'fx_vignette', params: { amount: 0.77 } }] } });
        })()"""); time.sleep(0.5)
        pg.click("[data-tab=text]"); time.sleep(0.3)
        print("my text style preset listed:", pg.evaluate("[...document.querySelectorAll('#insp .ts-pick small')].some(e=>e.textContent==='TP')"))
        pg.evaluate("addText(); const t=Ed.texts[Ed.texts.length-1]; applyTextPreset(t, S.state.settings.ui.text_presets[0]); window.__tp=[t.color,t.tracking,!!t.style];")
        print("text preset applies:", pg.evaluate("JSON.stringify(window.__tp)"))
        pg.evaluate("Ed.texts = Ed.texts.filter(t=>t.color!=='#ff00aa'); Ed.sel=null; renderTL()")
        # effect mask: adding a circle mask to a live effect masks the effect canvas in the preview
        pg.evaluate("FX.load()"); time.sleep(0.4)
        pg.evaluate("seek(1); addEffect(FX.byId['fx_invert']); Ed.effects[0].mask={shape:'circle',x:0.5,y:0.5,size:0.35,ratio:1,feather:0.3}; FX.update(video.currentTime)"); time.sleep(0.4)
        print("fx canvas masked:", pg.evaluate("!!(FX.canvas && /url\\(/.test(FX.canvas.style.webkitMaskImage||FX.canvas.style.maskImage||''))"))
        pg.evaluate("Ed.effects=[]; FX.update(video.currentTime); Ed.sel=null; renderTL()")
        # grab frame saves a screenshot; compare toggles the original view
        shots0 = pg.evaluate("S.lib.items.filter(e=>e.kind==='screenshot').length")
        pg.evaluate("seek(2.0)"); time.sleep(0.2)
        pg.evaluate("grabFrame()"); time.sleep(1.0)
        print("grab frame added a screenshot:", pg.evaluate(f"S.lib.items.filter(e=>e.kind==='screenshot').length > {shots0}"))
        pg.evaluate("setCompare(true)")
        print("compare shows the original:", pg.evaluate("document.getElementById('ed-box').classList.contains('comparing')"))
        pg.evaluate("setCompare(false)")
        # audio volume keyframes (ducking): the track panel adds keyframes that interpolate and show on the lane
        pg.evaluate("Ed.sel={type:'track',t:0}; renderInspector('part')"); time.sleep(0.2)
        pg.evaluate("const tr=Ed.tracks[0]; seek(0); trkEnsureKf(tr,0); tr.vk[0].v=1; seek(1.5); trkEnsureKf(tr,1.5); tr.vk[1].v=0.1; renderTL(); renderInspector('part')"); time.sleep(0.2)
        print("volume keyframes interpolate:", pg.evaluate("Math.abs(trackVolAt(Ed.tracks[0],0.75)-0.55)<0.05"), "dots:", pg.evaluate("document.querySelectorAll('.lane.audio .vk-dot').length"))
        pg.evaluate("delete Ed.tracks[0].vk; Ed.sel=null; renderTL()")
        # mute a range on the first audio track by dragging
        lane = pg.query_selector(".lane.audio").bounding_box()
        pg.mouse.move(x(5), lane["y"] + 20); pg.mouse.down(); pg.mouse.move(x(6.5), lane["y"] + 20, steps=6); pg.mouse.up()
        time.sleep(0.3)
        pg.click(".tabs [data-tab=export]"); time.sleep(0.3)
        pg.click("#tp-ratio"); time.sleep(0.4)
        shot(pg, "editor_ratio_menu")
        pg.click('#ratio-menu .rm-item:has-text("9:16")'); time.sleep(0.4)
        shot(pg, "editor_vertical")
        print("segments:", pg.evaluate("JSON.stringify(keptSegs())"), "final:", pg.inner_text("#ed-final"))
        jobs_before = pg.evaluate("api('exports').then(r => r.jobs.length)")
        pg.click("#ed-export"); time.sleep(1.2)
        shot(pg, "export_dialog")
        jobs_after_open = pg.evaluate("api('exports').then(r => r.jobs.length)")
        print("export dialog open:", pg.query_selector("#xd") is not None, "jobs started by opening it:", jobs_after_open - jobs_before)
        pg.select_option("select[aria-label='Frame rate']", "24"); time.sleep(0.3)
        print("jobs started by changing a setting:", pg.evaluate("api('exports').then(r => r.jobs.length)") - jobs_before)
        pg.click(".xd-sec:has-text('Audio file') .switch input"); time.sleep(0.5)
        shot(pg, "export_dialog_audio")
        pg.click("#xd-go"); time.sleep(1)
        wait_js(pg, "XD.view === 'done'", 180)
        shot(pg, "export_done")
        print("export dialog jobs:", pg.evaluate("JSON.stringify(XD.jobs.map(j => [j.kind, j.state, j.result && [j.result.height, Math.round(j.result.fps || 0), j.result.codec, j.result.audio_codec]]))"))
        pg.click(".xd-foot .btn.primary"); time.sleep(0.4)
        wait_js(pg, "Ed.job && ['done','error'].includes(Ed.job.state)", 180)
        print("export:", pg.evaluate("JSON.stringify({s: Ed.job.state, e: Ed.job.error, size: Ed.job.size, path: Ed.job.path})"))
        out_path = pg.evaluate("Ed.job.path")
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height:format=duration", "-of", "json", out_path], capture_output=True, text=True)
        print("ffprobe:", r.stdout.replace("\n", " "))
        shot(pg, "editor_exported")
        pg.keyboard.press("Shift+Slash"); time.sleep(0.4)
        shot(pg, "editor_shortcuts")
        pg.keyboard.press("Escape"); time.sleep(0.2)
        pg.click("[data-tab=info]"); time.sleep(0.4)
        shot(pg, "editor_info")
        # right-click menus and copy/paste attributes (while the editor is still open)
        pg.click("[data-tab=part]"); time.sleep(0.3)
        pg.evaluate("seek(1); addText(); Ed.texts[Ed.texts.length-1].text='Menu A'; Ed.texts[Ed.texts.length-1].color='#fbbf24'; Ed.texts[Ed.texts.length-1].size=12; Ed.texts[Ed.texts.length-1].style={o2:'#fff',glow:'#ff6a00'}; document.activeElement.blur(); renderTL()"); time.sleep(0.3)
        pg.evaluate("seek(5); addText(); Ed.texts[Ed.texts.length-1].text='Menu B'; document.activeElement.blur(); renderTL()"); time.sleep(0.3)
        pg.keyboard.press("Escape")
        ta = pg.evaluate("Ed.texts[Ed.texts.length-2].id"); tb = pg.evaluate("Ed.texts[Ed.texts.length-1].id")
        box = pg.query_selector(f"[data-blk=text][data-id='{ta}']").bounding_box()
        pg.mouse.click(box["x"]+box["width"]/2, box["y"]+box["height"]/2, button="right"); time.sleep(0.4)
        shot(pg, "timeline_menu")
        print("menu items:", pg.evaluate("$$('.menu button').length"))
        pg.click(".menu button:has-text('Copy attributes')"); time.sleep(0.3)
        box2 = pg.query_selector(f"[data-blk=text][data-id='{tb}']").bounding_box()
        pg.mouse.click(box2["x"]+box2["width"]/2, box2["y"]+box2["height"]/2, button="right"); time.sleep(0.4)
        pg.click(".menu button:has-text('Paste attributes')"); time.sleep(0.3)
        print("paste attrs kept text, took style:", pg.evaluate(f"(t => t.text==='Menu B' && t.color==='#fbbf24' && t.size===12 && !!t.style)(Ed.texts.find(x=>x.id==='{tb}'))"))
        pg.evaluate(f"Ed.sel={{type:'text',id:'{tb}'}}; Ed.multi=[]"); pg.keyboard.press("Control+c"); pg.evaluate("seek(8)"); pg.keyboard.press("Control+v"); time.sleep(0.3)
        print("pasted copy count:", pg.evaluate("Ed.texts.filter(t=>t.text==='Menu B').length"))
        pg.keyboard.press("v"); time.sleep(0.2)
        print("turn off hides it:", pg.evaluate("!!Ed.sel && !!(findItem(Ed.sel.type, Ed.sel.id)||{}).hidden"))
        pg.keyboard.press("v"); time.sleep(0.2)
        pg.evaluate("Ed.texts = Ed.texts.filter(t => !t.text.startsWith('Menu')); Ed.sel=null; Ed.multi=[]; renderTL()")
        pg.click("#ed-back"); time.sleep(1)
        print("saved project:", pg.evaluate(f"api('projects').then(r => r.length)"))
        pg.click("[data-nav=home]"); time.sleep(1.2)
        shot(pg, "home_full")
        # multi-select must work on the HOME grid too, not just the library
        hc = pg.query_selector_all("[data-page=home] .card")
        print("home cards:", len(hc))
        hm = json.loads(pg.evaluate("""JSON.stringify({rows: [...document.querySelectorAll('[data-page=home] .home-row h2')].map(e => e.firstChild.textContent),
            bar: !!document.querySelector('[data-page=home] .home-bar button.primary'), tiles: document.querySelectorAll('[data-page=home] .game-tile').length,
            streak: !!document.querySelector('[data-page=home] .streak-card'), wave: !!document.querySelector('#home-wave')})"""))
        print("home (Medal-style):", hm)
        if "Catch up" not in hm["rows"] or "Your games" not in hm["rows"] or not hm["bar"] or not hm["tiles"] or hm["streak"] or hm["wave"]:
            errors.append(f"home should be a slim bar plus Medal-style rows (Catch up, Your games, no streak): {hm}")
        dot = pg.evaluate("(() => { const p = document.querySelector('#rec-pill'); return JSON.stringify({ready: p.classList.contains('ready'), live: p.classList.contains('live'), text: getComputedStyle(document.querySelector('#rec-pill-text')).display}); })()")
        print("sidebar capture dot:", dot)
        if '"text":"none"' not in dot or '"ready":true' not in dot: errors.append(f"the sidebar indicator should be just a dot, bright once a full clip is ready: {dot}")
        if len(hc) >= 2:
            pg.click("[data-page=home] .card >> nth=0 >> .ck", force=True); time.sleep(0.2)
            pg.keyboard.down("Shift"); pg.click("[data-page=home] .card >> nth=1"); pg.keyboard.up("Shift"); time.sleep(0.3)
            n = pg.evaluate("LV.sel.size")
            bar = pg.query_selector(".selbar") is not None
            print("home selection:", n, "selbar:", bar)
            shot(pg, "home_multiselect")
            if n < 2 or not bar: errors.append(f"home multi-select failed: sel={n} selbar={bar}")
            pg.keyboard.press("Escape"); time.sleep(0.3)
            if pg.evaluate("LV.sel.size") != 0: errors.append("Escape did not clear home selection")
        if hm["tiles"]:
            pg.click("[data-page=home] .game-tile >> nth=0"); time.sleep(0.6)
            gf = pg.evaluate("JSON.stringify({page: S.page, game: LV.game})")
            print("game tile ->", gf)
            if '"page":"library"' not in gf or '"game":"all"' in gf: errors.append(f"a game tile should open the library filtered to that game: {gf}")
            pg.evaluate("LV.game = 'all'")
        # a full recording of several screens: its videos are grouped, and the editor shows the screen switcher for it
        pg.evaluate("api('record', {on: true})"); time.sleep(6); pg.evaluate("api('record', {on: false})")
        wait_js(pg, "S.lib && S.lib.items.filter(e => e.kind === 'recording').length >= 2", 90); time.sleep(1)
        recg = json.loads(pg.evaluate("JSON.stringify(S.lib.items.filter(e => e.kind === 'recording').map(e => [e.source, e.group]))"))
        print("recording sources + groups:", recg)
        if len({g for _, g in recg}) != 1 or not recg[0][1]: errors.append(f"a recording's screens should be saved as one group: {recg}")
        rid = pg.evaluate("S.lib.items.find(e => e.kind === 'recording').id")
        pg.evaluate(f"openEditor('{rid}')"); wait_js(pg, f"Ed.id === '{rid}' && !!Ed.a", 60); time.sleep(1)
        n_rec_scr = pg.eval_on_selector_all("#ed-screens .ed-scr", "e => e.length")
        pg.evaluate("S.lib.items.forEach(e => { if (e.kind === 'recording') e.group = null; }); renderScreens()")   # like a recording saved before grouping
        n_old_scr = pg.eval_on_selector_all("#ed-screens .ed-scr", "e => e.length")
        print("recording screen switcher:", n_rec_scr, "| for an older ungrouped recording:", n_old_scr)
        if n_rec_scr < 2: errors.append(f"the editor should offer the other screens of a recording, got {n_rec_scr}")
        if n_old_scr < 2: errors.append(f"older recordings (saved before grouping) should still get the switcher, got {n_old_scr}")
        shot(pg, "editor_recording_screens")
        pg.evaluate("loadLibrary()"); pg.click("#ed-back") if pg.query_selector("#ed-back") else None; time.sleep(0.5)
        # Record picker (like OBS): monitors down the side; for each, the whole screen + the apps on it; numbered picks
        pg.evaluate("go('home')"); time.sleep(0.8)
        pg.click("[data-page=home] .home-bar .acts button:has-text('Record')"); wait_js(pg, "!!document.querySelector('#rp .rp-tile')", 20); time.sleep(0.6)
        tabs = pg.eval_on_selector_all("#rp .rp-scr b", "e => e.map(x => x.textContent)")
        s1 = pg.eval_on_selector_all("#rp .rp-tile b", "e => e.map(x => x.textContent)")
        pg.click("#rp [data-pick='window-discord.exe']"); time.sleep(0.3)
        pg.click("#rp .rp-scr >> nth=1"); time.sleep(0.4)
        s2 = pg.eval_on_selector_all("#rp .rp-tile b", "e => e.map(x => x.textContent)")
        pg.click("#rp [data-pick='screen-1']"); time.sleep(0.3)
        badges = pg.evaluate("JSON.stringify([...document.querySelectorAll('#rp .rp-tile.on')].map(t => [t.dataset.pick, t.querySelector('.rp-n')?.textContent]))")
        chips = pg.eval_on_selector_all("#rp .rp-chip", "e => e.map(x => x.textContent)")
        go = pg.text_content("#rp-go")
        shot(pg, "record_picker")
        print("record picker tabs:", tabs, "| Screen 1 tiles:", s1, "| Screen 2 tiles:", s2, "| picked:", chips, badges, "| button:", go)
        if tabs != ["Screen 1", "Screen 2"]: errors.append(f"the picker should list each monitor: {tabs}")
        if not (s1 and s1[0] == "Whole Screen 1" and "Discord" in s1 and "Roblox" in s1 and "YouTube - Google Chrome" not in s1): errors.append(f"Screen 1 should show the whole screen and the apps on it: {s1}")
        if not (s2 and s2[0] == "Whole Screen 2" and "YouTube - Google Chrome" in s2): errors.append(f"Screen 2 should show its own apps: {s2}")
        if len(chips) != 3 or not chips[1].startswith("2") or "Discord" not in chips[1] or not chips[2].startswith("3"): errors.append(f"picks should be numbered in the order they were picked: {chips}")
        if "Record 3 things" not in (go or ""): errors.append(f"the record button should say how many: {go}")
        pg.click(".modal button:has-text('Cancel')"); time.sleep(0.3)
        # Home: what clips save - every monitor by default; click one to leave it out, again to put it back
        hc0 = pg.eval_on_selector_all("[data-page=home] .clipsrc .cs:not(.cs-win)", "e => e.map(x => [x.textContent, x.classList.contains('on')])")
        pg.click("[data-page=home] .clipsrc .cs:has-text('Screen 2')"); time.sleep(1.2)
        off = pg.evaluate("JSON.stringify({every: S.state.settings.clip_every_screen, screens: S.state.settings.screens})")
        pg.click("[data-page=home] .clipsrc .cs:has-text('Screen 2')"); time.sleep(1.2)
        on = pg.evaluate("S.state.settings.clip_every_screen")
        print("home clip chips:", hc0, "| Screen 2 off ->", off, "| back on -> every:", on)
        if not hc0 or not all(o for _, o in hc0): errors.append(f"clips should record every monitor by default: {hc0}")
        if '"every":false' not in off or '"screens":[0]' not in off.replace(" ", ""): errors.append(f"clicking a monitor off on Home should leave it out of clips: {off}")
        if on is not True: errors.append("clicking it back on should return to every monitor")
        pg.click("[data-nav=exports]"); time.sleep(1)
        shot(pg, "exports_done")

        # Themes + light mode spot check
        for th in ("midnight", "glacier"):
            pg.evaluate(f"saveSettings({{ui: {{theme: '{th}'}}}}, true)"); time.sleep(0.6)
            pg.click("[data-nav=library]"); time.sleep(0.8)
            shot(pg, f"theme_{th}")
        pg.evaluate("saveSettings({ui: {theme: 'obsidian'}}, true)")
        # Narrow window
        pg.set_viewport_size({"width": 1000, "height": 700}); time.sleep(0.8)
        shot(pg, "narrow_library")
        b.close()
finally:
    app.terminate()
    try:
        out = app.communicate(timeout=15)[0]
    except subprocess.TimeoutExpired:
        app.kill(); out = app.communicate()[0]
    print("---- console errors ----")
    for e in errors: print(e)
    print("---- app log tail ----")
    print("\n".join(out.splitlines()[-25:]))
