"""Backend walk-through in preview mode (Linux/macOS or Windows): saving, library, cleanup and every export type.
Run from the repo root: python tests/backend_test.py"""
import json, os, sys, time, tempfile, subprocess, shutil
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
tmp = tempfile.mkdtemp(); os.environ["XDG_CONFIG_HOME"] = tmp
sys.path.insert(0, str(ROOT))
from app.util import setup_logging; setup_logging()
import logging; logging.getLogger().setLevel(logging.WARNING)
from app.settings import Settings
Settings().update({"clips_dir": f"{tmp}/clips", "clip_seconds": 6, "clip_long_seconds": 10, "fps": 30, "screens": [0], "clip_every_screen": False,
                   "windows": [{"exe": "RobloxPlayerBeta.exe", "title": "Roblox"}]})
from app.core import App
from app.server import Server
app = App(); srv = Server(app, str(ROOT / "ui")); app.server = srv; srv.start()
events = []
orig = srv.broadcast
def spy(ev, data):
    events.append(ev); orig(ev, data)
srv.broadcast = spy
app.boot()
api = lambda n, **k: app.api.call(n, k)
def wait(pred, t=60):
    end = time.time() + t
    while time.time() < end:
        if pred(): return True
        time.sleep(0.2)
    return False
time.sleep(11)
# --- leftover recording from a "crash" -> recovery
api("clip_now"); wait(lambda: "clip_saved" in events, 40)
lib = api("library")["items"]; print("clips after save:", len(lib), [ (e["source"], e["duration"], e["kind"]) for e in lib])
shots = api("screenshot"); print("screenshot:", [(s["kind"], s["width"], s["height"]) for s in shots])
rid = app.recorder.start_recording("manual"); time.sleep(3); print("bookmark at", api("bookmark")); time.sleep(3)
api("record", on=False); wait(lambda: "recording_saved" in events, 60)
recs = [e for e in api("library")["items"] if e["kind"] == "recording"]
print("recordings:", [(r["source"], r["duration"], len(r["markers"])) for r in recs])
if len(recs) > 1:   # every screen of one recording is grouped, so the editor can switch between them
    assert len({r["group"] for r in recs}) == 1 and recs[0]["group"], ("a recording's screens should share a group", [(r["source"], r["group"]) for r in recs])
    print("recording group:", recs[0]["group"], "for", len(recs), "sources")

# --- the Record picker: record only what was picked; an app that isn't normally captured gets its own capture just for it
def _record(picks, secs=5, n=1):
    recs_now = lambda: [e for e in api("library")["items"] if e["kind"] == "recording"]
    before = {e["id"] for e in recs_now()}
    rid = app.recorder.start_recording("manual", picks=picks); assert rid, "recording didn't start"
    time.sleep(secs); app.recorder.stop_recording()
    assert wait(lambda: any(e["id"] not in before for e in recs_now()), 60), "recording wasn't saved"
    wait(lambda: sum(e["id"] not in before for e in recs_now()) >= n, 30)   # each source finishes on its own
    return sorted(e["source"] for e in recs_now() if e["id"] not in before)
only = _record([{"kind": "screen", "index": 0}])
print("picked Screen 1 only ->", only)
assert only == ["Screen 1"], ("recording should hold only what was picked", only)
runners0 = [r.spec.id for r in app.recorder.runners]
both = _record([{"kind": "screen", "index": 0}, {"kind": "window", "exe": "Discord.exe", "title": "Discord"}], secs=7, n=2)
print("picked Screen 1 + Discord (not normally captured) ->", both, "| captures after:", [r.spec.id for r in app.recorder.runners])
assert both == ["Discord", "Screen 1"], ("an app that isn't normally captured should be recorded when picked", both)
assert [r.spec.id for r in app.recorder.runners] == runners0, "the extra capture for the recording should stop when it ends"
assert not (app.recorder.buffer_dir / "window-Discord.exe").exists(), "the extra capture's scratch files should be removed"
app.settings.update({"record_picks": [{"kind": "screen", "index": 0}]})
assert app.recorder._pick_runners(app.settings["record_picks"])[0][0].spec.id == "screen-0"
hot = _record(None)   # the Record hotkey: no picker, so the last picks
print("Record hotkey (no picks given) ->", hot)
assert hot == ["Screen 1"], ("the hotkey should record the last picks", hot)
app.settings.update({"record_picks": None})
# clips record every monitor by default (the setting this test turned off)
app.settings.update({"clip_every_screen": True}); every = [s.id for s in app.recorder.video_specs()]
app.settings.update({"clip_every_screen": False}); picked = [s.id for s in app.recorder.video_specs()]
print("clip every monitor ->", every, "| off ->", picked)
assert {"screen-0", "screen-1"} <= set(every) and "screen-1" not in picked, ("every-monitor clips setting", every, picked)
# crash recovery: fake an orphaned .ts
seg = sorted((app.recorder.buffer_dir / "screen-0").rglob("seg*.ts"))[:3]  # pieces live in per-run folders
orphan = app.library.meta / "recording" / "deadbeef-screen-0-1.ts"
with open(orphan, "wb") as f:
    for s in seg: f.write(s.read_bytes())
orphan.with_suffix(".json").write_text(json.dumps({"game": "Crashy", "started": time.time()-60, "markers": [{"t": 1, "label": "Bookmark"}], "tracks": ["Game & PC"]}))
rec = app.recorder.recover(); print("recovered:", [(r["title"], r["kind"]) for r in rec])
# --- folders, favourite, trash
items = api("library")["items"]; ids = [e["id"] for e in items if e["kind"] == "clip"]
f = api("folder_create", name="Best plays", ids=ids[:1]); api("favorite", ids=ids[:1], value=True)
print("folders:", api("library")["folders"])
print("cleanup plan (0 GB limit):", [(i["title"], i["reason"]) for i in api("cleanup_plan", max_gb=0.0000001)["items"]][:4])
api("delete", ids=ids[1:2]); print("deleted:", len(api("deleted")), "| restore ->", api("restore", ids=ids[1:2]), len(api("deleted")))
st = api("storage"); print("storage:", {k: st[k] for k in ("count", "total", "trash")}, [g["game"] for g in st["by_game"]])
# --- assets for overlays
assets_dir = app.assets.root / "images"
subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=red@0.8:s=200x120,format=rgba", "-frames:v", "1", str(assets_dir / "sticker.png")])
subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=160x90:r=10:d=1", str(assets_dir / "meme.gif")])
al = api("assets"); print("assets:", len(al), [a["id"] for a in al if a["kind"] == "image"])
stk = [a for a in al if a.get("pack") == "Waver stickers"]  # Waver's own sticker pack, drawn on first use
from app.stickers import STICKERS
assert len(stk) == len(STICKERS) and len(stk) >= 30 and all(app.assets.path(a["id"]).stat().st_size > 2000 for a in stk), stk[:3]
try:
    app.assets.delete(stk[0]["id"])
    raise SystemExit("a built-in sticker could be deleted")
except PermissionError:
    pass
print("stickers:", len(stk), stk[0]["name"], stk[-1]["name"])

# --- launch on Windows startup, into the tray (default on; disclosed via Settings) ---
from app.settings import DEFAULTS
from app.core import _launch_command
assert DEFAULTS["start_with_windows"] is True, "start_with_windows should default on"
assert DEFAULTS["close_to_tray"] is True, "close_to_tray should default on"
cmd = _launch_command("--minimized")
assert cmd.endswith("--minimized"), cmd            # Windows runs it quietly into the tray
# an upgrading user with it previously unset gets it turned on (settings_version < 3 migration)
mig = tempfile.mkdtemp()
Path(mig, "settings.json").write_text(json.dumps({"settings_version": 2, "clips_dir": mig}))
st = Settings(Path(mig, "settings.json"))
assert st["start_with_windows"] is True, "upgrade migration should enable start_with_windows"
print("startup:", "default on,", "migrates on,", "cmd ends with --minimized")
clip = next(e for e in api("library")["items"] if e["kind"] == "clip" and e["source"] == "Screen 1")
assets = api("editor_load", id=clip["id"]); print("editor tracks:", [t["name"] for t in assets["tracks"]], "markers:", assets["markers"])
api("project_save", id=clip["id"], data={"segments": [[0, 2]]}); print("projects:", len(api("projects")))
proj = {"clip_id": clip["id"], "segments": [{"a": 0.3, "b": 2.5, "speed": 1}, {"a": 3.0, "b": 5.5, "speed": 0.5}],
        "tracks": [{"index": 0, "volume": 1.4, "mutes": [[1, 1.4]]}, {"index": 1, "muted": True}, {"index": 2, "volume": 0.6}],
        "texts": [{"text": "CLUTCH", "start": 0.5, "end": 4.0, "pos": "top", "size": 9, "font": "impact", "color": "#ffc94d", "background": True}],
        "overlays": [{"asset": "images/sticker.png", "start": 1, "end": 3, "x": 0.8, "y": 0.8, "w": 0.2, "opacity": 0.6},
                     {"asset": "images/meme.gif", "start": 3, "end": 5, "x": 0.3, "y": 0.3, "w": 0.3}],
        "sfx": [{"asset": "originals/Impact.wav", "start": 1.0, "volume": 1}, {"asset": "originals/Whoosh.wav", "start": 3.1, "volume": 0.8}],
        "track_names": [t["name"] for t in assets["tracks"]],
        "export": {"format": "mp4", "resolution": "720", "quality": "medium", "aspect": "vertical", "crop_x": 0.4,
                   "audio": "mix", "fade_in": 0.3, "fade_out": 0.5, "color": {"preset": "cinematic", "saturation": 1.1}, "title": "Full edit"}}
def run_job(job):
    wait(lambda: app.exporter.jobs[job["id"]]["state"] not in ("queued", "running"), 120)
    j = app.exporter.jobs[job["id"]]
    info = app.ff.probe(j["path"]) if j.get("path") else {}
    return j["state"], j["error"], info.get("width"), info.get("height"), round(info.get("duration", 0), 2), len(info.get("audio", [])), j.get("size")
print("edit vertical:", run_job(api("export", project=proj)), "expected dur", round(2.2 + 2.5/0.5, 2))
for fmt, extra in (("gif", {}), ("mp3", {}), ("webm", {}), ("mp4", {"target_mb": 0.3, "audio": "separate", "aspect": "square"})):
    p2 = dict(proj, export=dict(proj["export"], format=fmt, title=f"Edit {fmt} {extra.get('aspect','')}", **extra))
    print(f"edit {fmt}:", run_job(api("export", project=p2)))
print("fast trim:", run_job(api("export_trim", id=clip["id"], a=1, b=4)))
vids = [e["id"] for e in api("library")["items"] if e["kind"] == "clip"][:3]
print("montage:", run_job(api("export_montage", ids=vids, opts={"resolution": "720"})))
proj_tr = {"clip_id": clip["id"], "segments": [{"a": 0.3, "b": 2.0, "speed": 1, "tr": {"id": "whip", "dur": 0.4}},
           {"a": 3.0, "b": 5.0, "speed": 1, "tr": {"id": "signature", "dur": 0.6, "params": {"angle": 90}}}, {"a": 5.0, "b": 5.8, "speed": 1}],
           "tracks": [{"index": 0, "volume": 1}], "track_names": [t["name"] for t in assets["tracks"]],
           "export": {"format": "mp4", "resolution": "720", "quality": "medium", "audio": "mix", "title": "Transitions"}}
print("edit transitions:", run_job(api("export", project=proj_tr)), "expected dur", round(1.7 + 2.0 + 0.8, 2))
proj_an = {"clip_id": clip["id"], "segments": [
    {"a": 0.3, "b": 2.3, "speed": 1, "anim": {"in": {"id": "in_fade", "dur": 0.5}, "out": {"id": "out_zoomin", "dur": 0.4}}, "tr": {"id": "dissolve", "dur": 0.4}},
    {"a": 3.0, "b": 4.5, "speed": 0.5, "anim": {"combo": {"id": "combo_pulse"}}}],
    "tracks": [{"index": 0, "volume": 1}], "track_names": [t["name"] for t in assets["tracks"]],
    "export": {"format": "mp4", "resolution": "720", "quality": "medium", "audio": "mix", "title": "Animations"}}
res = run_job(api("export", project=proj_an))
print("edit animations:", res, "expected dur", round(2.0 + 1.5 / 0.5, 2))
if res[0] == "done":
    pth = app.exporter.jobs[[k for k in app.exporter.jobs][-1]]["path"]
    import subprocess as _sp
    lum = _sp.run([app.ff.path, "-v", "info", "-i", pth, "-vf", "select='lt(n\\,4)',signalstats,metadata=print:key=lavfi.signalstats.YAVG", "-f", "null", "-"],
                  capture_output=True, text=True).stderr
    print("first frames' brightness (fade in starts dark):", [round(float(x.split("=")[1]), 1) for x in lum.split() if "YAVG=" in x][:4])
proj_fx = {"clip_id": clip["id"], "segments": [{"a": 0.3, "b": 3.3, "speed": 1, "tr": {"id": "dissolve", "dur": 0.4}}, {"a": 4.0, "b": 6.0, "speed": 1}],
           "effects": [{"effect": "fx_vignette", "start": 1.0, "end": 2.6, "params": {"amount": 1}}, {"effect": "fx_glitch", "start": 2.2, "end": 4.6}],
           "tracks": [{"index": 0, "volume": 1}], "track_names": [t["name"] for t in assets["tracks"]],
           "export": {"format": "mp4", "resolution": "720", "quality": "medium", "audio": "mix", "title": "Effects"}}
res = run_job(api("export", project=proj_fx))
print("edit effects:", res, "expected dur", round(3.0 + 2.0, 2))
if res[0] == "done":
    pth = app.exporter.jobs[[k for k in app.exporter.jobs][-1]]["path"]
    import subprocess as _sp
    def corner(t):
        o = _sp.run([app.ff.path, "-v", "error", "-ss", str(t), "-i", pth, "-frames:v", "1", "-vf", "crop=64:64:0:0,scale=1:1", "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True).stdout
        return o[0] if o else None
    print("top-left corner brightness outside / inside the vignette:", corner(0.4), corner(1.5))
proj_ov = {"clip_id": clip["id"], "segments": [{"a": 0.0, "b": 4.0, "speed": 1}],
           "overlays": [{"asset": "images/sticker.png", "start": 0.5, "end": 3.0, "x": 0.5, "y": 0.5, "w": 0.3, "anim": {"in": {"id": "in_pop", "dur": 0.6}, "out": {"id": "out_spin", "dur": 0.5}}},
                        {"asset": "images/meme.gif", "start": 1.0, "end": 3.5, "x": 0.25, "y": 0.3, "w": 0.25, "anim": {"loop": {"id": "loop_wiggle", "speed": 2}}}],
           "tracks": [{"index": 0, "volume": 1}], "track_names": [t["name"] for t in assets["tracks"]],
           "export": {"format": "mp4", "resolution": "720", "quality": "medium", "audio": "mix", "title": "Animated stickers"}}
print("edit animated images:", run_job(api("export", project=proj_ov)), "expected dur 4.0")
# --- the export dialog's options, checked with FFprobe on the real files (not the settings that were asked for)
out_dir = Path(tmp) / "Exported elsewhere"; out_dir.mkdir()
def dlg(**kw):
    e = {"format": "mp4", "codec": "h264", "resolution": "source", "quality": "medium", "fps": "source", "audio": "mix", "title": "Dialog", "folder": str(out_dir)}
    e.update(kw)
    return {"clip_id": clip["id"], "segments": [{"a": 1.0, "b": 3.0, "speed": 1}], "tracks": [{"index": 0, "volume": 1}],
            "track_names": [t["name"] for t in assets["tracks"]], "export": e}
def dlg_job(**kw):
    j = api("export", project=dlg(**kw))
    wait(lambda: app.exporter.jobs[j["id"]]["state"] not in ("queued", "running"), 180)
    return app.exporter.jobs[j["id"]]
chk = api("export_check", project=dlg())
assert chk["path"] == str(out_dir / "Dialog.mp4") and not chk["problems"] and chk["in_library"] is False, chk
j = dlg_job(resolution="480", fps="24", quality="custom", mbps=3)
r = j["result"]
print("dialog mp4 480p24 3 Mbps ->", j["state"], j["error"], Path(j["path"]).name, r, "entry:", bool(j["entry"]))
assert j["state"] == "done" and Path(j["path"]).parent == out_dir and r["height"] == 480 and round(r["fps"]) == 24 and r["codec"] == "h264"
assert j["entry"] is None  # saved outside the library: not added to it
chk2 = api("export_check", project=dlg())
assert chk2["renamed"] and chk2["path"] == str(out_dir / "Dialog 2.mp4"), chk2  # never overwrites
j2 = dlg_job()
assert Path(j2["path"]).name == "Dialog 2.mp4" and Path(j["path"]).exists(), j2["path"]
try:
    api("export", project=dlg(folder=str(out_dir / "nope")))
    raise AssertionError("a missing folder should be refused before rendering")
except ValueError as e:
    print("missing folder refused:", e)
opts = app.ff.export_options(); print("export options here:", opts)
cases = [("mov", "h264", {}), ("mkv", "vp9", {}), ("webm", "vp9", {}), ("mp4", "hevc", {}), ("mp4", "h264", {"audio": "none"})]
if "prores" in opts["video"].get("mov", []): cases.append(("mov", "prores", {}))
if "av1" in opts["video"].get("mkv", []): cases.append(("mkv", "av1", {}))
for fmt_, codec_, extra in cases:
    jj = dlg_job(format=fmt_, codec=codec_, title=f"Dialog {fmt_} {codec_}", **extra)
    rr = jj.get("result") or {}
    print(f"dialog {fmt_}/{codec_}{' no sound' if extra else ''}:", jj["state"], jj["error"], Path(jj["path"] or "").suffix, rr.get("codec"), rr.get("audio_codec"), rr.get("audio_tracks"))
    want = {"h264": "h264", "hevc": "hevc", "vp9": "vp9", "av1": "av1", "prores": "prores"}[codec_]
    assert jj["state"] == "done" and Path(jj["path"]).suffix == "." + fmt_ and rr.get("codec") == want, (fmt_, codec_, jj["error"])
    assert rr.get("audio_tracks") == (0 if extra.get("audio") == "none" else 1)
for afmt, extra, want in (("wav", {"audio_rate": "44100", "channels": "mono"}, ("pcm_s16le", 44100, 1)),
                          ("m4a", {"audio_kbps": 128}, ("aac", 48000, 2)), ("flac", {}, ("flac", 48000, 2)), ("mp3", {"audio_kbps": 320}, ("mp3", 48000, 2))):
    if afmt not in opts["audio"]:
        continue
    jj = dlg_job(format=afmt, title=f"Dialog sound {afmt}", **extra)
    rr = jj.get("result") or {}
    print(f"dialog audio {afmt}:", jj["state"], jj["error"], Path(jj["path"] or "").suffix, rr.get("audio_codec"), rr.get("sample_rate"), rr.get("channels"), round(rr.get("duration") or 0, 2))
    assert jj["state"] == "done" and (rr.get("audio_codec"), rr.get("sample_rate"), rr.get("channels")) == want and abs(rr["duration"] - 2.0) < 0.15
# cancelling removes the half-written file
jc = api("export", project=dlg(title="Dialog cancel", resolution="source", quality="max", format="mkv", codec="vp9"))
wait(lambda: app.exporter.jobs[jc["id"]]["state"] == "running", 30); time.sleep(0.4)
api("export_cancel", job_id=jc["id"]); wait(lambda: app.exporter.jobs[jc["id"]]["state"] not in ("queued", "running"), 30)
cleaned = wait(lambda: not list(out_dir.glob("Dialog cancel*")), 15)  # the worker removes the half-written file
print("cancelled:", app.exporter.jobs[jc["id"]]["state"], "half-written file removed:", cleaned)
assert cleaned
# --- the clip card: one window reused, quick clips share a card, sound-only and "while saving" settings respected
from app.main import PulseCard
class FakeWin:
    shows = hides = 0
    def __init__(self):
        self.events = type("E", (), {"loaded": type("L", (), {"__iadd__": lambda s, f: s})()})()
    def show(self): FakeWin.shows += 1
    def hide(self): FakeWin.hides += 1
    def destroy(self): pass
class FakeWebview:
    def create_window(self, *a, **k): return FakeWin()
pulses = []
orig_emit = app.emit
app.emit = lambda ev, data: (pulses.append(data) if ev == "pulse" else None, orig_emit(ev, data))
card = PulseCard(app, FakeWebview(), "http://x/", 380, 104)
card._ensure()  # _make_pulse does this at startup: the one overlay window is created up front
app.settings.update({"pulse": {"enabled": True, "style": "card", "duration": 1.0, "show_saving": False}})
saved_evt = {"entries": [{"id": clip["id"], "duration": 12.0, "game": "Demo"}], "game": "Demo", "failed": []}
card.event("saving", {"wait": 2})
card.event("clip_saved", saved_evt); card.event("clip_saved", saved_evt)
print("card pulses:", [(p["kind"], p.get("count"), p["ms"]) for p in pulses], "shown", FakeWin.shows)
assert [p["kind"] for p in pulses] == ["clip_saved", "clip_saved"] and pulses[-1]["count"] == 2 and pulses[-1]["ms"] == 1000
time.sleep(1.6)
assert FakeWin.hides == 1, FakeWin.hides  # hidden once, after the last card's time (the first timer was replaced)
app.settings.update({"pulse": {"style": "sound"}}); card.event("clip_saved", saved_evt)
app.settings.update({"pulse": {"style": "card", "enabled": False}}); card.event("clip_saved", saved_evt)
assert len(pulses) == 2, "sound-only and turned-off must not show the card"
app.settings.update({"pulse": {"enabled": True, "style": "card", "duration": 2.5, "show_saving": True}})
# nothing to wait for: "Clipped" shows at the key press, and the saved clip fills in that same card (no second pop-in)
shows0 = FakeWin.shows; card.event("saving", {"wait": 0, "seconds": 30}); card.event("clip_saved", saved_evt)
print("instant card:", [(p["kind"], p.get("update")) for p in pulses[-2:]], "popped in", FakeWin.shows - shows0)
assert [(p["kind"], p.get("update")) for p in pulses[-2:]] == [("saving", False), ("clip_saved", True)] and FakeWin.shows - shows0 == 1
card.event("saving", {"wait": 5}); card.event("clip_saved", saved_evt)
assert pulses[-1]["update"] is False, "after a real wait (filling / after-key seconds) the saved card is shown fresh"
app.emit = orig_emit
# mic test ("Let's check"): records from the chosen mic, gives a live level, saves a WAV the page can play back
from app import audio as _audio
r0 = api("mic_test_start", device="")
time.sleep(2.0)
lv = api("mic_test_level")
res = api("mic_test_stop")
import wave as _wave
from app.util import data_dir as _dd
wav = _dd() / "sounds" / "mictest" / res["url"].split("/")[-1] if res.get("url") else None
print("mic test:", lv, {k: res[k] for k in ("ok", "seconds", "peak", "device")}, "wav:", wav and wav.exists())
assert res["ok"] and res["seconds"] >= 1.5 and res["peak"] > 0.05 and wav.exists()
with _wave.open(str(wav)) as w:
    assert abs(w.getnframes() / w.getframerate() - res["seconds"]) < 0.2
assert api("mic_test_stop")["ok"] is False   # nothing running
_dl = """[in#0 @ 000001] "OBS Virtual Camera" (video)
[in#0 @ 000001]   Alternative name "@device_sw_{860BB310}\\{A3FCE0F5}"
[in#0 @ 000001] "Microphone (Yeti Stereo Microphone)" (audio)
[in#0 @ 000001]   Alternative name "@device_cm_{33D9A762}\\wave_{1A2B}"
[in#0 @ 000001] "Headset Microphone (Arctis 7 Chat)" (audio)
[in#0 @ 000001]   Alternative name "@device_cm_{33D9A762}\\wave_{3C4D}"
"""
assert _audio.parse_dshow_list(_dl) == {"Microphone (Yeti Stereo Microphone)": "@device_cm_{33D9A762}\\wave_{1A2B}",
                                        "Headset Microphone (Arctis 7 Chat)": "@device_cm_{33D9A762}\\wave_{3C4D}"}, _audio.parse_dshow_list(_dl)
assert _audio.mic_key("Microphone (2- USB Mic)") == _audio.mic_key("Microphone (3- USB Mic)") != _audio.mic_key("Microphone (Realtek)")

# --- captions: .srt/.vtt written next to the video with times mapped through cuts and speed
cap_dir = Path(tmp) / "Captions"; cap_dir.mkdir()
cap_proj = {"clip_id": clip["id"], "segments": [{"a": 0.0, "b": 2.0, "speed": 1}, {"a": 4.0, "b": 6.0, "speed": 0.5}],
            "tracks": [{"index": 0, "volume": 1}], "track_names": [t["name"] for t in assets["tracks"]],
            "captions": [{"start": 0.5, "end": 1.5, "text": "First line"}, {"start": 5.0, "end": 6.0, "text": "Second line"}],
            "export": {"format": "mp4", "resolution": "480", "quality": "low", "audio": "mix", "title": "Capped", "folder": str(cap_dir), "caption_file": "both"}}
cj = api("export", project=cap_proj)
wait(lambda: app.exporter.jobs[cj["id"]]["state"] not in ("queued", "running"), 180)
cjob = app.exporter.jobs[cj["id"]]
srt = (cap_dir / "Capped.srt"); vtt = (cap_dir / "Capped.vtt")
print("caption export:", cjob["state"], "files:", cjob.get("captions"), "srt exists:", srt.exists(), "vtt exists:", vtt.exists())
assert cjob["state"] == "done" and srt.exists() and vtt.exists()
srt_text = srt.read_text()
# clip 5.0..6.0 in the half-speed second segment maps to output 4.0..6.0
assert "00:00:00,500 --> 00:00:01,500" in srt_text and "First line" in srt_text, srt_text
assert "00:00:04,000 --> 00:00:06,000" in srt_text and "Second line" in srt_text, srt_text
assert vtt.read_text().startswith("WEBVTT")

# --- effect parameter keyframes: a vignette whose strength rises over its stretch darkens the corner more by the end
(Path(tmp) / "kf").mkdir(exist_ok=True)
kf_proj = {"clip_id": clip["id"], "segments": [{"a": 0.0, "b": 4.0, "speed": 1}],
           "effects": [{"id": "e1", "effect": "fx_vignette", "start": 0.5, "end": 3.5, "params": {"amount": 0.05, "size": 0.5},
                        "pk": [{"t": 0.5, "params": {"amount": 0.02}}, {"t": 3.5, "params": {"amount": 1.0}}]}],
           "tracks": [{"index": 0, "volume": 1}], "track_names": [t["name"] for t in assets["tracks"]],
           "export": {"format": "mp4", "resolution": "480", "quality": "medium", "audio": "mix", "title": "KF effect", "folder": str(Path(tmp) / "kf")}}
kj = api("export", project=kf_proj)
wait(lambda: app.exporter.jobs[kj["id"]]["state"] not in ("queued", "running"), 180)
kjob = app.exporter.jobs[kj["id"]]
print("keyframed effect export:", kjob["state"], kjob["error"])
assert kjob["state"] == "done", kjob["error"]
import subprocess as _sp2
def corner_lum(pth, t):
    o = _sp2.run([app.ff.path, "-v", "error", "-ss", str(t), "-i", pth, "-frames:v", "1", "-vf", "crop=48:48:0:0,scale=1:1", "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True).stdout
    return o[0] if o else None
early, late = corner_lum(kjob["path"], 0.8), corner_lum(kjob["path"], 3.2)
print("vignette corner brightness early vs late (should drop):", early, late)
assert early is not None and late is not None and early - late > 25, (early, late)

# --- effect masks: a linear-masked invert affects only one side; the other side matches the un-effected export
(Path(tmp) / "mask").mkdir(exist_ok=True)
def mask_job(effects, title):
    pr = {"clip_id": clip["id"], "segments": [{"a": 0.0, "b": 3.0, "speed": 1}], "effects": effects,
          "tracks": [{"index": 0, "volume": 1}], "track_names": [t["name"] for t in assets["tracks"]],
          "export": {"format": "mp4", "resolution": "480", "quality": "high", "audio": "mix", "title": title, "folder": str(Path(tmp) / "mask")}}
    j = api("export", project=pr)
    wait(lambda: app.exporter.jobs[j["id"]]["state"] not in ("queued", "running"), 180)
    return app.exporter.jobs[j["id"]]
import subprocess as _sp3
def half_luma(pth, side):
    x = "0" if side == "left" else "iw/2"
    o = _sp3.run([app.ff.path, "-v", "error", "-ss", "1.5", "-i", pth, "-frames:v", "1", "-vf", f"crop=iw/2:ih:{x}:0,scale=1:1", "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True).stdout
    return o[0] if o else None
plain = mask_job([], "Plain")
masked = mask_job([{"id": "e1", "effect": "fx_invert", "start": 0.0, "end": 3.0, "params": {"mode": 0},
                    "mask": {"shape": "linear", "angle": 90, "feather": 0.04, "x": 0.5, "y": 0.5}}], "Masked")
full = mask_job([{"id": "e1", "effect": "fx_invert", "start": 0.0, "end": 3.0, "params": {"mode": 0}}], "Full")
pL, pR = half_luma(plain["path"], "left"), half_luma(plain["path"], "right")
mL, mR = half_luma(masked["path"], "left"), half_luma(masked["path"], "right")
fR = half_luma(full["path"], "right")
print("plain L/R:", pL, pR, "masked L/R:", mL, mR, "full R:", fR)
assert plain["state"] == masked["state"] == full["state"] == "done"
# masked: left is inverted (differs from plain left), right matches plain (mask excludes it); full inverts the right too
assert abs(mL - pL) > 25, (mL, pL)        # left side changed by the effect
assert abs(mR - pR) < 12, (mR, pR)        # right side left alone by the mask
assert abs(fR - pR) > 25, (fR, pR)        # without a mask the right side inverts

# --- sound-effect fade: the same sfx faded in is quieter overall than un-faded (tracks muted so only the sfx plays)
snd = next((a for a in api("assets") if a.get("kind") == "sound"), None)
if snd:
    sdur = app.ff.probe(app.assets.path(snd["id"])).get("duration", 1.0) or 1.0
    (Path(tmp) / "fade").mkdir(exist_ok=True)
    def sfx_job(fade, title):
        pr = {"clip_id": clip["id"], "segments": [{"a": 0.0, "b": max(1.5, min(4.0, sdur)), "speed": 1}],
              "tracks": [{"index": i, "muted": True} for i in range(len(assets["tracks"]))],
              "sfx": [{"asset": snd["id"], "start": 0.0, "volume": 1.0, "dur": sdur,
                       "fade_in": min(1.2, sdur * 0.8) if fade else 0, "fade_out": 0}],
              "track_names": [t["name"] for t in assets["tracks"]],
              "export": {"format": "mp4", "resolution": "480", "quality": "low", "audio": "mix", "title": title, "folder": str(Path(tmp) / "fade")}}
        j = api("export", project=pr)
        wait(lambda: app.exporter.jobs[j["id"]]["state"] not in ("queued", "running"), 180)
        return app.exporter.jobs[j["id"]]
    import subprocess as _sp4, re as _re
    def mean_db(pth):
        out = _sp4.run([app.ff.path, "-hide_banner", "-i", pth, "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True).stderr
        m = _re.search(r"mean_volume:\s*(-?[\d.]+) dB", out)
        return float(m.group(1)) if m else None
    jf, jp = sfx_job(True, "SfxFaded"), sfx_job(False, "SfxPlain")
    df, dp = mean_db(jf["path"]), mean_db(jp["path"])
    print("sfx mean volume faded vs plain (dB):", df, dp)
    assert jf["state"] == jp["state"] == "done" and df is not None and dp is not None and df < dp - 1.5, (df, dp)

# --- audio volume keyframes (ducking): a track keyframed down in the middle is quieter there than at the ends
(Path(tmp) / "duck").mkdir(exist_ok=True)
duck_proj = {"clip_id": clip["id"], "segments": [{"a": 0.0, "b": 3.0, "speed": 1}],
             "tracks": [{"index": 0, "volume": 1.0, "vk": [{"t": 0.0, "v": 1.0}, {"t": 1.5, "v": 0.08}, {"t": 3.0, "v": 1.0}]}]
                       + [{"index": i, "muted": True} for i in range(1, len(assets["tracks"]))],
             "track_names": [t["name"] for t in assets["tracks"]],
             "export": {"format": "mp4", "resolution": "480", "quality": "low", "audio": "mix", "title": "Ducked", "folder": str(Path(tmp) / "duck")}}
dj = api("export", project=duck_proj)
wait(lambda: app.exporter.jobs[dj["id"]]["state"] not in ("queued", "running"), 180)
djob = app.exporter.jobs[dj["id"]]
import subprocess as _sp5, re as _re2
def seg_db(pth, ss, d):
    out = _sp5.run([app.ff.path, "-hide_banner", "-ss", str(ss), "-t", str(d), "-i", pth, "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True).stderr
    m = _re2.search(r"mean_volume:\s*(-?[\d.]+) dB", out)
    return float(m.group(1)) if m else None
ends, mid = seg_db(djob["path"], 0.0, 0.4), seg_db(djob["path"], 1.3, 0.4)
from app.editor import volume_expr
print("volume expr:", volume_expr(duck_proj["tracks"][0]["vk"])[:60], "...")
print("ducked track dB start vs middle:", ends, mid)
assert djob["state"] == "done" and ends is not None and mid is not None and ends - mid > 8, (ends, mid)

# --- reorder: the export must play parts in the order the editor sends (keptSegs), not re-sorted by source time ---
from app.editor import _segments
# default (already source-ascending) is unchanged
d_segs, _, _, _ = _segments({"segments": [{"a": 0, "b": 4, "speed": 1}, {"a": 4, "b": 8, "speed": 1}]}, 8)
# reordered: second source half sent first -> must come out first (no re-sort)
r_segs, _, _, _ = _segments({"segments": [{"a": 4, "b": 8, "speed": 1}, {"a": 0, "b": 4, "speed": 1}]}, 8)
print("export order default:", [s[0] for s in d_segs], "| reordered:", [s[0] for s in r_segs])
assert [s[0] for s in d_segs] == [0.0, 4.0], d_segs
assert [s[0] for s in r_segs] == [4.0, 0.0], ("export re-sorted segments and broke reorder", r_segs)
# reverse: a reversed part must carry the FFmpeg reverse filter; a normal part must not
_, _, rev_flips, _ = _segments({"segments": [{"a": 0, "b": 2, "speed": 1, "rev": True}, {"a": 2, "b": 4, "speed": 1}]}, 4)
print("reverse flips:", rev_flips)
assert "reverse" in rev_flips[0] and "reverse" not in rev_flips[1], ("reverse not applied correctly", rev_flips)
# end to end: a real export with parts out of source order and one reversed must complete with the right duration
ror_proj = {"clip_id": clip["id"], "segments": [{"a": 3.0, "b": 5.0, "speed": 1, "rev": True, "tr": {"id": "whip", "dur": 0.4}}, {"a": 0.0, "b": 2.0, "speed": 1}],
            "tracks": [{"index": 0, "volume": 1}], "track_names": [t["name"] for t in assets["tracks"]],
            "export": {"format": "mp4", "resolution": "720", "quality": "medium", "audio": "mix", "title": "Reorder reverse"}}
ror = run_job(api("export", project=ror_proj))
print("reorder+reverse export:", ror, "expected dur 4.0")
assert ror[0] == "done", ("reordered+reversed export failed", ror)
assert abs(ror[4] - 4.0) < 0.3, ("reordered+reversed export wrong duration", ror)

# --- text placed after the end of the video: like CapCut, the export carries on in black until it ends ---
import subprocess as _sp
D_src = float(clip["duration"])
tail_proj = {"clip_id": clip["id"], "segments": [{"a": 0.0, "b": 2.0, "speed": 1}],
             "texts": [{"id": "tt", "text": "AFTER", "start": D_src + 0.5, "end": D_src + 2.0, "x": 0.5, "y": 0.5, "scale": 1, "size": 14,
                        "font": "impact", "color": "#ffffff", "track": 0}],
             "tracks": [{"index": 0, "volume": 1}], "track_names": [t["name"] for t in assets["tracks"]],
             "export": {"format": "mp4", "resolution": "720", "quality": "medium", "audio": "mix", "title": "After the end"}}
tj = api("export", project=tail_proj)
tl = run_job(tj)
tpath = app.exporter.jobs[tj["id"]]["path"]
def _gray(t):
    raw = _sp.run([app.ff.path, "-v", "error", "-ss", f"{t:.2f}", "-i", str(tpath), "-frames:v", "1", "-vf", "scale=160:-2", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                  capture_output=True).stdout
    return (sum(raw) / max(1, len(raw)), max(raw) if raw else 0)
before_txt, with_txt = _gray(2.25), _gray(3.2)
adur = _sp.run([app.ff.probe_path, "-v", "error", "-select_streams", "a:0",
                "-show_entries", "stream=duration", "-of", "csv=p=0", str(tpath)], capture_output=True, text=True).stdout.strip()
print("after-the-end export:", tl, "| black before the text (mean,max):", before_txt, "| black with text:", with_txt, "| audio dur:", adur)
assert tl[0] == "done", ("export with text after the end failed", tl)
assert abs(tl[4] - 4.0) < 0.3, ("export should run on in black until the text after the end finishes (4.0s)", tl)
assert before_txt[1] < 40, ("after the video should be black", before_txt)
assert with_txt[0] < 60 and with_txt[1] > 200, ("the text after the end should show on black", with_txt)
assert adur and float(adur) > 3.7, ("the sound should run on (silence) to the end", adur)

# --- regression: a clip must never include footage from an earlier session or an un-pruned old segment ---
# Root cause (fixed): capture used one fixed temp folder (waver_buffer) and the only guard against stale footage
# was an in-place rmtree with ignore_errors=True on each fresh start. If that delete failed (a .ts still held open
# by a just-killed FFmpeg or antivirus on Windows), the leftover run folders - which carry no session identity -
# were treated as the current session's own earlier runs and joined into a clip. Capture now records into a
# per-session folder, so nothing recorded before a fresh start is ever reachable, even when the old folder survives.
import app.recorder as _recmod
print("--- stale-buffer isolation ---")
app.recorder.stop(); wait(lambda: not app.recorder.running, 10)
reg_base = Path(tmp) / "reg_buffer"
app.recorder.buffer_base = reg_base
app.recorder.buffer_dir = reg_base
app.recorder.session_id = None
# A "previous session" left a finished run straight under the base, in the very place/format a new session would use.
stale = reg_base / "screen-0" / "g00001"
stale.mkdir(parents=True)
for n in range(3):
    (stale / f"seg{n:06d}.ts").write_bytes(b"STALE-FOOTAGE-FROM-A-PREVIOUS-SESSION" * 64)
(stale / "segments.csv").write_text("".join(f"seg{n:06d}.ts,{n}.000000,{n+1}.000000\n" for n in range(3)))
(stale / "run.json").write_text(json.dumps({"signature": "x", "t0": time.time() - 999}))
stale_segs = sorted(stale.glob("seg*.ts"))
# Simulate the documented failure: deleting the old buffer doesn't actually remove it (locked file on Windows).
_orig_rmtree = _recmod.shutil.rmtree
_recmod.shutil.rmtree = lambda *a, **k: None
try:
    app.recorder.start()
finally:
    _recmod.shutil.rmtree = _orig_rmtree
assert app.recorder.running and all(p.exists() for p in stale_segs), "setup: stale segments should still be on disk"
screen_runner = next(r for r in app.recorder.runners if r.spec.kind == "screen")
gens = [f for _, f in screen_runner._generations()]
print("stale folder visible to the new session:", stale in gens, "| new session dir:", app.recorder.buffer_dir.name)
assert stale not in gens, "stale run from a previous session is visible to the new capture session"
assert app.recorder.buffer_dir != reg_base and reg_base == app.recorder.buffer_dir.parent, app.recorder.buffer_dir
assert stale not in app.recorder.buffer_dir.parents and app.recorder.buffer_dir not in stale.parents
# capture still works and a clip from the new session pulls only new footage (nothing from before the start)
wait(lambda: screen_runner.state == "recording" and screen_runner.buffered_seconds() >= app.settings["clip_seconds"], 20)
assert screen_runner.prior == 0.0, ("new session must start with no reachable prior footage", screen_runner.prior)
snap = app.recorder.buffer_dir / "regtest.ts"
assert screen_runner.snapshot(app.settings["clip_seconds"] + 5, snap), "snapshot of the new session failed"
assert b"STALE-FOOTAGE" not in snap.read_bytes(), "a clip pulled in bytes from the previous session"
before = len([e for e in api("library")["items"] if e["kind"] == "clip"])
api("clip_now"); wait(lambda: len([e for e in api("library")["items"] if e["kind"] == "clip"]) > before, 30)
print("clip saved from the fresh session:", len([e for e in api("library")["items"] if e["kind"] == "clip"]) - before,
      "| stale bytes in snapshot: no | prior reachable:", screen_runner.prior, "s")

print("events seen:", sorted(set(events)))
# A downloaded update installs by itself only when nothing can be lost: in the tray, not recording/saving, PC idle 10 min
import app.core as _core
_saved = (_core.FROZEN, _core.IS_WIN, _core.win32.idle_seconds, _core.updater.pending, _core.updater.launch_installer, app.request_exit)
launched = []
_core.FROZEN = _core.IS_WIN = True
_core.updater.pending = lambda: {"version": "9.9.9", "attempts": 0}
_core.updater.launch_installer = lambda info, **k: launched.append(k)
app.request_exit = lambda code=0: launched.append("exit")
class _W: resting = True
_win0, app.window = app.window, _W()
idle = [700]; _core.win32.idle_seconds = lambda: idle[0]
app.recorder.last_save_at = 0
cases = {}
idle[0] = 60; cases["in use"] = app._install_while_idle()
idle[0] = 700; app.window.resting = False; cases["window open"] = app._install_while_idle(); app.window.resting = True
app.recorder.last_save_at = time.time(); cases["just clipped"] = app._install_while_idle(); app.recorder.last_save_at = 0
cases["idle in tray"] = app._install_while_idle()
print("idle install:", cases, launched)
assert cases == {"in use": False, "window open": False, "just clipped": False, "idle in tray": True} and launched == [{"to_tray": True}, "exit"]
(_core.FROZEN, _core.IS_WIN, _core.win32.idle_seconds, _core.updater.pending, _core.updater.launch_installer, app.request_exit) = _saved
app.window = _win0; app._updating = False
app.shutdown(); print("TMP", tmp)
