"use strict";
/* Waver editor: preview, multi-track timeline, text, media, looks, export. Edits are non-destructive and autosaved. */

const Ed = { active: false, id: null, a: null, D: 1, pieces: [], inT: 0, outT: 1, tracks: [], texts: [], overlays: [], sfx: [], exp: null, sel: null,
  hist: [], fut: [], gen: 0, zoom: 1, playing: false, loop: false, job: null, ctx: null, gains: [], audios: [], W: 0, saveAs: "", tab: "export",
  assets: [], sfxPlayers: {}, lastT: 0, previewMuted: false, saveTimer: null };
const video = $("#ed-video");
const LANE = { ruler: 26, video: 60, fx: 30, ov: 30, text: 30, img: 30, sfx: 30, audio: 52 };
const SPEEDS = [0.25, 0.5, 0.75, 1, 1.5, 2, 3, 4];
/* Frame shapes. vertical / square / portrait are the keys older projects used. */
const ASPECTS = { original: ["Original", null], custom: ["Custom", null], "16:9": ["16:9", [16, 9]], "4:3": ["4:3", [4, 3]], "2.35:1": ["2.35:1", [2.35, 1]],
  "2:1": ["2:1", [2, 1]], "1.85:1": ["1.85:1", [1.85, 1]], "9:16": ["9:16", [9, 16]], "3:4": ["3:4", [3, 4]], "5.8in": ["5.8-inch", [1125, 2436]], "1:1": ["1:1", [1, 1]], "4:5": ["4:5", [4, 5]],
  "5:4": ["5:4", [5, 4]], "3:2": ["3:2", [3, 2]], "2:3": ["2:3", [2, 3]], "21:9": ["21:9", [21, 9]], "32:9": ["32:9", [32, 9]], "2.39:1": ["2.39:1", [2.39, 1]],
  "2.40:1": ["2.40:1", [2.4, 1]], vertical: ["9:16", [9, 16]], square: ["1:1", [1, 1]], portrait: ["4:5", [4, 5]] };
const LEGACY_ASPECT = { vertical: "9:16", square: "1:1", portrait: "4:5" };
function frameShape() {
  const e = Ed.exp || {};
  if (e.aspect === "custom") return e.custom_w >= 16 && e.custom_h >= 16 ? [+e.custom_w, +e.custom_h] : null;
  return ASPECTS[e.aspect]?.[1] || null;
}
const fitMode = () => !!frameShape() && Ed.exp?.fit === "fit";
const FONT_CSS = { bold: "Arial, sans-serif", impact: "Impact, 'Arial Black', sans-serif", clean: "'Segoe UI', sans-serif", serif: "Georgia, serif" };
const defaultExport = () => ({ format: "mp4", codec: "h264", resolution: "source", quality: "high", fps: "source", aspect: "original", crop_x: 0.5, crop_y: 0.5, fit: "fill", bg: "blur", bg_color: "#000000", custom_w: 1080, custom_h: 1920,
  audio: "mix", target_mb: 0, fade_in: 0, fade_out: 0, color: colFromAny({}) });
const uid = () => Math.random().toString(36).slice(2, 8);
/* Fade factor (0..1) for a sound effect at `at` seconds into it. */
function trackVolAt(tr, t) {
  const vk = tr.vk;
  if (!vk || !vk.length) return tr.volume ?? 1;
  const pts = [...vk].sort((a, b) => a.t - b.t);
  if (t <= pts[0].t) return pts[0].v;
  if (t >= pts[pts.length - 1].t) return pts[pts.length - 1].v;
  for (let i = 0; i < pts.length - 1; i++) { const a = pts[i], b = pts[i + 1]; if (t >= a.t && t <= b.t) { const f = b.t > a.t ? (t - a.t) / (b.t - a.t) : 0; return a.v + (b.v - a.v) * f; } }
  return tr.volume ?? 1;
}
function sfxFade(fx, at) {
  const dur = fx.dur || 1, fi = +fx.fade_in || 0, fo = +fx.fade_out || 0;
  let k = 1;
  if (fi > 0) k = Math.min(k, at / fi);
  if (fo > 0) k = Math.min(k, (dur - at) / fo);
  return Math.max(0, Math.min(1, k));
}
const defaultCapStyle = () => ({ size: 6.5, color: "#ffffff", background: true, font: "clean", pos: "bottom" });
/* A caption drawn as a bottom-anchored text item (so the preview and export use the matched text renderer). */
const capText = (c) => ({ id: "cap-" + c.id, text: c.text, start: c.start, end: c.end, pos: Ed.capStyle.pos || "bottom",
  size: Ed.capStyle.size, font: Ed.capStyle.font, color: Ed.capStyle.color, background: Ed.capStyle.background, caption: true });

PAGES.editor = { render() {} };

async function openEditor(id) {
  closeLayer(); closeSoundPop();
  go("editor");
  Ed.close();
  Ed.active = true;
  Ed.id = id;
  Ed.a = null; Ed.pieces = []; Ed.D = 0; Ed.wantPlay = false;
  Ed.pz = 1; Ed.px = 0; Ed.py = 0; applyPreviewZoom();
  TR.reset(); AN.reset(); FX.hide(); TR.load().then(() => Promise.all([AN.load(), TA.load(), COL.load(), FX.load()])).then(() => { if (Ed.active && Ed.tab === "part") renderInspector(); });
  setLoading(true, id);
  put($("#tl-canvas"), h("div", { class: "loading", style: { height: "180px" } }));
  put($("#tl-heads"));
  put($("#insp"));
  // The video starts loading straight away, while Waver prepares the audio tracks and waveforms.
  video.src = `${BASE}media/${id}`;
  const videoReady = new Promise((res) => {
    if (video.readyState >= 2) return res();
    video.addEventListener("loadeddata", res, { once: true });
    video.addEventListener("error", res, { once: true });
    setTimeout(res, 20000);
  });
  let a;
  try { a = await api("editor_load", { id }); } catch (e) { setLoading(false); errorToast(e); go("library"); return; }
  if (Ed.id !== id) return;
  Ed.a = a; Ed.D = a.duration;
  Ed.pieces = [{ a: 0, b: a.duration, off: false, speed: 1 }];
  Ed.inT = 0; Ed.outT = a.duration;
  Ed.tracks = a.tracks.map((t, i) => ({ index: t.index, name: t.name, file: t.file, peaks: t.peaks, color: trackColor(t.name, i), volume: 1, muted: false, mutes: [] }));
  Ed.texts = []; Ed.overlays = []; Ed.sfx = []; Ed.effects = []; Ed.marks = []; Ed.captions = []; Ed.capStyle = defaultCapStyle(); Ed.exp = defaultExport(); Ed.sel = null; Ed.multi = []; Ed.hist = []; Ed.fut = []; Ed.job = null; Ed.zoom = 1;
  Ed.saveAs = `${a.title} edit`;
  if (a.project?.snap) { try { Ed.restore(a.project.snap); } catch { /* fresh edit */ } }
  // an edit carried over from another screen's recording of the same moment may be a hair longer than this one
  Ed.pieces.forEach((p) => { p.b = Math.min(p.b, a.duration); p.a = Math.min(p.a, p.b); });
  Ed.outT = Math.min(Ed.outT, a.duration); Ed.inT = Math.min(Ed.inT, Ed.outT);
  $("#t-zoom").value = 1;
  Ed.snap = S.state?.settings?.ui?.timeline_snap !== false; updateSnapBtn();
  $("#ed-title").value = a.title;
  renderScreens();
  $("#ed-saved").textContent = a.project ? "Edits restored" : "";
  video.playbackRate = 1; $("#tp-rate").value = "1";
  Ed.audios = Ed.tracks.map((t) => { const au = new Audio(`${BASE}cache/${id}/${t.file}`); au.preload = "auto"; return au; });
  video.onloadedmetadata = () => fitVideo();
  api("assets").then((l) => { Ed.assets = l; if (Ed.tab === "media") renderInspector(); }).catch(() => {});
  buildTimeline();
  renderInspector(Ed.tab);
  const gen = ++Ed.gen;
  requestAnimationFrame(() => frame(gen));
  await videoReady;
  if (Ed.id !== id) return;
  fitVideo();
  setLoading(false);
  if (Ed.wantPlay) { Ed.wantPlay = false; play(); }
  if (!a.strip) api("editor_strip", { id }).then((name) => { if (Ed.id === id && Ed.a && name) { Ed.a.strip = name; buildTimeline(); } }).catch(() => {});
}
/* The same save records every screen (and a game window) at once. When this clip has those siblings, the editor shows a
   switcher in its top bar so you can pick which screen's footage the edit uses; it's hidden for a single-screen clip. */
function screenSiblings() {
  const items = S.lib?.items || [], me = items.find((e) => e.id === Ed.id);
  if (!me) return [];
  let sibs = [];
  if (me.group) sibs = items.filter((e) => e.group === me.group && e.kind === me.kind && !e.deleted_at);
  else if (me.kind === "recording" && me.source) {
    // Recordings saved before they were grouped: each screen of one recording shares its title (which carries the start
    // time), game and day, and has its own source, so they can still be matched up.
    const t0 = new Date(me.created).getTime();
    sibs = items.filter((e) => e.kind === "recording" && !e.group && !e.deleted_at && e.title === me.title && e.game === me.game && e.source
      && Math.abs(new Date(e.created).getTime() - t0) < 30 * 60e3);
    if (new Set(sibs.map((e) => e.source)).size !== sibs.length) sibs = [];   // two of the same source: not one recording, don't guess
  }
  return sibs.sort((x, y) => (x.source || "").localeCompare(y.source || "", undefined, { numeric: true }));
}
function renderScreens() {
  const host = $("#ed-screens"), sibs = screenSiblings();
  if (sibs.length < 2) { host.hidden = true; put(host); return; }
  host.hidden = false;
  put(host, h("span", { class: "lbl" }, "Showing"), sibs.map((e) => h("button", {
    class: "ed-scr" + (e.id === Ed.id ? " on" : ""), "aria-pressed": String(e.id === Ed.id), "data-screen": e.id,
    "data-tip": e.id === Ed.id ? `This edit uses ${e.source}` : `Use ${e.source} instead - your edit comes with you`,
    onclick: () => switchScreen(e.id) }, e.source || "Recording")));
}
async function switchScreen(id) {
  if (!Ed.a || id === Ed.id) return;
  const snap = Ed.snapshot(), D = Ed.D, t = nowT();
  Ed.flushSave();
  let carry = true;
  if (await api("project_exists", { id }).catch(() => false)) {
    carry = await new Promise((res) => modal("That screen has its own edit", "Bring this edit over to it (its own edit is replaced), or open it with the edit it already has?", null, [
      h("button", { class: "btn ghost", onclick: () => { closeLayer(); res(false); } }, "Open its own edit"),
      h("button", { class: "btn primary", onclick: () => { closeLayer(); res(true); } }, "Bring this edit")]));
  }
  if (carry) await api("project_save", { id, data: { snap, D } }).catch(() => {});
  await openEditor(id);
  if (Ed.id === id) seek(Math.min(t, Ed.D));
  toast(`Showing ${(S.lib?.items || []).find((e) => e.id === id)?.source || "the other screen"}`, carry ? "Your edit came with you." : null, { kind: "info", ms: 2200 });
}
function setLoading(on, id) {
  Ed.loading = on;
  const el = $("#ed-loading");
  el.hidden = !on;
  document.querySelectorAll(".ed-top button:not(#ed-back), .ed-top input, .tl-tools button").forEach((b) => b.toggleAttribute("data-wait", on));
  if (on) { const img = $("#ed-loading-img"); img.onerror = () => img.removeAttribute("src"); img.src = `${BASE}thumb/${id}.jpg`; }
  $("#tp-play").disabled = false;
}

Ed.close = function () {
  if (!Ed.active) return;
  pause();
  Ed.flushSave();
  Ed.active = false;
  Ed.audios.forEach((au) => { au.pause(); au.removeAttribute("src"); au.load(); });
  Object.values(Ed.sfxPlayers).forEach((au) => au.pause());
  Ed.audios = []; Ed.gains = []; Ed.sfxPlayers = {};
  TR.reset(); AN.reset();
  if (Ed.ctx) { Ed.ctx.close().catch(() => {}); Ed.ctx = null; }
  video.removeAttribute("src"); video.load();
};
Ed.snapshot = () => JSON.stringify({ pieces: Ed.pieces, inT: Ed.inT, outT: Ed.outT, texts: Ed.texts, overlays: Ed.overlays, sfx: Ed.sfx, effects: Ed.effects, captions: Ed.captions, capStyle: Ed.capStyle, exp: Ed.exp, marks: Ed.marks,
  tracks: Ed.tracks.map((t) => ({ index: t.index, volume: t.volume, muted: t.muted, mutes: t.mutes, vk: t.vk })) });
Ed.restore = (snap) => {
  const s = JSON.parse(snap);
  Ed.pieces = s.pieces.map((p) => ({ speed: 1, ...p })); Ed.inT = s.inT; Ed.outT = s.outT; Ed.texts = s.texts || []; Ed.overlays = s.overlays || []; Ed.sfx = s.sfx || []; Ed.effects = s.effects || []; Ed.marks = s.marks || [];
  Ed.captions = s.captions || []; Ed.capStyle = { ...defaultCapStyle(), ...(s.capStyle || {}) };
  Ed.exp = { ...defaultExport(), ...s.exp, color: colFromAny(s.exp?.color) };
  if (LEGACY_ASPECT[Ed.exp.aspect]) Ed.exp.aspect = LEGACY_ASPECT[Ed.exp.aspect];
  (s.tracks || []).forEach((st) => { const t = Ed.tracks.find((x) => x.index === st.index); if (t) Object.assign(t, st); });
};
Ed.flushSave = () => { if (Ed.saveTimer) { clearTimeout(Ed.saveTimer); Ed.saveTimer = null; if (Ed.id) api("project_save", { id: Ed.id, data: { snap: Ed.snapshot(), D: Ed.D } }).catch(() => {}); } };
function scheduleSave() {
  clearTimeout(Ed.saveTimer);
  $("#ed-saved").textContent = "Saving...";
  Ed.saveTimer = setTimeout(() => { Ed.saveTimer = null; api("project_save", { id: Ed.id, data: { snap: Ed.snapshot(), D: Ed.D } }).then(() => { if (Ed.active) $("#ed-saved").textContent = "All changes saved"; }).catch(() => {}); }, 700);
}
function edit(fn, opts = {}) {
  Ed.hist.push(opts.before || Ed.snapshot());
  if (Ed.hist.length > 300) Ed.hist.shift();
  Ed.fut = [];
  if (fn) fn();
  changed();
}
function changed() {
  scheduleSave();
  TR.invalidate();
  renderTL();
  if (!$("#insp").contains(document.activeElement) || document.activeElement.tagName === "BUTTON") renderInspector();
  updateTools();
}
function undo() { if (!Ed.hist.length) return; Ed.fut.push(Ed.snapshot()); Ed.restore(Ed.hist.pop()); Ed.sel = null; Ed.multi = []; changed(); buildHeads(); fitVideo(); toast("Undone", null, { kind: "info", ms: 1200 }); }
function redo() { if (!Ed.fut.length) return; Ed.hist.push(Ed.snapshot()); Ed.restore(Ed.fut.pop()); Ed.sel = null; Ed.multi = []; changed(); buildHeads(); fitVideo(); toast("Redone", null, { kind: "info", ms: 1200 }); }

/* The parts that play, in order. Neighbouring pieces at the same speed join up unless there's a transition between
   them; p is the last piece of each part (where the transition into the next part lives). */
function keptSegs() {
  // Kept parts in OUTPUT order. By default that's array order (p.order unset -> the index), so this is unchanged for
  // every existing project; "Move earlier/later" sets p.order to play parts in a different order (preview and export
  // both follow this list, so they stay in lockstep).
  const kept = Ed.pieces.map((p, i) => ({ p, i })).filter(({ p }) => !p.off)
    .sort((A, B) => (A.p.order ?? A.i) - (B.p.order ?? B.i) || A.i - B.i);
  const out = [];
  kept.forEach(({ p, i }) => {
    const a = Math.max(p.a, Ed.inT), b = Math.min(p.b, Ed.outT);
    if (b - a > 0.04) {
      const last = out[out.length - 1];
      if (last && !last.tr && !last.anim && !p.anim && !last.rev && !p.rev && Math.abs(last.b - a) < 0.001 && last.speed === (p.speed || 1) && last.flip === (p.flip || "")) { last.b = b; last.p = i; last.tr = p.tr || null; }
      else out.push({ a, b, speed: p.speed || 1, p: i, tr: p.tr || null, flip: p.flip || "", anim: p.anim || null, rev: !!p.rev });
    }
  });
  return out;
}
const finalLength = () => keptSegs().reduce((s, x) => s + (x.b - x.a) / x.speed, 0);
/* Where the edit ends: the end of the video, or later when text, images or sounds sit after it - like CapCut, the edit
   carries on in black until the last one ends (effects need a picture, so they don't count). Matches app/editor.py build. */
function projectEnd() {
  const F = finalLength(); let e = F;
  for (const { kind, o } of trackItems()) if (kind !== "fx" && !o.hidden) e = Math.max(e, outTime(trkEnd(o)));
  return e - F > 0.02 ? e : F;
}
/* The playhead as a clip time: the video's own time, or a time past the footage while it's in the black after the video. */
function nowT() { return Ed.tailT ?? video.currentTime; }
const segAt = (t) => keptSegs().find((x) => t >= x.a && t < x.b);
function outTime(t) {
  // Map a source time to its position in the output, summing durations in OUTPUT (keptSegs) order so it stays correct
  // when parts are reordered. For the default order this is identical to the old source-sorted sum.
  if (t > Ed.D + 1e-9) return finalLength() + (t - Ed.D);   // after the video (black): same distance past its end
  const segs = keptSegs(); let o = 0;
  for (const s of segs) { if (t >= s.a && t <= s.b) return o + (t - s.a) / s.speed; o += (s.b - s.a) / s.speed; }
  let before = 0; for (const s of segs) if (s.b <= t) before += (s.b - s.a) / s.speed; return before;  // in a gap/trimmed: best effort
}
const keptParts = () => Ed.pieces.map((p, idx) => ({ p, idx })).filter(({ p }) => !p.off)
  .sort((A, B) => (A.p.order ?? A.idx) - (B.p.order ?? B.idx) || A.idx - B.idx);
function partOutPos(i) { const k = keptParts(); return { pos: k.findIndex((x) => x.idx === i), n: k.length }; }
/* Each kept part's own slot in the OUTPUT (idx -> {o0, o1, a, b}), same order and filtering as keptSegs. Positions come
   from the part itself, not from looking its source time up, so a duplicated part (same footage) gets its own slot.
   Ed._hold freezes the layout from one part onward while its left edge is being dragged (the gap closes on release). */
function pieceSpans() {
  const m = new Map(), hold = Ed._hold; let o = 0, shift = 0;
  for (const { p, idx } of keptParts()) {
    const a = Math.max(p.a, Ed.inT), b = Math.min(p.b, Ed.outT);
    if (b - a <= 0.04) continue;
    if (hold && hold.idx === idx) shift = hold.shift;
    const d = (b - a) / (p.speed || 1);
    m.set(idx, { o0: o + shift, o1: o + shift + d, a, b }); o += d;
  }
  return m;
}
/* Seek to an OUTPUT time (timeline position), choosing the exact part that plays there (duplicates share source time). */
function seekOut(ot) {
  const segs = keptSegs(); if (!segs.length) return seek(0);
  const F = finalLength();
  ot = clamp(ot, 0, projectEnd());
  if (ot > F + 1e-6) return seek(Ed.D + (ot - F));   // in the black after the video
  let acc = 0;
  for (let k = 0; k < segs.length; k++) {
    const s = segs[k], d = (s.b - s.a) / s.speed;
    if (ot < acc + d || k === segs.length - 1) { seek(s.a + clamp(ot - acc, 0, d) * s.speed); Ed.playIdx = k; drawPlayhead(nowT()); return; }
    acc += d;
  }
}
/* Output position of source time t, preferring the part that's playing right now (duplicates share source time). */
function playOut(t) {
  const segs = keptSegs(), k = Ed.playIdx;
  if (segs[k] && t >= segs[k].a - 0.03 && t <= segs[k].b + 0.03) {
    let o = 0; for (let j = 0; j < k; j++) o += (segs[j].b - segs[j].a) / segs[j].speed;
    return o + clamp(t - segs[k].a, 0, segs[k].b - segs[k].a) / segs[k].speed;
  }
  return outTime(t);
}
/* Fold the clip-wide in/out points into the parts themselves (CapCut has no global in/out: each clip has its own edges). */
function bakeTrims() {
  if (Ed.inT <= 0.0005 && Ed.outT >= Ed.D - 0.0005) return;
  Ed.pieces = Ed.pieces.filter((p) => {
    const a = Math.max(p.a, Ed.inT), b = Math.min(p.b, Ed.outT);
    if (b - a <= 0.04) return false;              // entirely trimmed away: it never played, drop it
    p.a = a; p.b = b; return true;
  });
  Ed.inT = 0; Ed.outT = Ed.D;
}
/* Drag a selected part's edge to trim it, or drag back out to get the footage back (CapCut clip handles). The right edge
   follows the cursor and snaps to the playhead; the left edge follows the cursor too and the gap closes on release. */
function partTrim(e, i, which) {
  const p = Ed.pieces[i]; if (!p || p.off) return;
  const before = Ed.snapshot();
  bakeTrims();
  const idx = Ed.pieces.indexOf(p); Ed.sel = { type: "piece", i: idx };
  const sp = p.speed || 1, a0 = p.a, b0 = p.b, o0 = pieceSpans().get(idx)?.o0 ?? 0, phO = playOut(nowT());
  let moved = false;
  drag(e, (ev, dx) => {
    moved = true;
    const ds = dx * sp / Ed.pps;                                   // one timeline pixel = sp/pps seconds of this part's footage
    let guideO;
    if (which === "l") {
      p.a = clamp(a0 + ds, 0, b0 - 0.1);
      Ed._hold = { idx, shift: (p.a - a0) / sp };                   // keep the edge under the cursor while dragging
      guideO = o0 + Ed._hold.shift;
    } else {
      let nb = clamp(b0 + ds, a0 + 0.1, Ed.D);
      if (Ed.snap && !ev.altKey && Math.abs(o0 + (nb - a0) / sp - phO) * Ed.pps < TL_SNAP_PX && phO > o0) nb = clamp(a0 + (phO - o0) * sp, a0 + 0.1, Ed.D);
      p.b = nb; guideO = o0 + (nb - a0) / sp;
    }
    renderTL(); showGuide(oxOf(guideO));
  }, () => {
    Ed._hold = null; hideGuide();
    if (moved) { edit(null, { before }); seekOut((pieceSpans().get(idx)?.[which === "l" ? "o0" : "o1"] ?? 0) - (which === "l" ? 0 : 0.04)); }
    else renderTL();
  });
}
function movePart(i, dir) {  // reorder a video part in the OUTPUT sequence (-1 earlier, +1 later); preview and export both follow it
  edit(() => {
    const kept = keptParts();
    kept.forEach((k, seq) => { k.p.order = seq; });   // make every kept part's order explicit, then swap two neighbours
    const pos = kept.findIndex((k) => k.idx === i), swap = pos + dir;
    if (pos < 0 || swap < 0 || swap >= kept.length) return;
    const t = kept[pos].p.order; kept[pos].p.order = kept[swap].p.order; kept[swap].p.order = t;
  });
  TR.invalidate(); redrawAll();
}
function toggleReverse(i) {  // play a part backwards (export reverses it; the preview can't play backwards, so it shows it forward)
  const p = Ed.pieces[i]; if (!p || p.off) return;
  edit(() => { p.rev = !p.rev; });
  TR.invalidate(); redrawAll();
  if (p.rev) toast("Part reversed", "It exports backwards. The preview can't play backwards, so it shows it forwards with a ⟲ badge.");
}
function duplicatePart(i) {  // repeat a part: insert a copy that plays right after it in output order
  edit(() => {
    const src = Ed.pieces[i]; if (!src || src.off) return;
    keptParts().forEach((k, seq) => { k.p.order = seq; });       // explicit orders
    const base = src.order ?? 0;
    Ed.pieces.forEach((p) => { if (!p.off && (p.order ?? 0) > base) p.order += 1; });  // open a slot after it
    Ed.pieces.push({ a: src.a, b: src.b, speed: src.speed || 1, flip: src.flip || "", tr: null, anim: null, order: base + 1 });
  });
  TR.invalidate(); redrawAll();
}

/* ---------------------------------------------------------------- playback */
function ensureAudio() {
  if (Ed.ctx || !window.AudioContext) return;
  try { Ed.ctx = new AudioContext(); Ed.gains = Ed.audios.map((au) => { const g = Ed.ctx.createGain(); Ed.ctx.createMediaElementSource(au).connect(g).connect(Ed.ctx.destination); return g; }); }
  catch { Ed.ctx = null; Ed.gains = []; }
}
function setGain(i, g) { if (Ed.previewMuted) g = 0; if (Ed.gains[i]) Ed.gains[i].gain.value = g; else if (Ed.audios[i]) Ed.audios[i].volume = clamp(g, 0, 1); }
function seek(t) {
  if (!Ed.a) return;
  const F = finalLength(), PE = projectEnd();
  if (t > Ed.D + 1e-6 && PE > F) {   // after the video: black, with whatever sits there, until the last item ends
    Ed.tailT = Math.min(t, Ed.D + (PE - F)); Ed.tailClock = Ed.playing ? performance.now() : null;
    video.pause(); Ed.audios.forEach((au) => au.pause());
    Ed.lastT = Ed.tailT;
    if (!Ed.playing) drawPlayhead(Ed.tailT);
    return;
  }
  Ed.tailT = null;
  t = clamp(t, 0, Ed.D);
  const si = keptSegs().findIndex((s) => t >= s.a - 0.02 && t < s.b);  // keep output playback position in sync with a manual seek
  if (si >= 0) Ed.playIdx = si;
  video.currentTime = t;
  Ed.audios.forEach((au) => { try { au.currentTime = t; } catch { /* loading */ } });
  Ed.lastT = t;
  if (!Ed.playing) drawPlayhead(t);
}
async function play() {
  if (Ed.loading || !Ed.a) { Ed.wantPlay = true; return; }  // still opening: plays as soon as it's ready
  const segs = keptSegs();
  if (!segs.length) return toast("Everything is cut", "Restore a part to play it.", { kind: "error" });
  ensureAudio();
  if (Ed.ctx?.state === "suspended") Ed.ctx.resume();
  if (Ed.tailT != null) {   // in the black after the video: run its clock; at the very end, start again from the top
    if (Ed.tailT < Ed.D + projectEnd() - finalLength() - 0.05) { Ed.playing = true; Ed.tailClock = performance.now(); setPlayIcon(); return; }
    seekOut(0);
  }
  const t = video.currentTime;
  if (!segs.some((s) => t >= s.a && t < s.b - 0.05)) seek((segs.find((s) => s.a > t) || segs[0]).a);
  Ed.playing = true; setPlayIcon();
  try { await video.play(); } catch { /* interrupted */ }
  Ed.audios.forEach((au) => { au.currentTime = video.currentTime; au.play().catch(() => {}); });
}
function pause() {
  const lt = TR.stop();
  Ed.playing = false; video.pause(); Ed.audios.forEach((au) => au.pause()); Object.values(Ed.sfxPlayers).forEach((au) => au.pause()); setPlayIcon();
  if (lt != null) seek(lt);
}
function setPlayIcon() { $("#tp-play-icon").innerHTML = Ed.playing ? '<path d="M7 5h4v14H7zM13 5h4v14h-4z"/>' : '<path d="M8 5v14l11-7z"/>'; }

function frame(gen) {
  if (!Ed.active || gen !== Ed.gen) return;
  try {
  let t = Ed.tailT ?? video.currentTime;
  if (Ed.playing && Ed.tailT != null) {   // the black after the video: a clock of its own (the video has ended)
    const now = performance.now(), prate = +$("#tp-rate").value || 1;
    Ed.tailT += ((now - (Ed.tailClock ?? now)) / 1000) * prate; Ed.tailClock = now;
    const end = Ed.D + projectEnd() - finalLength();
    if (Ed.tailT >= end) { if (Ed.loop) { seekOut(0); play(); } else { Ed.tailT = end; pause(); } }
    t = Ed.tailT ?? video.currentTime;
  } else if (Ed.playing) {
    const prate = +$("#tp-rate").value || 1;
    if (TR.ending) t = TR.endingTick();              // a transition just finished: the main video is catching up
    else if (TR.active) t = TR.tick(t, prate);      // mid-transition: both videos through the shader
    else {
      const segs = keptSegs();
      const idx = segs.findIndex((s) => t >= s.a - 0.02 && t < s.b);
      if (idx >= 0) Ed.playIdx = idx;      // remember which output part we're playing, so the next one follows output order
      let cur = segs[idx];
      if (!cur) {
        const next = segs[(Ed.playIdx ?? -1) + 1];  // the next part in OUTPUT order (not the next by source time)
        if (next) { Ed.playIdx = (Ed.playIdx ?? -1) + 1; seek(next.a); t = next.a; cur = next; }
        else if (projectEnd() > finalLength()) {   // something sits after the video: carry on into the black
          video.pause(); Ed.audios.forEach((au) => au.pause());
          Ed.tailT = Ed.D; Ed.tailClock = performance.now(); t = Ed.D;
        }
        else if (Ed.loop && segs.length) { Ed.playIdx = 0; seek(segs[0].a); t = segs[0].a; cur = segs[0]; }
        else { pause(); t = Math.min(t, Ed.outT); seek(t); }
      }
      const rate = (cur?.speed || 1) * prate;
      if (Math.abs(video.playbackRate - rate) > 0.001) video.playbackRate = rate;
      if (Ed.playing) TR.check(t, prate);
    }
    const arate = (segAt(t)?.speed || 1) * prate;
    Ed.audios.forEach((au) => { if (Math.abs(au.playbackRate - arate) > 0.001) au.playbackRate = arate; });
    if (TR.previewUntil != null && t >= TR.previewUntil) { pause(); t = video.currentTime; }

  }
  if (Ed.playing) {
    for (const fx of Ed.sfx) {  // sound effects fire when the playhead crosses them
      if (!fx.hidden && Ed.lastT < fx.start && t >= fx.start && t - fx.start < 0.25) {
        const au = (Ed.sfxPlayers[fx.id] = Ed.sfxPlayers[fx.id] || new Audio(`${BASE}asset/${fx.asset}`));
        au.volume = Ed.previewMuted ? 0 : clamp((fx.volume ?? 1) * sfxFade(fx, 0), 0, 1); au.currentTime = 0; au.play().catch(() => {});
      }
      const au = Ed.sfxPlayers[fx.id];  // ramp the fade while it plays
      if (au && !au.paused) au.volume = Ed.previewMuted ? 0 : clamp((fx.volume ?? 1) * sfxFade(fx, au.currentTime), 0, 1);
    }
  }
  Ed.lastT = t;
  Ed.tracks.forEach((tr, i) => {
    const anySolo = Ed.tracks.some((x) => x.solo);
    const muted = Ed.tailT != null || tr.muted || tr.mutes.some(([a, b]) => t >= a && t < b) || (anySolo && !tr.solo);
    setGain(i, muted ? 0 : trackVolAt(tr, t));
    const au = Ed.audios[i];
    if (Ed.playing && Ed.tailT == null && au && au.readyState > 1 && Math.abs(au.currentTime - t) > 0.15) au.currentTime = t;
  });
  if (fitMode()) drawBg();
  const o = playOut(t), F = projectEnd();   // the export fades out at the end of the whole edit, black after the video included
  const fi = Ed.exp.fade_in, fo = Ed.exp.fade_out;
  video.style.opacity = fi && o < fi ? Math.max(0.05, o / fi) : fo && o > F - fo ? Math.max(0.05, (F - o) / fo) : 1;
  drawPlayhead(t);
  } catch (e) {
    console.warn("preview frame", e);   // never let one bad frame kill the loop (that froze the preview on resize)
  } finally {
    if (Ed.active && gen === Ed.gen) requestAnimationFrame(() => frame(gen));
  }
}
function drawPlayhead(t) {
  const tail = Ed.tailT != null;   // in the black after the video
  $("#tp-time").textContent = fmt(playOut(t));   // timeline time, like CapCut (not the time inside the recording)
  const ph = $("#tl-playhead");
  if (ph) ph.style.left = playOut(t) * Ed.pps + "px";   // the part that is playing (duplicates share source time)
  $("#ed-veil").hidden = tail || !!segAt(t) || !Ed.a;
  $("#ed-box").classList.toggle("tail", tail);   // black: the picture and its effect/colour layers are hidden
  const fl = segAt(t)?.flip || "", tf = fl ? `scale(${fl.includes("h") ? -1 : 1}, ${fl.includes("v") ? -1 : 1})` : "";
  if (video.style.transform !== tf) { video.style.transform = tf; const bg = $("#ed-bg"); if (bg) bg.style.transform = tf; }
  renderTextLayer(t); renderOverlayLayer(t);
  if (!tail) {   // effects, animations and colour all work on the video's picture, which has ended in the black after it
    if (!Ed.playing) TR.still(t);
    AN.update(t);
    try { FX.update(t); } catch (e) { console.warn("fx draw", e); }   // a GL throw here used to kill the whole loop
    try { COL.draw(); } catch (e) { console.warn("colour draw", e); }
  }
  if (Ed.playing) { const sc = $("#tl-scroll"), x = playOut(t) * Ed.pps; if (x > sc.scrollLeft + sc.clientWidth - 40 || x < sc.scrollLeft) sc.scrollLeft = x - 80; }
}

/* ---------------------------------------------------------------- preview: size, crop, text, overlays, look */
/* Fill: the video fills the box and a frame shows what's kept. Fit: the box is the frame's shape, with the whole
   video centred in it over a background (blurred video or a colour), the same as the export. */
function fitVideo() {
  const wrap = $("#ed-screen"), box = $("#ed-box");
  const vw = video.videoWidth || 16, vh = video.videoHeight || 9;
  const W = wrap.clientWidth - 2, H = wrap.clientHeight - 2;
  if (fitMode()) {
    const [rw, rh] = frameShape(), s = Math.min(W / rw, H / rh);
    const bw = Math.floor(rw * s), bh = Math.floor(rh * s), k = Math.min(bw / vw, bh / vh);
    const dw = Math.floor(vw * k), dh = Math.floor(vh * k);
    Object.assign(box.style, { width: bw + "px", height: bh + "px" });
    Object.assign(video.style, { width: dw + "px", height: dh + "px", position: "absolute", left: Math.round((bw - dw) / 2) + "px", top: Math.round((bh - dh) / 2) + "px" });
  } else {
    const s = Math.min(W / vw, H / vh);
    Object.assign(box.style, { width: "", height: "" });
    Object.assign(video.style, { width: Math.floor(vw * s) + "px", height: Math.floor(vh * s) + "px", position: "", left: "", top: "" });
  }
  drawBg(); applyLook(); renderCrop(); renderTextLayer(nowT()); renderOverlayLayer(nowT());
  updateRatioButton();
}
function drawCover(g, src, W, H, filter) {
  const vw = src.videoWidth || src.width, vh = src.videoHeight || src.height;
  if (!vw || !vh) return;
  const s = Math.max(W / vw, H / vh);
  g.filter = filter || "none";
  g.drawImage(src, (W - vw * s) / 2, (H - vh * s) / 2, vw * s, vh * s);
  g.filter = "none";
}
/* The fit background: a small blurred copy of the frame scaled up (like the export), or a colour. */
function drawBg() {
  let c = $("#ed-bg");
  if (!fitMode()) { if (c) c.hidden = true; return; }
  if (!c) { c = h("canvas", { id: "ed-bg", class: "bg-layer", "aria-hidden": "true" }); $("#ed-box").prepend(c); }
  c.hidden = false;
  const box = $("#ed-box"), W = Math.max(8, Math.round(box.clientWidth / 8)), H = Math.max(8, Math.round(box.clientHeight / 8));
  if (c.width !== W) c.width = W;
  if (c.height !== H) c.height = H;
  const g = c.getContext("2d");
  if (Ed.exp.bg === "color") { g.fillStyle = Ed.exp.bg_color || "#000000"; g.fillRect(0, 0, W, H); }
  else if (video.readyState >= 2) drawCover(g, video, W, H, "blur(2px) brightness(.94) saturate(1.1)");
  c.style.filter = video.style.filter;
}
addEventListener("resize", () => { if (Ed.active && Ed.a) { fitVideo(); clampPan(); applyPreviewZoom(); buildTimeline(); } });

/* Zoom into the preview: Ctrl + scroll zooms around the mouse (up to 800%); scroll, Shift + scroll or dragging
   with the middle button (or the left button on the picture) moves around; Ctrl + 0 or the badge fits it again. */
Ed.pz = 1; Ed.px = 0; Ed.py = 0;
function applyPreviewZoom() {
  const box = $("#ed-box"), badge = $("#ed-pz");
  box.style.transformOrigin = "0 0";
  const off = Math.abs(Ed.pz - 1) > 0.001;
  box.style.transform = off ? `translate(${Ed.px}px, ${Ed.py}px) scale(${Ed.pz})` : "";
  $("#ed-screen").classList.toggle("zoomed", Ed.pz > 1);
  badge.hidden = !off;
  badge.textContent = `${Math.round(Ed.pz * 100)}%`;
  renderGizmo();
}
function clampPan() {
  const box = $("#ed-box"), wrap = $("#ed-screen"), z = Ed.pz;
  if (Math.abs(z - 1) < 0.001) { Ed.px = Ed.py = 0; return; }
  const W = box.offsetWidth * z, H = box.offsetHeight * z, WW = wrap.clientWidth, WH = wrap.clientHeight;
  const L0 = box.offsetLeft, T0 = box.offsetTop;
  const left = W > WW ? clamp(L0 + Ed.px, WW - W, 0) : (WW - W) / 2;
  const top = H > WH ? clamp(T0 + Ed.py, WH - H, 0) : (WH - H) / 2;
  Ed.px = left - L0; Ed.py = top - T0;
}
function zoomPreviewAt(z, cx, cy) {
  const box = $("#ed-box"), r = box.getBoundingClientRect();
  z = clamp(z, 0.25, 8);
  if (Math.abs(z - 1) < 0.04) z = 1;  // snaps to fit on the way through
  const u = (cx - r.left) / Ed.pz, v = (cy - r.top) / Ed.pz;  // the point under the mouse stays put
  const L0 = r.left - Ed.px, T0 = r.top - Ed.py;
  Ed.pz = z;
  Ed.px = cx - u * z - L0; Ed.py = cy - v * z - T0;
  clampPan(); applyPreviewZoom();
}
function fitPreview() { Ed.pz = 1; Ed.px = Ed.py = 0; applyPreviewZoom(); }
$("#ed-pz").onclick = fitPreview;
$("#ed-screen").addEventListener("wheel", (e) => {
  if (!Ed.a) return;
  if (e.ctrlKey || e.metaKey) {
    e.preventDefault();  // also stops the whole window zooming
    zoomPreviewAt(Ed.pz * Math.exp(-clamp(e.deltaY, -120, 120) * 0.0018), e.clientX, e.clientY);
  } else if (Ed.pz > 1) {
    e.preventDefault();
    if (e.shiftKey) Ed.px -= e.deltaY || e.deltaX; else { Ed.px -= e.deltaX; Ed.py -= e.deltaY; }
    clampPan(); applyPreviewZoom();
  }
}, { passive: false });
$("#ed-screen").addEventListener("mousedown", (e) => {
  const onPicture = e.button === 0 && (e.target === video || e.target.id === "ed-screen" || e.target.id === "ed-text-layer" || e.target.closest("#ed-text-layer"));
  if (Ed.pz <= 1 || !(e.button === 1 || onPicture)) return;
  e.preventDefault();
  const sx = e.clientX, sy = e.clientY, px = Ed.px, py = Ed.py;
  $("#ed-screen").classList.add("panning");
  const move = (ev) => { Ed.px = px + ev.clientX - sx; Ed.py = py + ev.clientY - sy; clampPan(); applyPreviewZoom(); };
  const up = () => { removeEventListener("mousemove", move); removeEventListener("mouseup", up); $("#ed-screen").classList.remove("panning"); };
  addEventListener("mousemove", move); addEventListener("mouseup", up);
});
$("#ed-screen").addEventListener("dblclick", (e) => { if (Ed.pz > 1 && (e.target === video || e.target.id === "ed-screen")) fitPreview(); });
/* Ctrl + scroll on the timeline zooms the timeline around the mouse. */
$("#tl-scroll").addEventListener("wheel", (e) => {
  if (!Ed.a || !(e.ctrlKey || e.metaKey)) return;
  e.preventDefault();
  const sc = $("#tl-scroll"), x = e.clientX - sc.getBoundingClientRect().left, t = tRaw(sc.scrollLeft + x);
  Ed.zoom = clamp(Ed.zoom * Math.exp(-clamp(e.deltaY, -120, 120) * 0.003), 0.3, 16);
  $("#t-zoom").value = Ed.zoom;
  buildTimeline();
  sc.scrollLeft = xOf(t) - x;
}, { passive: false });
function frameRect() {
  const w = video.clientWidth, hh = video.clientHeight;
  const ar = frameShape();
  if (!ar) return { x: 0, y: 0, w, h: hh };
  if (fitMode()) { const b = $("#ed-box"); return { x: 0, y: 0, w: b.clientWidth, h: b.clientHeight }; }
  if (w * ar[1] > hh * ar[0]) { const cw = hh * ar[0] / ar[1]; return { x: (w - cw) * Ed.exp.crop_x, y: 0, w: cw, h: hh }; }
  const ch = w * ar[1] / ar[0]; return { x: 0, y: (hh - ch) * Ed.exp.crop_y, w, h: ch };
}
function applyLook() {  // colour is drawn through the export's lookup table (colour.js), not CSS filters
  video.style.filter = "";
  if (Ed.exp) COL.refresh();
}
function renderCrop() {
  const box = $("#ed-crop");
  box.hidden = !frameShape() || fitMode();
  if (box.hidden) return;
  const r = frameRect();
  const vertical = r.w === video.clientWidth;
  box.classList.toggle("v", vertical);
  Object.assign(box.style, { left: r.x + "px", width: r.w + "px", top: r.y + "px", height: r.h + "px" });
}
$("#ed-crop").addEventListener("mousedown", (e) => {
  e.preventDefault();
  const before = Ed.snapshot(), sx = e.clientX, sy = e.clientY, cx = Ed.exp.crop_x, cy = Ed.exp.crop_y;
  const r = frameRect(), roomX = video.clientWidth - r.w, roomY = video.clientHeight - r.h;
  const move = (ev) => { if (roomX > 1) Ed.exp.crop_x = clamp(cx + (ev.clientX - sx) / Ed.pz / roomX, 0, 1); if (roomY > 1) Ed.exp.crop_y = clamp(cy + (ev.clientY - sy) / Ed.pz / roomY, 0, 1); renderCrop(); renderTextLayer(nowT()); renderOverlayLayer(nowT()); };
  const up = () => { removeEventListener("mousemove", move); removeEventListener("mouseup", up); edit(null, { before }); };
  addEventListener("mousemove", move); addEventListener("mouseup", up);
});
/* ---------------------------------------------------------------- timeline */
// The timeline runs in OUTPUT (play) time, measured in pixels-per-second (Ed.pps): parts sit next to each other in the
// order they play (cuts close up, reordered parts move), like CapCut. xOf maps a SOURCE time to its on-screen (output)
// position via outTime; tOf maps a pixel back to source time via sourceAt (the inverse of outTime). oxOf places a raw
// output time (used by the ruler). Content is authored in source time; the mapping keeps the layout in play order.
function sourceAt(ot) {  // inverse of outTime: an output time -> the source time that plays then
  const segs = keptSegs(), F = segs.reduce((m, s) => m + (s.b - s.a) / s.speed, 0);
  if (ot > F + 1e-9) return Ed.D + (ot - F);   // after the video: times past the footage (text, images, sounds can sit there)
  let acc = 0;
  for (const s of segs) { const d = (s.b - s.a) / s.speed; if (ot <= acc + d + 1e-9) return s.a + Math.max(0, ot - acc) * s.speed; acc += d; }
  return segs.length ? segs[segs.length - 1].b : 0;
}
const xOf = (t) => outTime(t) * Ed.pps;                // SOURCE time -> output px
const oxOf = (ot) => ot * Ed.pps;                      // raw OUTPUT time -> px (ruler, output-space math)
const tOf = (x) => clamp(sourceAt(x / Ed.pps), 0, Ed.D);  // output px -> source time (clamped to the clip)
const tRaw = (x) => sourceAt(x / Ed.pps);              // output px -> source time (not clamped)
const dtOf = (dx) => dx / Ed.pps;                      // a pixel delta as an OUTPUT-time delta (callers map to source)
const clipW = () => oxOf(finalLength());               // width of the whole output in px
const canvasX = (e) => e.clientX - $("#tl-canvas").getBoundingClientRect().left;

/* ---- snapping (CapCut-style): while dragging, pull an edge to nearby timeline landmarks and show a guide line. */
const TL_SNAP_PX = 7;
function snapCandidates(exclude, withPlayhead) {
  const ex = new Set(exclude), out = [0, Ed.D];
  if (withPlayhead) out.push(nowT());               // the playhead
  (Ed.marks || []).forEach((m) => out.push(m.t));              // markers
  keptSegs().forEach((sg) => { out.push(sg.a); out.push(sg.b); }); // cuts between parts
  const push = (o) => { if (ex.has(o)) return; if (o.start != null) out.push(o.start); if (o.end != null) out.push(o.end); };
  Ed.texts.forEach(push); Ed.overlays.forEach(push); Ed.effects.forEach(push); Ed.sfx.forEach(push); // other items' edges
  (Ed.tracks || []).forEach((tr) => (tr.mutes || []).forEach((m) => { if (!ex.has(m)) { out.push(m[0]); out.push(m[1]); } }));
  return out;
}
function snapTime(t, exclude = [], withPlayhead = true) {
  if (!Ed.snap) return { t, x: null };
  const tx = xOf(t);
  let best = null, bestD = TL_SNAP_PX;
  for (const c of snapCandidates(exclude, withPlayhead)) { if (c < -0.001 || c > Ed.D + 0.001) continue; const d = Math.abs(xOf(c) - tx); if (d < bestD) { bestD = d; best = c; } }
  return best == null ? { t, x: null } : { t: best, x: xOf(best) };
}
const showGuide = (x) => { const g = $("#tl-guide"); if (g) { g.style.left = x + "px"; g.hidden = false; } };
const hideGuide = () => { const g = $("#tl-guide"); if (g) g.hidden = true; };
function updateSnapBtn() { $("#t-snap")?.classList.toggle("on", !!Ed.snap); }

/* ---- overlay tracks (CapCut-style UNIFIED stack): text, images, GIFs and stickers all share ONE stack of overlay
   tracks. Any item can be dragged vertically into any track, and different types can live on the same track. A higher
   track is drawn on top; within a single track images sit under text. This exact z-order is honoured identically in the
   preview (per-item z-index) and the FFmpeg export (app/editor.py composites in the same order). An empty "new track"
   lane always sits on top to drop onto. */
function ovAll() { return [...Ed.overlays.map((o, i) => ({ kind: "img", o, r: 0, i })), ...Ed.texts.map((o, i) => ({ kind: "text", o, r: 1, i }))]; }
/* The unified paint order: track ascending, then images before text, then array order. Later = on top. */
function ovSorted() { return ovAll().sort((a, b) => ((a.o.track | 0) - (b.o.track | 0)) || (a.r - b.r) || (a.i - b.i)); }
/* item object -> 1-based z (later in ovSorted = larger = nearer the viewer), the same order the export composites in. */
function ovZMap() { const m = new Map(); ovSorted().forEach((x, idx) => m.set(x.o, idx + 1)); return m; }
/* The preview's paint order, keyed so BOTH the image layer and the text layer share one integer scale. Captions are
   track-0 text appended after the real texts — exactly how app/editor.py and startExport() order them for the export,
   so the preview stacking matches the rendered file. Key: an overlay/text object, or "cap:<id>" for a caption. */
function computeOvZ() {
  const caps = Ed.captions || [];
  const list = [...Ed.overlays.map((o, i) => ({ key: o, r: 0, tr: o.track | 0, i })),
    ...Ed.texts.map((o, i) => ({ key: o, r: 1, tr: o.track | 0, i })),
    ...caps.map((c, i) => ({ key: "cap-" + c.id, r: 1, tr: 0, i: Ed.texts.length + i }))];
  list.sort((a, b) => (a.tr - b.tr) || (a.r - b.r) || (a.i - b.i));
  const m = new Map(); list.forEach((x, idx) => m.set(x.key, idx + 1)); return m;
}
/* ---- the track stack (CapCut): ONE stack of tracks above the main video. Text, images/GIFs/stickers, effects and
   sounds can sit on any track and be dragged between them. There are always at least three, plus an empty one above
   the highest track in use - drop something on it and another appears. A higher track draws on top (for text and
   images; see ovSorted). Effects affect the picture and sounds play wherever they sit. */
const TRACK_KINDS = [["img", "overlays"], ["text", "texts"], ["fx", "effects"], ["sfx", "sfx"]];
function trackItems() { return TRACK_KINDS.flatMap(([kind, key]) => (Ed[key] || []).map((o, i) => ({ kind, o, i }))); }
const trkEnd = (o) => o.end ?? o.start + (o.dur || 1);
/* The track a NEW item goes on: just above anything it overlaps in time, like CapCut (nothing there: track 1). */
function trackAbove(start, end, except) {
  let tr = 0;
  for (const { o } of trackItems()) if (o !== except && o.track != null && o.start < end - 1e-6 && start < trkEnd(o) - 1e-6) tr = Math.max(tr, (o.track | 0) + 1);
  return tr;
}
/* Give every item a track. Text and images from before tracks existed were drawn as track 1, so they stay there (the
   picture doesn't change); effects and sounds never had one, so they go above whatever they overlap. */
function normalizeTracks() {
  for (const o of [...Ed.overlays, ...Ed.texts]) if (o.track == null) o.track = 0;
  for (const o of [...(Ed.effects || []), ...Ed.sfx]) if (o.track == null) o.track = trackAbove(o.start, trkEnd(o), o);
}
function trackCount() { return trackItems().reduce((m, x) => Math.max(m, (x.o.track | 0) + 1), 0); }
function laneRows() {  // top to bottom: an empty track above the highest in use, never fewer than three
  const n = Math.max(3, trackCount() + 1), rows = [];
  for (let k = n - 1; k >= 0; k--) rows.push({ track: k, top: k === n - 1 });
  return rows;
}
function ovLaneEls(rows) {
  return rows.map((r) => h("div", { class: "lane overlay" + (r.top ? " top" : ""), "data-lane": "ov", "data-track": r.track, style: { height: LANE.ov + "px" } }));
}

function buildHeads() {
  const head = (h_, c, name, sub, extra) => h("div", { class: "lane-head", style: { height: h_ + "px", "--c": c } }, h("span", { class: "sw" }), h("div", { class: "info" }, h("span", { class: "nm" }, name), sub ? h("span", { class: "sub" }, sub) : null), extra || null);
  const rows = laneRows();
  const heads = [h("div", { class: "ruler-head" }),
    ...rows.map((r) => head(LANE.ov, "var(--t-ov, #c4a5fc)", `Track ${r.track + 1}`, r.top ? "Drag up here for more" : r.track === 0 ? "Just above the video" : "")),
    head(LANE.video, "var(--text)", "Video", "Click a part to select it")];
  Ed.tracks.forEach((t) => {   // recorded audio: name and mute here; volume and solo live in Sound (the speaker in the player)
    heads.push(h("div", { class: "lane-head", style: { height: LANE.audio + "px", "--c": t.color } }, h("span", { class: "sw" }),
      h("div", { class: "info" }, h("span", { class: "nm", title: t.name }, t.name, t.mutes.length ? h("small", {}, `${t.mutes.length} muted`) : null),
        h("span", { class: "sub" }, t.muted ? "Muted" : `${Math.round(t.volume * 100)}%${t.solo ? ", solo" : ""}`)),
      h("button", { class: "mute" + (t.muted ? " on" : ""), "data-tip": t.muted ? `Unmute ${t.name}` : `Mute all of ${t.name}`, html: icon(t.muted ? "muted" : "volume"),
        onclick: () => edit(() => { t.muted = !t.muted; buildHeads(); renderSoundPop(); }) })));
  });
  put($("#tl-heads"), heads);
}
function buildTimeline() {
  if (!Ed.a) return;
  normalizeTracks();
  const ovRows = laneRows();
  const need = 44 + LANE.ruler + LANE.ov * ovRows.length + LANE.video + LANE.audio * Ed.tracks.length + 16;
  $("#timeline").style.height = Math.min(Math.round(innerHeight * 0.5), need) + "px";
  const cw = $("#tl-scroll").clientWidth || 800;
  const flen = finalLength();                                  // the output (play) length; the timeline is in output time
  Ed.pps = Math.max(1, (cw / Math.max(flen, 0.5)) * Ed.zoom);  // zoom 1 fits the whole output to the viewport width
  Ed.trail = Math.max(10, flen * 0.5);                         // empty room after the end, to scroll and place things near it
  Ed.span = Math.max(flen, projectEnd()) + Ed.trail;            // output seconds across the whole canvas (after the video too)
  Ed.W = Math.max(200, Ed.span * Ed.pps);
  const canvas = $("#tl-canvas");
  canvas.style.width = Ed.W + "px";
  buildHeads();
  const alanes = Ed.tracks.map((t, i) => h("div", { class: "lane audio" + (t.muted ? " muted" : ""), "data-track": i, style: { "--c": t.color } }, h("canvas", { class: "wave" }), h("div", { class: "regions" })));
  const clipx = clipW();
  put(canvas, h("div", { class: "ruler", id: "tl-ruler" }),
    ...ovLaneEls(ovRows),                                                        // the track stack sits ABOVE the video, like CapCut
    h("div", { class: "lane video", id: "tl-video" }, h("div", { id: "tl-pieces" })),
    alanes, h("div", { id: "tl-overlay" }),
    h("div", { class: "tl-trail", style: { left: clipx + "px" } }),             // dimmed empty room past the end of the clip
    h("div", { class: "tl-end", style: { left: clipx + "px" }, "data-tip": "End of the clip" }),
    h("div", { class: "snap-guide", id: "tl-guide", hidden: true }), h("div", { class: "playhead", id: "tl-playhead" }));
  drawRuler();
  alanes.forEach((lane, i) => drawWave($("canvas", lane), Ed.tracks[i]));
  wireTimeline(); Ed._building = true; renderTL(); Ed._building = false; updateTools(); drawPlayhead(nowT() || 0);
}
function drawRuler() {
  const pps = Ed.pps, steps = [0.1, 0.25, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300];
  const step = steps.find((s) => s * pps >= 80) || 600, minor = step / 5;
  const ticks = [];
  for (let ot = 0; ot <= Ed.span + 1e-6; ot += minor) {   // the ruler runs across the whole output span, in play time
    const major = Math.abs(ot / step - Math.round(ot / step)) < 1e-6;
    if (!major && minor * pps < 9) continue;
    ticks.push(h("div", { class: "tick" + (major ? " major" : ""), style: { left: oxOf(ot) + "px" } }, major ? h("span", {}, step < 1 ? fmt(ot) : fmtDur(ot)) : null));
  }
  const markers = (Ed.a.markers || []).map((m) => h("div", { class: "marker", style: { left: xOf(m.t) + "px" }, "data-tip": `${m.label} at ${fmt(m.t, 0)}`, "data-marker": m.t }));
  const mine = (Ed.marks || []).map((m) => h("div", { class: "marker mine", style: { left: xOf(m.t) + "px", "--mk": m.color || "#38bdf8" }, "data-tip": `${m.label || "Marker"} at ${fmt(m.t)}`, "data-marker": m.t }));
  put($("#tl-ruler"), ticks, markers, mine);
}
function drawWave(canvas, t) {
  const dpr = devicePixelRatio || 1;
  const w = Math.min(16000, Math.round(clipW() * dpr)), hh = Math.round(LANE.audio * dpr);  // the waveform covers the clip, not the empty trail
  canvas.width = w; canvas.height = hh;
  canvas.style.width = clipW() + "px"; canvas.style.right = "auto";
  const g = canvas.getContext("2d");
  g.fillStyle = getComputedStyle(canvas.parentElement).getPropertyValue("--c").trim() || "#67e8f9";
  const peaks = t.peaks || [];
  if (!peaks.length) return;
  const mid = hh / 2;
  for (let x = 0; x < w; x++) {
    const i0 = Math.floor((x / w) * peaks.length), i1 = Math.max(i0 + 1, Math.floor(((x + 1) / w) * peaks.length));
    let p = 0;
    for (let i = i0; i < i1 && i < peaks.length; i++) p = Math.max(p, peaks[i]);
    const amp = Math.max(dpr, p * hh * 0.42);
    g.fillRect(x, mid - amp, 1, amp * 2);
  }
}
const assetName = (id) => (id || "").split("/").pop().replace(/\.[^.]+$/, "");
function renderTL() {
  if (!Ed.a || !$("#tl-pieces")) return;
  if (!Ed._building && $$(".lane.overlay").length !== laneRows().length) {
    return buildTimeline();   // a track was added or removed: rebuild the lane stack (which calls renderTL again)
  }
  const sel = Ed.sel;
  {  // the output got longer (duplicate, a clip pulled back out): keep the zoom, like CapCut, and extend the canvas instead
    const fl = projectEnd(), trail = $("#tl-canvas .tl-trail"), endm = $("#tl-canvas .tl-end");
    if (!Ed._building && fl + 8 > Ed.span) { Ed.span = fl + Math.max(10, fl * 0.5); Ed.W = Math.max(200, Ed.span * Ed.pps); $("#tl-canvas").style.width = Ed.W + "px"; drawRuler(); }
    if (trail) trail.style.left = fl * Ed.pps + "px";   // the dimmed room past the end starts where the edit really ends
    if (endm) endm.style.left = fl * Ed.pps + "px";
  }
  const _kept = keptParts(), _src = [..._kept].sort((A, B) => A.idx - B.idx);
  const _reordered = _kept.some((k, s) => k.idx !== _src[s].idx);          // parts play in a different order than the source
  const _outPos = new Map(_kept.map((k, s) => [k.idx, s + 1]));
  const _strip = Ed.a.strip ? `${BASE}cache/${Ed.id}/${Ed.a.strip}` : null;
  const spans = pieceSpans(), pps = Ed.pps;
  const shown = [...spans.keys()];                     // only parts that play: a deleted part is gone from the timeline (undo brings it back)
  const sp0 = Ed.sel?.type === "piece" ? spans.get(Ed.sel.i) : null;
  put($("#tl-pieces"), shown.map((i) => { const p = Ed.pieces[i], s = spans.get(i), sp = p.speed || 1; return h("div", { class: "piece" + (isSelected({ type: "piece", i }) ? " sel" : ""), "data-piece": i,
    style: { left: s.o0 * pps + "px", width: Math.max(2, (s.o1 - s.o0) * pps) + "px",
      ...(_strip ? { backgroundImage: `url("${_strip}")`, backgroundSize: `${Math.max(1, Ed.D * pps / sp)}px 100%`, backgroundPosition: `${-(s.a * pps / sp)}px 0`, backgroundRepeat: "no-repeat" } : {}) } },
    _reordered ? h("span", { class: "ord", "data-tip": `Plays ${_outPos.get(i)}${_outPos.get(i) === 1 ? "st" : _outPos.get(i) === 2 ? "nd" : _outPos.get(i) === 3 ? "rd" : "th"} - drag it to move` }, _outPos.get(i)) : null,
    p.rev ? h("span", { class: "rev", "data-tip": "Reversed - exports backwards (preview shows it forwards)" }, "⟲") : null,
    sp !== 1 ? h("span", { class: "spd" }, `${p.speed}×`) : null); }),
    shown.slice(1).map((i) => h("div", { class: "split-line", style: { left: spans.get(i).o0 * pps + "px" } })), trTimeline(), animTimeline(),
    sp0 ? [h("div", { class: "pgrip l", "data-ptrim": "l", style: { left: sp0.o0 * pps + "px" }, "data-tip": "Drag to trim the start of this clip" }),
           h("div", { class: "pgrip r", "data-ptrim": "r", style: { left: sp0.o1 * pps + "px" }, "data-tip": "Drag to trim the end, or out to bring footage back" })] : null);
  const block = (cls, item, label, type) => h("div", { class: `blk ${cls}` + (isSelected({ type, id: item.id }) ? " sel" : "") + (item.hidden ? " off" : ""), "data-blk": type, "data-id": item.id, "data-tip": item.hidden ? "Turned off: not in the preview or the export (V turns it back on)" : null,
    style: { left: xOf(item.start) + "px", width: Math.max(10, xOf(item.end ?? item.start + (item.dur || 1)) - xOf(item.start)) + "px",
             ...(type === "img" && item.asset ? { backgroundImage: `url("${BASE}asset/${item.asset}")` } : {}) } },
    h("span", { class: "grip l" }), label, type !== "sfx" ? h("span", { class: "grip r" }) : null,
    [...(item.keys || []), ...(type === "fx" ? (item.pk || []) : [])].map((k) => h("i", { class: "kf", style: { left: xOf(k.t) - xOf(item.start) + "px" } })));
  $$(".lane.overlay .blk").forEach((b) => b.remove());
  normalizeTracks();
  // every item goes into the one track stack: text, images, effects and sounds share it, on whichever track they're on
  const label = (kind, o) => kind === "text" ? (o.text || "Text") : kind === "fx" ? (FX.byId[o.effect]?.name || "Effect") : kind === "sfx" ? "♪ " + assetName(o.asset) : assetName(o.asset);
  for (const { kind, o } of [...ovSorted(), ...trackItems().filter((x) => x.kind === "fx" || x.kind === "sfx")]) {
    const l = $(`.lane[data-lane="ov"][data-track="${o.track | 0}"]`);
    if (l) l.appendChild(block(kind, kind === "sfx" ? { ...o, end: trkEnd(o) } : o, label(kind, o), kind));
  }
  $$(".lane.audio").forEach((lane) => {
    const ti = +lane.dataset.track, t = Ed.tracks[ti];
    lane.classList.toggle("muted", t.muted);
    put($(".regions", lane), t.mutes.map(([a, b], mi) => h("div", { class: "mute-region" + (sel?.type === "mute" && sel.t === ti && sel.i === mi ? " sel" : ""), "data-mute": mi,
      style: { left: xOf(a) + "px", width: Math.max(6, xOf(b) - xOf(a)) + "px" }, "data-tip": `Muted ${fmt(a)} to ${fmt(b)}` }, h("span", { class: "grip l" }), xOf(b) - xOf(a) > 46 ? h("span", {}, "Muted") : null, h("span", { class: "grip r" }))),
      (t.vk || []).map((k) => h("i", { class: "vk-dot", style: { left: xOf(k.t) + "px", bottom: (k.v / 2 * (LANE.audio - 14)) + "px" }, "data-tip": `${Math.round(k.v * 100)}% at ${fmt(k.t)}` })));
  });
  // No clip-wide in/out handles any more: like CapCut, each clip is trimmed by its own edge handles (select it, drag an
  // edge). The timeline runs in play order, so trimmed-away footage simply isn't on it.
  put($("#tl-overlay"));
  $("#ed-final").textContent = fmt(projectEnd());   // includes the black after the video when something sits there
  $("#tp-dur").textContent = fmt(projectEnd());   // the whole edit's length
  applyLook(); renderCrop(); renderTextLayer(nowT()); renderOverlayLayer(nowT());
}
function updateTools() {
  const s = Ed.sel, p = s?.type === "piece" ? Ed.pieces[s.i] : null;
  const n = selection().length;
  $("#t-delete-label").textContent = n > 1 ? `Delete ${n}` : p?.off ? "Restore part" : s?.type === "piece" ? "Cut part" : s?.type === "mute" ? "Unmute part" : s?.type === "cut" ? "Remove transition" : s ? "Delete" : "Cut part";
  $("#t-delete").disabled = !s || s.type === "track";
  $("#t-dup").disabled = !s || !["text", "img", "sfx", "fx"].includes(s.type);
  $("#t-undo").disabled = !Ed.hist.length; $("#t-redo").disabled = !Ed.fut.length;
}
function drag(e, onMove, onUp) {
  e.preventDefault();
  const sx = e.clientX, sy = e.clientY, sc = $("#tl-scroll"), s0 = sc ? sc.scrollLeft : 0;
  let moved = false, last = null;
  const dxOf = (ev) => ev.clientX - sx + ((sc ? sc.scrollLeft : 0) - s0);   // in timeline pixels, so scrolling doesn't leave the item behind
  const move = (ev) => { last = ev; if (Math.abs(ev.clientX - sx) > 3 || Math.abs(ev.clientY - sy) > 3) moved = true; if (moved) onMove(ev, dxOf(ev)); };
  const edge = setInterval(() => {   // hold near either edge of the timeline and it keeps scrolling, so there's no end to drag to
    if (!moved || !last || !sc) return;
    const r = sc.getBoundingClientRect(), v = last.clientX > r.right - 40 ? 1 : last.clientX < r.left + 30 ? -1 : 0;
    if (!v) return;
    const before = sc.scrollLeft; sc.scrollLeft += v * 22;
    if (sc.scrollLeft !== before) onMove(last, dxOf(last));
  }, 30);
  const up = (ev) => { clearInterval(edge); removeEventListener("mousemove", move); removeEventListener("mouseup", up); onUp(ev, moved); };
  addEventListener("mousemove", move); addEventListener("mouseup", up);
}
function findItem(type, id) { return ({ text: Ed.texts, img: Ed.overlays, sfx: Ed.sfx, fx: Ed.effects }[type] || []).find((x) => x.id === id); }
function wireTimeline() {
  $("#tl-canvas").onmousedown = (e) => {
    if (e.button !== 0) return;
    const x = canvasX(e), t = tOf(x);
    const pg = e.target.closest("[data-ptrim]");
    if (pg && Ed.sel?.type === "piece") { e.preventDefault(); return partTrim(e, Ed.sel.i, pg.dataset.ptrim); }   // a selected clip's edge handle
    const trH = e.target.closest("[data-tr-handle]");
    if (trH) { e.preventDefault(); return dragTransition(e, +trH.dataset.trHandle); }
    const anH = e.target.closest("[data-anim-handle]");
    if (anH) { e.preventDefault(); const [pi, kind] = anH.dataset.animHandle.split(":"); return dragAnim(e, +pi, kind); }
    const trInd = e.target.closest("[data-tr]");
    if (trInd) { e.preventDefault(); Ed.sel = { type: "cut", id: +trInd.dataset.tr }; Ed.multi = []; renderTL(); updateTools(); renderInspector("trans"); return; }
    const chip = e.target.closest("[data-cut]");
    if (chip) {
      e.preventDefault();
      Ed.sel = { type: "cut", id: +chip.dataset.cut }; Ed.multi = [];
      renderTL(); updateTools(); renderInspector("trans");
      return;
    }
    const trim = e.target.closest("[data-trim]"), blk = e.target.closest("[data-blk]"), muteEl = e.target.closest("[data-mute]"), lane = e.target.closest(".lane"), mk = e.target.closest("[data-marker]");
    if (mk) { seek(+mk.dataset.marker); return; }
    if (trim) {
      const before = Ed.snapshot(), which = trim.dataset.trim;
      return drag(e, (ev) => {
        let tt = tOf(canvasX(ev)), guideX = null;
        if (!ev.altKey) { const sn = snapTime(tt, [], false); if (sn.x != null) { tt = sn.t; guideX = sn.x; } }
        if (which === "in") Ed.inT = clamp(tt, 0, Ed.outT - 0.2); else Ed.outT = clamp(tt, Ed.inT + 0.2, Ed.D);
        renderTL(); guideX == null ? hideGuide() : showGuide(guideX); seek(which === "in" ? Ed.inT : Ed.outT);
      }, (_, moved) => { hideGuide(); if (moved) edit(null, { before }); });
    }
    const pieceHit = e.target.closest("[data-piece]");
    if ((e.shiftKey || e.ctrlKey || e.metaKey) && (blk || pieceHit)) {
      toggleSelected(blk ? { type: blk.dataset.blk, id: blk.dataset.id } : { type: "piece", i: +pieceHit.dataset.piece });
      renderTL(); updateTools();
      return;
    }
    if (blk && Ed.multi.length && isSelected({ type: blk.dataset.blk, id: blk.dataset.id })) {
      const items = selection().filter((x) => x.type !== "piece").map((x) => findItem(x.type, x.id)).filter(Boolean);
      const starts = items.map((o) => o.start), before = Ed.snapshot();
      const outStarts = items.map((o) => outTime(o.start));   // each item's OUTPUT start, captured once
      const keys0 = items.map((o) => (o.keys ? o.keys.map((k) => ({ ...k })) : null));  // shift keyframes with the block
      const lo = Math.min(...starts), hi = Math.max(...items.map((o) => o.end ?? o.start + (o.dur || 1)));
      const outLo = Math.min(...outStarts), outHi = Math.max(...items.map((o) => outTime(o.end ?? o.start + (o.dur || 1))));
      return drag(e, (ev, dx) => {
        const flen = finalLength();
        let dt = Math.max(dtOf(dx), -outLo), guideX = null;   // OUTPUT-time delta for the whole group; no limit on the right
        if (!ev.altKey) {  // snap the group's leading source edge to the nearest landmark
          const sn = snapTime(sourceAt(outLo + dt), items);
          if (sn.x != null) { dt = Math.max(outTime(sn.t) - outLo, -outLo); guideX = oxOf(outLo + dt); }
        }
        items.forEach((o, k) => { const len = (o.end ?? o.start) - o.start; const ns = sourceAt(outStarts[k] + dt), sd = ns - starts[k]; o.start = ns; if (o.end != null) o.end = o.start + len; if (keys0[k]) o.keys = keys0[k].map((kf) => ({ ...kf, t: +(kf.t + sd).toFixed(3) })); });
        renderTL();
        guideX == null ? hideGuide() : showGuide(guideX);
      }, (_, moved) => { hideGuide(); if (moved) edit(null, { before }); else seekOut(x / Ed.pps); });
    }
    if (blk || muteEl) Ed.multi = [];
    if (blk || muteEl) {
      const type = blk ? blk.dataset.blk : "mute";
      const ti = muteEl ? +muteEl.closest(".lane").dataset.track : null, mi = muteEl ? +muteEl.dataset.mute : null;
      const obj = blk ? findItem(type, blk.dataset.id) : null;
      const range = blk ? [obj.start, obj.end ?? obj.start + (obj.dur || 1)] : [...Ed.tracks[ti].mutes[mi]];
      const keys0 = blk && obj.keys ? obj.keys.map((k) => ({ ...k })) : null;  // keyframes move with their block
      const grip = e.target.classList.contains("l") ? "l" : e.target.classList.contains("r") ? "r" : "move";
      const before = Ed.snapshot();
      Ed.sel = blk ? { type, id: obj.id } : { type: "mute", t: ti, i: mi };
      renderTL(); updateTools(); renderInspector(type === "text" ? "text" : type === "fx" ? "fx" : type === "mute" ? Ed.tab : "part");
      const dragItem = blk ? obj : Ed.tracks[ti].mutes[mi];
      const canTrack = blk && grip === "move";  // anything on the track stack can be dragged to another track
      let dropTrack = canTrack ? (obj.track | 0) : 0;
      return drag(e, (ev, dx) => {
        const dt = dtOf(dx), len = range[1] - range[0];   // dt is an OUTPUT-time delta; map each edge back to source time
        let [a, b] = range, guideX = null;
        if (grip === "l" && type !== "sfx") a = clamp(sourceAt(outTime(range[0]) + dt), 0, range[1] - 0.2);
        else if (grip === "r") b = Math.max(sourceAt(outTime(range[1]) + dt), range[0] + 0.2);   // no limit on the right: past the video is black
        else { a = Math.max(0, sourceAt(outTime(range[0]) + dt)); b = a + len; }
        if (!ev.altKey) {
          if (grip === "l") { const sn = snapTime(a, [dragItem]); if (sn.x != null) { a = clamp(sn.t, 0, b - 0.2); guideX = xOf(a); } }
          else if (grip === "r") { const sn = snapTime(b, [dragItem]); if (sn.x != null) { b = Math.max(sn.t, a + 0.2); guideX = xOf(b); } }
          else {  // move the whole block: snap whichever edge lands closest, keep the length
            const sa = snapTime(a, [dragItem]), sb = snapTime(b, [dragItem]);
            if (sa.x != null && (sb.x == null || Math.abs(sa.x - xOf(a)) <= Math.abs(sb.x - xOf(b)))) { a = Math.max(0, sa.t); b = a + len; guideX = xOf(a); }
            else if (sb.x != null) { b = Math.max(len, sb.t); a = b - len; guideX = xOf(b); }
          }
        }
        if (blk) { obj.start = a; if (type !== "sfx") obj.end = b; if (keys0 && grip === "move") obj.keys = keys0.map((k) => ({ ...k, t: +(k.t + a - range[0]).toFixed(3) })); } else Ed.tracks[ti].mutes[mi] = [a, b];
        if (canTrack) {  // find the track to drop onto, but don't move it live (that would relayout the lanes under the cursor)
          const el = document.elementFromPoint(ev.clientX, ev.clientY), ln = el && el.closest(`.lane[data-lane="ov"]`);
          dropTrack = ln ? +ln.dataset.track : dropTrack;
          $$(`.lane[data-lane="ov"]`).forEach((l) => l.classList.toggle("drop", +l.dataset.track === dropTrack && dropTrack !== (obj.track | 0)));
        }
        renderTL();
        if (canTrack) $$(`.lane[data-lane="ov"]`).forEach((l) => l.classList.toggle("drop", +l.dataset.track === dropTrack && dropTrack !== (obj.track | 0)));
        guideX == null ? hideGuide() : showGuide(guideX);
      }, (_, moved) => { hideGuide(); if (canTrack && moved && dropTrack !== (obj.track | 0)) obj.track = dropTrack; if (moved) edit(null, { before }); else seekOut(x / Ed.pps); });
    }
    if (lane?.classList.contains("audio")) {
      const ti = +lane.dataset.track, ghost = h("div", { class: "drag-ghost" });
      return drag(e, (ev) => { const x2 = canvasX(ev); if (!ghost.parentNode) $(".regions", lane).append(ghost); ghost.style.left = Math.min(x, x2) + "px"; ghost.style.width = Math.abs(x2 - x) + "px"; },
        (ev, moved) => {
          ghost.remove();
          if (!moved) { Ed.sel = { type: "track", t: ti }; seekOut(x / Ed.pps); renderTL(); updateTools(); renderInspector("part"); return; }
          const t2 = tOf(canvasX(ev)), a = Math.min(t, t2), b = Math.max(t, t2);
          if (b - a < 0.1) return;
          edit(() => { const m = Ed.tracks[ti].mutes; m.push([a, b]); m.sort((p, q) => p[0] - q[0]); Ed.sel = { type: "mute", t: ti, i: m.findIndex((r) => r[0] === a) }; });
          buildHeads();
        });
    }
    const pieceEl = e.target.closest("[data-piece]");
    if (pieceEl) {
      const pieceIdx = +pieceEl.dataset.piece, p0 = Ed.pieces[pieceIdx];
      Ed.multi = []; Ed.sel = { type: "piece", i: pieceIdx }; renderTL(); updateTools(); if (Ed.tab === "part") renderInspector();
      if (p0 && !p0.off) {  // drag a part sideways to drop it into another slot in the play order (magnetic, like CapCut)
        const before = Ed.snapshot(); let didReorder = false;
        return drag(e, (ev) => {
          const ot = clamp(canvasX(ev) / Ed.pps, 0, finalLength());
          const spans = pieceSpans(), kept = keptParts().filter((k) => spans.has(k.idx)), fromPos = kept.findIndex((k) => k.idx === pieceIdx);
          if (fromPos < 0) return;
          let toPos = kept.length - 1;                                      // drop before the part whose first half the cursor is in
          for (let s = 0; s < kept.length; s++) { const sp = spans.get(kept[s].idx); if (ot < (sp.o0 + sp.o1) / 2) { toPos = s; break; } }
          if (toPos !== fromPos) {
            const seq = kept.map((k) => k.idx); seq.splice(toPos, 0, seq.splice(fromPos, 1)[0]);
            seq.forEach((srcIdx, pos) => { Ed.pieces[srcIdx].order = pos; });
            didReorder = true; renderTL();
          }
          $$("#tl-pieces .piece").forEach((el) => el.classList.toggle("dragging", +el.dataset.piece === pieceIdx));
        }, (ev, moved) => { $$("#tl-pieces .piece.dragging").forEach((el) => el.classList.remove("dragging")); if (didReorder) { edit(null, { before }); toast("Part moved", "Dropped into the play order. Preview and export both follow it."); } else seekOut(canvasX(ev) / Ed.pps); });
      }
      seekOut(x / Ed.pps);
      return drag(e, (ev) => seekOut(canvasX(ev) / Ed.pps), () => {});
    }
    if (lane) { Ed.sel = null; Ed.multi = []; renderTL(); updateTools(); }   // any empty click in a track deselects (video track too)
    seekOut(x / Ed.pps);
    drag(e, (ev) => seekOut(canvasX(ev) / Ed.pps), () => {});
  };
}

/* ---------------------------------------------------------------- actions */
function splitAt(t) {
  const i = Ed.pieces.findIndex((p) => t > p.a + 0.08 && t < p.b - 0.08);
  if (i < 0) return toast("Can't split here", "Move the playhead inside a part, away from its edges.", { kind: "error", ms: 3000 });
  edit(() => {
    const p = Ed.pieces[i], first = { ...p, b: t, tr: null }, second = { ...p, a: t };
    if (p.anim && !p.anim.combo) {  // the In animation stays at the start, the Out at the end
      first.anim = p.anim.in ? { in: p.anim.in } : undefined; second.anim = p.anim.out ? { out: p.anim.out } : undefined;
      if (!first.anim) delete first.anim; if (!second.anim) delete second.anim;
    }
    Ed.pieces.splice(i, 1, first, second); Ed.sel = { type: "piece", i: i + 1 };
  });
}
/* Delete everything in the part under the playhead before it (left) or after it (right); the rest closes up. */
function deleteSide(side) {
  const t = nowT(), i = Ed.pieces.findIndex((p) => !p.off && t > p.a + 0.04 && t < p.b - 0.04);
  if (i < 0) return toast(`Can't delete ${side} here`, "Move the playhead inside a part that isn't cut.", { kind: "error", ms: 3000 });
  edit(() => {
    const p = Ed.pieces[i];
    // the transition at the part's end stays with whichever side is kept
    Ed.pieces.splice(i, 1, { ...p, b: t, tr: side === "right" ? p.tr || null : null, off: side === "left" }, { ...p, a: t, tr: side === "left" ? p.tr || null : null, off: side === "right" });
    Ed.sel = { type: "piece", i: side === "left" ? i + 1 : i };
  });
  if (side === "left") seek(t);
}
/* Your own markers on the ruler (game bookmarks are separate). */
const MARK_COLORS = ["#38bdf8", "#f472b6", "#facc15", "#4ade80", "#a78bfa"];
function addMarker() {
  const t = +nowT().toFixed(3);
  if ((Ed.marks || []).some((m) => Math.abs(m.t - t) < 0.05)) return toast("There's already a marker here", null, { kind: "info", ms: 1500 });
  edit(() => { Ed.marks = [...(Ed.marks || []), { id: "m" + Date.now().toString(36), t, label: `Marker ${(Ed.marks || []).length + 1}`, color: MARK_COLORS[(Ed.marks || []).length % MARK_COLORS.length] }].sort((a, b) => a.t - b.t); });
  drawRuler();
}
function jumpMarker(dir) {
  const t = nowT(), list = [...(Ed.marks || []).map((m) => m.t), ...(Ed.a.markers || []).map((m) => m.t)].sort((a, b) => a - b);
  const next = dir > 0 ? list.find((x) => x > t + 0.02) : [...list].reverse().find((x) => x < t - 0.02);
  if (next != null) seek(next);
}
/* Mirror ('h') or turn upside down ('v') the selected parts. */
function toggleFlip(axis) {
  const parts = selection().filter((x) => x.type === "piece");
  if (!parts.length) { const i = Ed.pieces.findIndex((p) => nowT() >= p.a && nowT() < p.b); if (i >= 0) parts.push({ type: "piece", i }); }
  if (!parts.length) return;
  edit(() => parts.forEach(({ i }) => { const p = Ed.pieces[i], f = p.flip || ""; p.flip = (f.includes(axis) ? f.replace(axis, "") : f + axis).split("").sort().join(""); if (!p.flip) delete p.flip; }));
  drawPlayhead(nowT());
  if (Ed.tab === "part") renderInspector();
}
/* Selection: Ed.sel is the item the inspector shows; Shift/Ctrl-click adds more to Ed.multi. */
const selKey = (s) => (s.type === "piece" ? `piece:${s.i}` : s.type === "mute" ? `mute:${s.t}:${s.i}` : `${s.type}:${s.id}`);
function selection() { return [Ed.sel, ...(Ed.multi || [])].filter(Boolean); }
function isSelected(s) { const k = selKey(s); return selection().some((x) => selKey(x) === k); }
function toggleSelected(s) {
  const k = selKey(s);
  if (!Ed.sel) { Ed.sel = s; return; }
  if (selKey(Ed.sel) === k) { Ed.sel = Ed.multi.shift() || null; return; }
  const i = Ed.multi.findIndex((x) => selKey(x) === k);
  if (i >= 0) Ed.multi.splice(i, 1); else Ed.multi.push(s);
}
function selectAll() {
  const all = [...Ed.pieces.map((_, i) => ({ type: "piece", i })), ...Ed.texts.map((x) => ({ type: "text", id: x.id })),
    ...Ed.overlays.map((x) => ({ type: "img", id: x.id })), ...Ed.sfx.map((x) => ({ type: "sfx", id: x.id })), ...Ed.effects.map((x) => ({ type: "fx", id: x.id }))];
  Ed.sel = all[0] || null; Ed.multi = all.slice(1); renderTL(); updateTools();
}
function deleteSel() {
  const s = Ed.sel;
  if (!s) return;
  if (Ed.multi.length) {
    const sel = selection(), pieces = sel.filter((x) => x.type === "piece").map((x) => Ed.pieces[x.i]);
    const restore = pieces.length && pieces.every((p) => p.off);
    if (!restore && pieces.length && Ed.pieces.every((p) => p.off || pieces.includes(p)))
      return toast("Keep at least one part", "Leave one part of the clip uncut.", { kind: "error" });
    edit(() => {
      pieces.forEach((p) => (p.off = !restore));
      sel.filter((x) => x.type === "cut").forEach((x) => { if (Ed.pieces[x.id]) Ed.pieces[x.id].tr = null; });
      for (const [type, key] of [["text", "texts"], ["img", "overlays"], ["sfx", "sfx"], ["fx", "effects"]]) {
        const ids = new Set(sel.filter((x) => x.type === type).map((x) => x.id));
        if (ids.size) Ed[key] = Ed[key].filter((x) => !ids.has(x.id));
      }
      Ed.sel = null; Ed.multi = [];
    });
    return;
  }
  if (s.type === "cut") { edit(() => { if (Ed.pieces[s.id]) Ed.pieces[s.id].tr = null; }); renderInspector(); return; }
  if (s.type === "piece") {
    const p = Ed.pieces[s.i];
    if (!p.off && Ed.pieces.filter((x) => !x.off).length === 1) return toast("Keep at least one part", "Split the clip first (S), then cut the part you don't want.", { kind: "error" });
    const sp = pieceSpans().get(s.i), t0 = nowT(), inside = !p.off && t0 >= p.a - 0.02 && t0 <= p.b + 0.02;
    edit(() => { p.off = !p.off; if (p.off) Ed.sel = null; });   // like CapCut: a deleted clip is gone, nothing left selected
    if (inside && sp) seekOut(sp.o0);                            // the playhead stays where the gap closed
  } else if (s.type === "mute") { edit(() => { Ed.tracks[s.t].mutes.splice(s.i, 1); Ed.sel = null; }); buildHeads(); }
  else if (["text", "img", "sfx", "fx"].includes(s.type)) {
    const key = { text: "texts", img: "overlays", sfx: "sfx", fx: "effects" }[s.type];
    edit(() => { Ed[key] = Ed[key].filter((x) => x.id !== s.id); Ed.sel = null; });
  }
}
/* Duplicate the selected text, image, effect or sound: the copy goes straight after it, with everything else the same
   (keyframes move along). Selects the copy. */
function duplicateSel() {
  const s = Ed.sel, key = s && { text: "texts", img: "overlays", sfx: "sfx", fx: "effects" }[s.type];
  const item = key && Ed[key].find((x) => x.id === s.id);
  if (!item) return toast("Select a text, image, effect or sound to duplicate", "", { kind: "info", ms: 2500 });
  const len = (item.end ?? item.start + (item.dur || 1)) - item.start;
  const start = item.start + len;   // straight after it, even past the end of the video (the edit runs on in black)
  const copy = JSON.parse(JSON.stringify(item));
  copy.id = uid(); copy.start = +start.toFixed(3);
  if (item.end != null) copy.end = +(start + len).toFixed(3);
  if (copy.keys) copy.keys = copy.keys.map((k) => ({ ...k, t: +(k.t + start - item.start).toFixed(3) }));
  edit(() => { Ed[key].push(copy); Ed.sel = { type: s.type, id: copy.id }; });
  renderTL(); renderTextLayer(nowT()); renderOverlayLayer(nowT()); renderInspector();
}
function addText() {
  const t = nowT(), id = uid();
  edit(() => { Ed.texts.push({ id, track: trackAbove(t, t + 3), text: "Nice shot", start: t, end: t < Ed.D - 0.5 ? Math.min(Ed.D, t + 3) : t + 3, x: 0.5, y: TEXT_SLOTS.bottom, scale: 1, rot: 0, size: 8, font: "impact", color: "#ffffff", background: false }); Ed.sel = { type: "text", id }; });
  renderInspector("text");
  setTimeout(() => $("#insp textarea")?.select(), 0);
}
function addAsset(a) {
  const t = nowT(), id = uid();
  if (a.kind === "image") edit(() => { Ed.overlays.push({ id, track: trackAbove(t, t + 3), asset: a.id, start: t, end: t < Ed.D - 0.5 ? Math.min(Ed.D, t + 3) : t + 3, x: 0.5, y: 0.5, w: 0.3 }); Ed.sel = { type: "img", id }; });
  else {
    const probe = new Audio(`${BASE}asset/${a.id}`);
    probe.onloadedmetadata = () => { const f = Ed.sfx.find((x) => x.id === id); if (f) { f.dur = probe.duration || 1; renderTL(); } };
    edit(() => { Ed.sfx.push({ id, track: trackAbove(t, t + 1), asset: a.id, start: t, volume: 1, dur: 1 }); Ed.sel = { type: "sfx", id }; });
  }
  toast(`Added ${a.name}`, "Drag it on the timeline to move it.", { kind: "info", ms: 2000 });
  renderInspector("part");
}
/* Captions (subtitles): shown at the bottom of the preview, burned into the export, and saved as .srt/.vtt. They share
   one style (Ed.capStyle) and each has a start, end and text. */
function addCaption() {
  const t = +nowT().toFixed(3), id = uid();
  const prev = [...Ed.captions].sort((a, b) => a.start - b.start).filter((c) => c.start <= t).pop();
  const start = prev && prev.end > t ? +prev.end.toFixed(3) : t;  // don't overlap the previous one
  edit(() => { Ed.captions.push({ id, start, end: Math.min(Ed.D, start + 2), text: "Caption" }); });
  renderTextLayer(nowT()); renderInspector("captions");
  setTimeout(() => { const el = $(`#insp .cap-row[data-cap="${id}"] input[type=text]`); el?.focus(); el?.select(); }, 0);
}
function renderCaptionsPanel(field, slider, seg) {
  const cs = Ed.capStyle;
  const setStyle = (fn) => { edit(() => { Ed.capStyle = { ...Ed.capStyle }; fn(Ed.capStyle); }); renderTextLayer(nowT()); renderInspector(); };
  const list = [...Ed.captions].sort((a, b) => a.start - b.start);
  const parts = [h("button", { class: "btn", onclick: addCaption }, ic("plus"), "Add caption at playhead"),
    h("div", { class: "hint" }, "Captions show along the bottom. On export they're burned into the video, and you can also save a .srt or .vtt file in the export settings."),
    field("Size", slider(cs, "size", 3, 14, 0.5, "Caption size", (v) => `${v}`)),
    field("Place", seg(cs, "pos", [["top", "Top"], ["center", "Middle"], ["bottom", "Bottom"]], () => renderTextLayer(nowT()))),
    field("Font", seg(cs, "font", [["impact", "Impact"], ["bold", "Bold"], ["clean", "Clean"], ["serif", "Serif"]], () => renderTextLayer(nowT()))),
    field("Colour", h("div", { class: "swatches" }, ["#ffffff", "#fbbf24", "#ff5a6e", "#67e8f9", "#34d399"].map((c) => h("button", { class: cs.color === c ? "on" : "", style: { "--c": c }, "aria-label": c, onclick: () => setStyle((s) => (s.color = c)) })))),
    field("Background", h("label", { class: "switch" }, h("input", { type: "checkbox", checked: cs.background, onchange: (ev) => setStyle((s) => (s.background = ev.target.checked)) }), h("span")))];
  if (!list.length) parts.push(h("div", { class: "hint" }, "No captions yet."));
  else parts.push(h("div", { class: "rows cap-list" }, list.map((c) => {
    let before = null;
    return h("div", { class: "cap-row", "data-cap": c.id },
      h("div", { class: "cap-times" },
        h("button", { class: "btn small ghost", "data-tip": "Go to the start", onclick: () => seek(c.start) }, fmt(c.start)),
        h("span", {}, "–"),
        h("button", { class: "btn small ghost", "data-tip": "Go to the end", onclick: () => seek(c.end) }, fmt(c.end))),
      h("input", { type: "text", value: c.text, "aria-label": "Caption text",
        onfocus: () => (before = Ed.snapshot()), oninput: (ev) => { c.text = ev.target.value; renderTextLayer(nowT()); }, onchange: () => edit(null, { before }) }),
      h("div", { class: "split-2" },
        h("button", { class: "btn small", onclick: () => { edit(() => { c.start = Math.min(nowT(), c.end - 0.2); }); renderInspector(); } }, "Start here"),
        h("button", { class: "btn small", onclick: () => { edit(() => { c.end = Math.max(nowT(), c.start + 0.2); }); renderInspector(); } }, "End here")),
      h("button", { class: "icon-btn", "aria-label": "Delete caption", html: icon("trash"), onclick: () => { edit(() => { Ed.captions = Ed.captions.filter((x) => x.id !== c.id); }); renderTextLayer(nowT()); renderInspector(); } }));
  })));
  return parts;
}
/* Audio track volume automation (ducking): keyframe a track's volume (vk = [{t, v}]) in source time. */
const trkNearestKf = (tr, t) => (tr.vk || []).find((k) => Math.abs(k.t - t) < 0.06);
function trkEnsureKf(tr, t) {
  let k = trkNearestKf(tr, t);
  if (!k) { k = { t: +t.toFixed(3), v: +trackVolAt(tr, t).toFixed(3) }; (tr.vk = tr.vk || []).push(k); tr.vk.sort((a, b) => a.t - b.t); }
  return k;
}
function renderTrackPanel(field, slider, tr) {
  const keyed = !!(tr.vk && tr.vk.length), now = nowT();
  const parts = [h("b", {}, tr.name + " audio"),
    h("div", { class: "hint" }, "Set the volume, or keyframe it to duck this track under the action (quieter) and bring it back up.")];
  if (!keyed) parts.push(slider(tr, "volume", 0, 2, 0.05, "Volume", (v) => `${Math.round(v * 100)}%`));
  parts.push(h("div", { class: "split-2" },
    h("button", { class: "btn small" + (trkNearestKf(tr, now) ? " primary" : ""), onclick: () => { edit(() => trkEnsureKf(tr, now)); renderTL(); renderInspector(); } }, ic("sparkle"), keyed ? "Keyframe volume here" : "Automate volume"),
    keyed ? h("button", { class: "btn small ghost", onclick: () => { edit(() => { delete tr.vk; }); renderTL(); renderInspector(); } }, "Clear keyframes") : null));
  if (keyed) {
    let before = null;
    const vhere = trackVolAt(tr, now);
    parts.push(field(h("span", {}, "Volume here ", h("span", {}, `${Math.round(vhere * 100)}%`)),
      h("input", { type: "range", min: 0, max: 2, step: 0.05, value: vhere, "aria-label": "Volume at the playhead",
        onpointerdown: () => (before = Ed.snapshot()), oninput: (ev) => { trkEnsureKf(tr, nowT()).v = +ev.target.value; renderTL(); }, onchange: () => { edit(null, { before }); renderInspector(); } })));
    parts.push(h("div", { class: "rows" }, [...tr.vk].sort((a, b) => a.t - b.t).map((k) => h("div", { class: "cap-row", style: { gridTemplateColumns: "auto 1fr auto" } },
      h("button", { class: "btn small ghost", onclick: () => seek(k.t) }, fmt(k.t)),
      h("span", { class: "hint num", style: { textAlign: "right" } }, `${Math.round(k.v * 100)}%`),
      h("button", { class: "icon-btn", "aria-label": "Remove keyframe", html: icon("trash"), onclick: () => { edit(() => { tr.vk = tr.vk.filter((x) => x !== k); if (!tr.vk.length) delete tr.vk; }); renderTL(); renderInspector(); } })))));
  }
  return parts;
}
function muteRangeAtPlayhead() {
  let ti = Ed.sel?.type === "track" || Ed.sel?.type === "mute" ? Ed.sel.t : Ed.tracks.findIndex((t) => t.name === "Mic");
  if (ti < 0) ti = 0;
  if (!Ed.tracks[ti]) return;
  const t = nowT();
  edit(() => { const m = Ed.tracks[ti].mutes; m.push([t, Math.min(Ed.D, t + 2)]); m.sort((p, q) => p[0] - q[0]); Ed.sel = { type: "mute", t: ti, i: m.findIndex((r) => r[0] === t) }; });
  buildHeads();
  toast(`Muted 2s of ${Ed.tracks[ti].name}`, "Drag its edges on the timeline to change how long.", { kind: "info", ms: 3000 });
}
$("#t-split").onclick = () => splitAt(nowT());
$("#t-delete").onclick = deleteSel;
$("#t-in").onclick = () => edit(() => { Ed.inT = clamp(nowT(), 0, Ed.outT - 0.2); });
$("#t-out").onclick = () => edit(() => { Ed.outT = clamp(nowT(), Ed.inT + 0.2, Ed.D); });
$("#t-text").onclick = addText;
$("#t-dl").onclick = () => deleteSide("left");
$("#t-dup").onclick = duplicateSel;
$("#t-dr").onclick = () => deleteSide("right");
$("#t-mark").onclick = addMarker;
$("#t-mirror").onclick = () => toggleFlip("h");
$("#t-flip").onclick = () => toggleFlip("v");
$("#t-media").onclick = () => renderInspector("media");
$("#t-mute").onclick = muteRangeAtPlayhead;
$("#t-snap").onclick = () => { Ed.snap = !Ed.snap; updateSnapBtn(); saveSettings({ ui: { timeline_snap: Ed.snap } }, true); toast(Ed.snap ? "Snapping on" : "Snapping off", "Hold Alt while dragging to bypass", { kind: "info", ms: 1500 }); };
$("#t-undo").onclick = undo;
$("#t-redo").onclick = redo;
$("#t-zoom").oninput = (e) => { const sc = $("#tl-scroll"), t = nowT(); Ed.zoom = +e.target.value; buildTimeline(); sc.scrollLeft = xOf(t) - sc.clientWidth / 2; };
$("#tp-play").onclick = () => (Ed.playing ? pause() : play());
$("#tp-start").onclick = () => seekOut(0);
$("#tp-end").onclick = () => seekOut(finalLength() - 0.04);
const frameStep = () => 1 / (Ed.a?.fps || 60);
$("#tp-back").onclick = () => { pause(); seekOut(playOut(nowT()) - frameStep()); };
$("#tp-fwd").onclick = () => { pause(); seekOut(playOut(nowT()) + frameStep()); };
$("#tp-loop").onclick = (e) => { Ed.loop = !Ed.loop; e.currentTarget.classList.toggle("on", Ed.loop); };
/* Sound: the player bar's Sound button opens one panel with everything about what you hear - the preview on/off, and each
   recorded source's volume, mute and solo (these used to be squeezed into the timeline's track headers). */
function setPreviewMuted(on) {
  Ed.previewMuted = on;
  $("#tp-sound").classList.toggle("on", on);
  $("#tp-sound-icon").innerHTML = icon(on ? "muted" : "volume");
  const fm = $("#fs-mute"); if (fm) fm.innerHTML = icon(on ? "muted" : "volume");
  renderSoundPop();
}
function renderSoundPop() {
  const pop = $("#sound-pop"); if (!pop) return;
  const row = (t, i) => {
    let before = null;
    const val = h("span", { class: "sp-val" }, Math.round(t.volume * 100) + "%");
    return h("div", { class: "sp-row" + (t.muted ? " muted" : "") },
      h("span", { class: "sp-sw", style: { background: t.color } }),
      h("span", { class: "sp-name", title: t.name }, t.name),
      h("button", { class: "sp-btn" + (t.muted ? " on" : ""), "aria-label": t.muted ? `Unmute ${t.name}` : `Mute ${t.name}`, "data-tip": t.muted ? "Unmute (in the export too)" : "Mute (in the export too)", html: icon(t.muted ? "muted" : "volume"),
        onclick: () => { edit(() => { t.muted = !t.muted; }); buildHeads(); renderSoundPop(); } }),
      h("button", { class: "sp-btn solo" + (t.solo ? " on" : ""), "aria-label": `Solo ${t.name}`, "data-tip": t.solo ? "Stop soloing" : "Solo: hear only this while editing (the export isn't changed)",
        onclick: () => { t.solo = !t.solo; buildHeads(); renderSoundPop(); } }, "S"),
      h("input", { type: "range", min: 0, max: 2, step: 0.05, value: t.volume, "aria-label": `${t.name} volume`, "data-track": i,
        onpointerdown: () => (before = Ed.snapshot()), oninput: (e) => { t.volume = +e.target.value; val.textContent = Math.round(t.volume * 100) + "%"; },
        onchange: () => { edit(null, { before: before || Ed.snapshot() }); buildHeads(); } }),
      val);
  };
  put(pop, h("div", { class: "rm-head" }, "Sound"),
    h("label", { class: "sp-preview" }, h("input", { type: "checkbox", checked: !Ed.previewMuted, onchange: (e) => setPreviewMuted(!e.target.checked) }), h("span", {}, "Play sound in the preview")),
    h("hr"),
    Ed.tracks.length ? Ed.tracks.map(row) : h("div", { class: "hint" }, "This clip has no recorded sound."),
    h("div", { class: "hint sp-foot" }, "Volume and mute go into the export. Solo only changes what you hear while editing."));
}
function closeSoundPop() { $("#sound-pop")?.remove(); removeEventListener("mousedown", soundOutside); }
function soundOutside(ev) { if (!ev.target.closest("#sound-pop, #tp-sound")) closeSoundPop(); }
function openSoundPop(anchor) {
  closeSoundPop();
  const pop = h("div", { class: "ratio-menu sound-pop", id: "sound-pop", role: "dialog", "aria-label": "Sound", onkeydown: (ev) => { if (ev.key === "Escape") closeSoundPop(); } });
  document.body.append(pop); renderSoundPop();
  const r = anchor.getBoundingClientRect(), mr = pop.getBoundingClientRect();
  pop.style.left = Math.max(8, Math.min(innerWidth - mr.width - 8, r.right - mr.width)) + "px";
  const above = r.top - mr.height - 6;
  pop.style.top = Math.max(8, above > 8 ? above : Math.min(r.bottom + 6, innerHeight - mr.height - 8)) + "px";
  setTimeout(() => addEventListener("mousedown", soundOutside), 0);
}
$("#tp-sound").onclick = (ev) => ($("#sound-pop") ? closeSoundPop() : openSoundPop(ev.currentTarget));
$("#tp-sound-icon").innerHTML = icon("volume");
$("#tp-full").onclick = () => (document.fullscreenElement ? document.exitFullscreen() : $("#ed-screen").requestFullscreen().then(() => setTimeout(fitVideo, 100)).catch(() => {}));

/* Full screen: play/pause, frame steps, a scrub bar, time, volume and exit, over the picture. They fade out after
   2.5 s without the mouse moving and come back when it moves. Click the picture to play or pause. */
{
  const bar = $("#ed-fs"), scrub = $("#fs-scrub");
  let hideT = 0, dragging = false;
  const show = () => { bar.classList.add("on"); $("#ed-screen").classList.remove("idle"); clearTimeout(hideT); hideT = setTimeout(() => { if (!dragging && Ed.playing) { bar.classList.remove("on"); $("#ed-screen").classList.add("idle"); } }, 2500); };
  const sync = () => {
    if (!document.fullscreenElement || !Ed.a) return;
    $("#fs-play").innerHTML = icon(Ed.playing ? "pause" : "play");
    $("#fs-play").setAttribute("aria-label", Ed.playing ? "Pause" : "Play");
    $("#fs-time").textContent = `${fmt(nowT())} / ${fmt(Ed.D)}`;
    if (!dragging) scrub.value = Ed.D ? (nowT() / Ed.D) * 1000 : 0;
    scrub.style.setProperty("--p", `${scrub.value / 10}%`);
  };
  document.addEventListener("fullscreenchange", () => {
    const on = document.fullscreenElement === $("#ed-screen");
    bar.hidden = !on;
    $("#ed-screen").classList.remove("idle");
    if (on) {
      $("#fs-back").innerHTML = icon("back5"); $("#fs-fwd").innerHTML = icon("fwd5"); $("#fs-exit").innerHTML = icon("shrink");
      $("#fs-mute").innerHTML = icon(Ed.previewMuted ? "muted" : "volume");
      show(); sync();
    }
    setTimeout(() => { fitVideo(); clampPan(); applyPreviewZoom(); }, 60);
  });
  $("#ed-screen").addEventListener("mousemove", () => document.fullscreenElement && show());
  video.addEventListener("timeupdate", sync);
  video.addEventListener("play", () => { sync(); show(); });
  video.addEventListener("pause", () => { sync(); show(); });
  $("#fs-play").onclick = () => { Ed.playing ? pause() : play(); setTimeout(sync, 50); };
  $("#fs-back").onclick = () => { seek(nowT() - 5); sync(); };
  $("#fs-fwd").onclick = () => { seek(nowT() + 5); sync(); };
  $("#fs-exit").onclick = () => document.exitFullscreen();
  $("#fs-mute").onclick = () => setPreviewMuted(!Ed.previewMuted);
  scrub.addEventListener("input", () => { dragging = true; seek((scrub.value / 1000) * Ed.D); scrub.style.setProperty("--p", `${scrub.value / 10}%`); $("#fs-time").textContent = `${fmt(nowT())} / ${fmt(Ed.D)}`; });
  scrub.addEventListener("change", () => { dragging = false; show(); });
  $("#ed-screen").addEventListener("click", (e) => {
    if (!document.fullscreenElement || e.target.closest("#ed-fs, #ed-pz, img, .text-item, #ed-crop")) return;
    Ed.playing ? pause() : play();
    setTimeout(sync, 50);
  });
  setInterval(() => document.fullscreenElement && sync(), 250);
}
document.addEventListener("fullscreenchange", () => setTimeout(fitVideo, 60));
$("#ed-back").onclick = () => back();
$("#ed-title").addEventListener("keydown", (e) => { if (e.key === "Enter") e.target.blur(); });
$("#ed-title").addEventListener("change", (e) => { const title = e.target.value.trim(); if (title) api("rename", { id: Ed.id, title }).then(() => loadLibrary()).catch(errorToast); });
$("#ed-export").onclick = () => openExportDialog();
$("#ed-discord").onclick = () => openExportDialog("discord");
$("#ed-quick").onclick = () => {
  if (!Ed.a) return;
  if (Ed.pieces.some((p) => p.off) || Ed.texts.length || Ed.overlays.length || Ed.sfx.length) toast("Quick trim only keeps the start and end", "Cuts, text and media need a full Export.", { kind: "info" });
  const ks = keptSegs(), qa = ks.length ? Math.min(...ks.map((s) => s.a)) : Ed.inT, qb = ks.length ? Math.max(...ks.map((s) => s.b)) : Ed.outT;  // the clip's overall extent
  api("export_trim", { id: Ed.id, a: qa, b: qb, title: `${Ed.a.title} trim` }).then((j) => { Ed.job = j; renderInspector("export"); }).catch(errorToast);
};

/* ---------------------------------------------------------------- inspector */
$$(".tabs button").forEach((b) => b.addEventListener("click", () => renderInspector(b.dataset.tab)));
function renderInspector(tab) {
  if (tab) Ed.tab = tab;
  $$(".tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === Ed.tab));
  const body = $("#insp");
  if (!Ed.a) return put(body);
  const field = (label, ...ctl) => h("div", { class: "field" }, h("label", {}, label), ctl);
  const seg = (obj, key, options, after) => h("div", { class: "seg" }, options.map(([v, l]) => h("button", { class: String(obj[key]) === String(v) ? "on" : "",
    onclick: () => { edit(() => { obj[key] = v; }); after?.(); renderInspector(); } }, l)));
  const slider = (obj, key, min, max, step, label, fmtv) => { let before; const v = h("span", {}, fmtv(obj[key])); return field(h("span", {}, label, " ", v),
    h("input", { type: "range", min, max, step, value: obj[key], "aria-label": label, onpointerdown: () => (before = Ed.snapshot()), oninput: (e) => { obj[key] = +e.target.value; v.textContent = fmtv(obj[key]); applyLook(); renderTextLayer(nowT()); renderOverlayLayer(nowT()); }, onchange: () => edit(null, { before }) })); };
  const e = Ed.exp, f = S.state.ffmpeg.formats || {};
  let parts = [];
  if (Ed.tab === "export") {
    const job = Ed.job, busy = job?.state === "running" || job?.state === "queued";
    const fmtName = { mp4: "MP4", mov: "MOV", mkv: "MKV", webm: "WebM", gif: "GIF", mp3: "MP3", m4a: "M4A", wav: "WAV", flac: "FLAC" }[e.format] || e.format;
    const [ow, oh] = xdDims(e);
    parts = [
      field("Frame", h("button", { class: "btn small ratio-btn", onclick: (ev) => openRatioMenu(ev.currentTarget) }, ratioIcon(frameShape()), ratioLabel(), fitMode() ? ", fit" : "")),
      frameShape() && !fitMode() ? h("div", { class: "hint" }, "Drag the box on the video to choose what stays in frame.") : null,
      h("table", { class: "list xd-summary" }, [["Format", `${fmtName}${e.codec && !["gif", "mp3", "m4a", "wav", "flac"].includes(e.format) ? `, ${XD_CODEC[e.codec] || e.codec}` : ""}`],
        ["Size", `${ow} × ${oh}`], ["Frame rate", e.fps === "source" || !e.fps ? "Same as clip" : `${e.fps} fps`], ["Length", fmtDur(finalLength())],
        ["Save to", e.folder || "Waver library"]].map(([k, v]) => h("tr", {}, h("th", {}, k), h("td", {}, v)))),
      h("button", { class: "btn primary", disabled: busy, onclick: () => openExportDialog() }, ic("export"), "Export..."),
      h("div", { class: "hint" }, "Opens the export settings. Nothing is rendered until you press Export there."),
    ];
  } else if (Ed.tab === "part") {
    const s = Ed.sel;
    if (s?.type === "piece") {
      const p = Ed.pieces[s.i];
      parts = [h("b", {}, `Part ${s.i + 1}: ${fmt(p.a)} to ${fmt(p.b)}`), field("Speed", seg(p, "speed", SPEEDS.map((v) => [v, `${v}×`]))),
        h("div", { class: "hint" }, (p.speed || 1) < 1 ? "Slow motion. The sound keeps its pitch." : (p.speed || 1) > 1 ? "Sped up. The sound keeps its pitch." : "Pick a speed for just this part. Split first (S) to slow down a single moment."),
        ...renderAnimationPanel(field, s.i),
        field("Mirror and flip", h("div", { class: "seg" }, h("button", { class: (p.flip || "").includes("h") ? "on" : "", onclick: () => toggleFlip("h") }, "Mirror"),
          h("button", { class: (p.flip || "").includes("v") ? "on" : "", onclick: () => toggleFlip("v") }, "Upside down"))),
        h("button", { class: "btn", onclick: deleteSel }, p.off ? "Restore this part" : "Cut this part")];
    } else if (s?.type === "img") {
      const o = Ed.overlays.find((x) => x.id === s.id);
      parts = o ? [h("b", {}, assetName(o.asset)), ...transformFields("img", o, field), ...renderTextAnimPanel(field, o, true),
        h("div", { class: "hint" }, "On the video: drag to move, drag a corner to resize, drag the round handle to rotate. Drag its block on the timeline to change when it shows."),
        h("div", { class: "split-2" }, h("button", { class: "btn small", onclick: () => edit(() => { o.start = nowT(); o.end = Math.max(o.end, o.start + 0.2); }) }, "Start at playhead"), h("button", { class: "btn small", onclick: () => edit(() => { o.end = Math.max(nowT(), o.start + 0.2); }) }, "End at playhead")),
        h("button", { class: "btn danger", onclick: deleteSel }, "Remove")] : [];
    } else if (s?.type === "sfx") {
      const fx = Ed.sfx.find((x) => x.id === s.id);
      parts = fx ? [h("b", {}, assetName(fx.asset)), slider(fx, "volume", 0, 2, 0.05, "Volume", (v) => `${Math.round(v * 100)}%`),
        slider(fx, "fade_in", 0, Math.min(3, fx.dur || 3), 0.05, "Fade in", (v) => (v ? `${v.toFixed(2)}s` : "Off")),
        slider(fx, "fade_out", 0, Math.min(3, fx.dur || 3), 0.05, "Fade out", (v) => (v ? `${v.toFixed(2)}s` : "Off")),
        h("button", { class: "btn small", onclick: () => { const a = new Audio(`${BASE}asset/${fx.asset}`); a.volume = clamp(fx.volume, 0, 1); a.play(); } }, ic("play"), "Preview"),
        h("button", { class: "btn small", onclick: () => edit(() => { fx.start = nowT(); }) }, "Move to playhead"), h("button", { class: "btn danger", onclick: deleteSel }, "Remove")] : [];
    } else if (s?.type === "track") {
      parts = renderTrackPanel(field, slider, Ed.tracks[s.t]);
    } else parts = [h("div", { class: "hint" }, "Select a part of the video to change its speed, or an image or sound effect to adjust it. Click an audio track to automate its volume.")];
    if (s?.type !== "track") parts.push(h("hr", { style: { border: 0, borderTop: "1px solid var(--line)", width: "100%" } }), h("b", {}, "Whole clip"),
      slider(e, "fade_in", 0, 3, 0.1, "Fade in", (v) => (v ? `${v.toFixed(1)}s` : "Off")), slider(e, "fade_out", 0, 3, 0.1, "Fade out", (v) => (v ? `${v.toFixed(1)}s` : "Off")));
  } else if (Ed.tab === "media") {
    const sounds = Ed.assets.filter((a) => a.kind === "sound"), images = Ed.assets.filter((a) => a.kind === "image" && a.pack !== "Waver stickers"),
      stickers = Ed.assets.filter((a) => a.kind === "image" && a.pack === "Waver stickers");
    parts = [h("div", { class: "split-2" }, h("button", { class: "btn", onclick: () => api("assets_import").then((ids) => { if (ids.length) { toast(`Imported ${ids.length}`); api("assets").then((l) => { Ed.assets = l; renderInspector(); }); } }).catch(errorToast) }, ic("upload"), "Import"),
        h("button", { class: "btn ghost", onclick: () => api("assets").then((l) => { Ed.assets = l; renderInspector(); }) }, ic("refresh"), "Refresh")),
      h("div", { class: "hint" }, "Click to add at the playhead. Import your own sounds, music, images, GIFs and memes."),
      h("input", { class: "asset-search", type: "search", placeholder: "Search sounds, images, stickers…", value: Ed.assetQ || "", "aria-label": "Search assets", oninput: (ev) => filterAssets(ev.target.value) }),
      h("b", { class: "asset-head" }, "Sound effects"), h("div", { class: "asset-list" }, sounds.map((a) => h("div", { class: "asset snd", "data-name": a.name.toLowerCase(), role: "button", tabindex: "0", "data-tip": `Add ${a.name} at the playhead`, onclick: () => addAsset(a), onkeydown: (ev) => { if (ev.key === "Enter") addAsset(a); } },
        ic("music"), h("span", {}, a.name), h("button", { class: "icon-btn", "aria-label": `Preview ${a.name}`, "data-tip": "Preview", html: icon("play"), onclick: (ev) => { ev.stopPropagation(); previewSound(a.id); } })))),
      stickers.length ? [h("b", { class: "asset-head" }, "Stickers"), h("div", { class: "asset-grid stickers" }, stickers.map((a) => h("button", { class: "asset", "data-sticker": a.name, "data-name": a.name.toLowerCase(), "data-tip": `Add ${a.name} at the playhead`, onclick: () => addAsset(a) }, h("img", { src: `${BASE}asset/${a.id}`, alt: "" }), h("span", {}, a.name))))] : null,
      h("b", { class: "asset-head" }, "Your images, GIFs and memes"), images.length ? h("div", { class: "asset-grid" }, images.map((a) => h("button", { class: "asset", "data-name": a.name.toLowerCase(), onclick: () => addAsset(a) }, h("img", { src: `${BASE}asset/${a.id}`, alt: "" }), h("span", {}, a.name))))
        : h("div", { class: "hint" }, "None yet. Import PNGs, JPGs or GIFs and they'll show here for every clip.")];
  } else if (Ed.tab === "text") {
    const sel = Ed.sel?.type === "text" ? Ed.texts.find((x) => x.id === Ed.sel.id) : null;
    parts = [h("button", { class: "btn", onclick: addText }, ic("plus"), "Add text at playhead"),
      Ed.texts.length ? h("div", { class: "rows" }, Ed.texts.map((x) => h("button", { class: "pick simple", "data-text": x.id, style: sel === x ? { borderColor: "var(--accent)" } : null, onclick: () => { Ed.sel = { type: "text", id: x.id }; seek(x.start + 0.01); renderTL(); updateTools(); renderInspector("text"); } },
        h("div", {}, h("b", {}, x.text || "Text"), h("span", {}, `${fmt(x.start)} to ${fmt(x.end)}`))))) : h("div", { class: "hint" }, "No text yet. It shows on top of the video in the export.")];
    if (sel) {
      let before = null;
      parts.push(field("Text", h("textarea", { value: sel.text, "aria-label": "Text", onfocus: () => (before = Ed.snapshot()), oninput: (ev) => { sel.text = ev.target.value; renderTL(); renderTextLayer(nowT()); const b = $(`[data-text="${sel.id}"] b`); if (b) b.textContent = sel.text || "Text"; }, onchange: () => edit(null, { before }) })),
        slider(sel, "size", 3, 20, 0.5, "Size", (v) => `${v}`),
        field("Place", h("div", { class: "seg" }, [["top", "Top"], ["center", "Middle"], ["bottom", "Bottom"]].map(([k, l]) => h("button", {
          class: sel.x != null ? (Math.abs(sel.x - 0.5) < 0.001 && Math.abs(sel.y - TEXT_SLOTS[k]) < 0.001 ? "on" : "") : (sel.pos || "bottom") === k ? "on" : "",
          onclick: () => { edit(() => { makeFree(sel); sel.x = 0.5; sel.y = TEXT_SLOTS[k]; sel.pos = k; }); renderTextLayer(nowT()); renderInspector(); } }, l)))),
        transformFields("text", sel, field),
        ...renderTextAnimPanel(field, sel),
        field("Font", seg(sel, "font", [["impact", "Impact"], ["bold", "Bold"], ["clean", "Clean"], ["serif", "Serif"]])),
        field("Case", seg(sel, "case", [["none", "Aa"], ["upper", "AA"], ["lower", "aa"], ["title", "Aa Bb"]], () => renderTextLayer(nowT()))),
        field("Colour", h("div", { class: "swatches" }, ["#ffffff", "#fbbf24", "#ff5a6e", "#67e8f9", "#34d399", "#c084fc"].map((c) => h("button", { class: sel.color === c ? "on" : "", style: { "--c": c }, "aria-label": c, onclick: () => { edit(() => (sel.color = c)); renderInspector(); } })))),
        field("Background box", h("label", { class: "switch" }, h("input", { type: "checkbox", checked: sel.background, onchange: (ev) => edit(() => (sel.background = ev.target.checked)) }), h("span"))),
        ...renderTextStylePanel(field, sel),
        h("div", { class: "split-2" }, h("button", { class: "btn small", onclick: () => { edit(() => { sel.start = Math.min(nowT(), sel.end - 0.2); }); renderInspector(); } }, `Start ${fmt(sel.start)}`),
          h("button", { class: "btn small", onclick: () => { edit(() => { sel.end = Math.max(nowT(), sel.start + 0.2); }); renderInspector(); } }, `End ${fmt(sel.end)}`)),
        h("div", { class: "hint" }, "On the video: drag to move, drag a corner to resize, drag the round handle to rotate, double-click to type. Click Start or End to set it to the playhead."),
        h("button", { class: "btn danger", onclick: () => { Ed.sel = { type: "text", id: sel.id }; deleteSel(); renderInspector(); } }, "Delete text"));
    }
  } else if (Ed.tab === "captions") {
    parts = renderCaptionsPanel(field, slider, seg);
  } else if (Ed.tab === "look") {
    parts = renderColourPanel(field);
  } else if (Ed.tab === "fx") {
    parts = renderEffectsPanel(field, seg);
  } else if (Ed.tab === "trans") {
    parts = renderTransitionsPanel(field, seg);
  } else if (Ed.tab === "info") {
    const entry = S.lib.items.find((x) => x.id === Ed.id) || {};
    parts = [h("table", { class: "list" }, [["Game", entry.game], ["Recorded", entry.created && new Date(entry.created).toLocaleString()], ["Length", fmtDur(Ed.D)],
        ["Size", `${Ed.a.width}×${Ed.a.height} at ${Math.round(Ed.a.fps)} FPS`], ["Codec", Ed.a.codec], ["Tracks", Ed.tracks.map((t) => t.name).join(", ") || "None"]].map(([k, v]) => h("tr", {}, h("th", {}, k), h("td", {}, v || "-")))),
      h("button", { class: "btn", onclick: () => api("set_thumbnail", { id: Ed.id, t: video.currentTime }).then(() => { toast("Thumbnail updated"); loadLibrary(); }) }, ic("image"), "Use this frame as thumbnail"),
      h("button", { class: "btn", onclick: () => grabFrame() }, ic("shot"), "Save this frame as a photo"),
      (Ed.a.markers || []).length ? [h("b", {}, "Bookmarks"), h("div", { class: "rows" }, Ed.a.markers.map((m) => h("button", { class: "pick simple", onclick: () => seek(m.t) }, h("div", {}, h("b", {}, m.label), h("span", {}, fmt(m.t))))))] : null,
      h("button", { class: "btn ghost", onclick: () => clipInfo(entry) }, ic("info"), "Notes and file details")];
  }
  put(body, parts);
  if (Ed.tab === "media") filterAssets(Ed.assetQ || "");
  renderFoot();
}
function filterAssets(q) {
  Ed.assetQ = q;
  const needle = (q || "").trim().toLowerCase();
  $$("#insp .asset").forEach((el) => { el.hidden = !!needle && !(el.dataset.name || "").includes(needle); });
  $$("#insp .asset-head").forEach((hd) => {  // hide a section heading when nothing under it matches
    const grid = hd.nextElementSibling;
    const anyVisible = grid && [...grid.querySelectorAll(".asset")].some((el) => !el.hidden);
    hd.hidden = !!needle && !anyVisible;
  });
}
function renderFoot() {
  const job = Ed.job, foot = $("#insp-foot");
  if (!job || !Ed.a) return put(foot);
  const pct = Math.round((job.progress || 0) * 100);
  put(foot, h("div", { class: "export-state" },
        h("div", { class: "row" }, h("b", {}, { done: "Exported", error: "Export failed", cancelled: "Cancelled", queued: "Waiting in queue", running: "Exporting..." }[job.state]),
          h("span", { class: "num hint" }, job.state === "running" ? `${pct}%${job.eta != null ? `, ${fmtDur(job.eta)} left` : ""}` : job.state === "done" ? fmtBytes(job.size) : "",
            !["running", "queued"].includes(job.state) ? h("button", { class: "icon-btn", "aria-label": "Dismiss", style: { marginLeft: "6px", verticalAlign: "middle" }, html: icon("x"), onclick: () => { Ed.job = null; renderFoot(); } }) : null)),
        ["running", "queued"].includes(job.state) ? h("div", { class: "progress" }, h("b", { style: { width: pct + "%" } })) : null,
        job.error ? h("div", { class: "hint", style: { color: "#ff8a99" } }, job.error) : null,
        ["running", "queued"].includes(job.state) ? h("button", { class: "btn small", onclick: () => api("export_cancel", { job_id: job.id }) }, "Cancel") : null,
        job.state === "done" ? h("div", { class: "row" }, job.entry ? h("button", { class: "btn small primary", onclick: () => api("copy_files", { ids: [job.entry.id] }).then(() => toast("Copied", "Paste it anywhere with Ctrl+V")) }, ic("copy"), "Copy file") : null,
          h("button", { class: "btn small", onclick: () => api("open_clip", { path: job.path }) }, "Play"), h("button", { class: "btn small ghost", onclick: () => api("show_in_folder", { path: job.path }) }, "Show")) : null));
}

let previewAudio = null;
function previewSound(id) { previewAudio?.pause(); previewAudio = new Audio(`${BASE}asset/${id}`); previewAudio.play().catch(() => {}); }

async function startExport(overrides, suffix = "") {
  if (!Ed.a) return;
  if (!keptSegs().length) return toast("Everything is cut", "Restore a part before exporting.", { kind: "error" });
  pause();
  const exp = { ...Ed.exp, ...(overrides || {}) };
  const caps = Ed.captions || [], texts = exp.format && !["mp3", "m4a", "wav", "flac"].includes(exp.format) ? [...Ed.texts, ...caps.map(capText)] : Ed.texts;
  const project = { clip_id: Ed.id, segments: keptSegs(), tracks: Ed.tracks.map((t) => ({ index: t.index, volume: t.volume, muted: t.muted, mutes: t.mutes, vk: t.vk })),
    texts, overlays: Ed.overlays, sfx: Ed.sfx, effects: Ed.effects, captions: caps, track_names: Ed.tracks.map((t) => t.name),
    export: { ...exp, title: ((Ed.saveAs || `${Ed.a.title} edit`) + suffix).trim() } };
  try { Ed.job = await api("export", { project }); renderInspector("export"); } catch (e) { errorToast(e); }
}
bus.on("export", (job) => {
  if (Ed.job && job.id === Ed.job.id) { Ed.job = job; if (S.page === "editor") renderFoot(); if (job.state === "done" && S.page === "editor") toast(`Exported ${job.title}`, fmtBytes(job.size), { actions: [{ label: "Copy", run: () => job.entry && api("copy_files", { ids: [job.entry.id] }).then(() => toast("Copied", "Paste it anywhere with Ctrl+V")) }] }); }
});

/* ---------------------------------------------------------------- keyboard */
const ED_KEYS = [["Space or K", "Play / pause"], ["J", "Back 5 seconds"], ["← →", "One frame back / forward"], ["Shift + ← →", "One second back / forward"],
  ["Home / End", "Go to start / end"], ["S or Ctrl + B", "Split at the playhead"], ["Delete", "Cut or restore the selected part, remove the selected item"], ["Ctrl + Shift + D", "Delete the selected part and close the gap"],
  ["I / O", "Set start / end at the playhead"], ["T", "Add text"], ["M", "Mute 2 seconds of the selected track"], ["L", "Loop playback"],
  ["Q / W", "Delete left / right of the playhead in that part"], ["N", "Add a marker"], ["[ / ]", "Previous / next marker"], ["Ctrl + [ / ]", "Move the selected part earlier / later"], ["F", "Full screen preview"], ["+ / -", "Zoom the timeline"], ["Ctrl + scroll", "Zoom the preview (or the timeline, over the timeline)"], ["Ctrl + 0", "Fit the preview"], ["Ctrl + Z / Ctrl + Y", "Undo / redo"], ["Ctrl + E", "Open the export settings"], ["Esc", "Clear the selection"], ["Shift / Ctrl + click", "Select several parts, texts, images or sounds"], ["Ctrl + A", "Select everything on the timeline"], ["Ctrl + D", "Duplicate the selected text, image, effect or sound"], ["Ctrl + C / X / V", "Copy, cut and paste texts, images, effects and sounds (pastes at the playhead)"], ["Ctrl + Shift + C / V", "Copy a thing's attributes and paste them onto others of the same kind"], ["V", "Turn the selected text, image, effect or sound off or on"], ["Right-click", "Menu for whatever is under the mouse"], ["\\ (hold)", "See the original, before your edits"],
  ["Click a cut's round button", "Pick a transition for that cut"], ["Drag on an audio track", "Mute that part"], ["Drag block edges", "Change when text, images and muted parts start and end"]];
function showShortcuts() {
  modal("Editor shortcuts", null, h("div", { class: "keys-grid" }, ED_KEYS.map(([k, d]) => h("div", {}, h("kbd", {}, k), h("span", {}, d)))),
    [h("button", { class: "btn primary", onclick: closeLayer }, "Done")], { wide: true });
}
$("#t-keys").onclick = showShortcuts;
async function grabFrame() {
  if (!Ed.a) return;
  try { const e = await api("grab_frame", { id: Ed.id, t: video.currentTime }); loadLibrary([e.id]);
    toast("Frame saved", "It's in your Screenshots.", { thumb: `${BASE}thumb/${e.id}.jpg?t=${Date.now()}`, actions: [{ label: "View", primary: true, run: () => go("screenshots") }] }); }
  catch (err) { errorToast(err); }
}
/* Hold the Compare button (or the \\ key) to see the clip without the look, effects, text and images. */
const setCompare = (on) => { $("#ed-box")?.classList.toggle("comparing", on); $("#tp-compare")?.classList.toggle("on", on); };
(() => {
  const btn = $("#tp-compare");
  if (btn) {
    btn.addEventListener("pointerdown", (e) => { e.preventDefault(); setCompare(true); });
    ["pointerup", "pointerleave", "pointercancel"].forEach((ev) => btn.addEventListener(ev, () => setCompare(false)));
  }
})();
addEventListener("keyup", (e) => { if (S.page === "editor" && e.key === "\\") setCompare(false); });
addEventListener("keydown", (e) => {
  if (S.page !== "editor" || e.target.closest("input, textarea, select") || e.target.isContentEditable || $("#layer").children.length) return;
  if (e.key === "\\" && !e.repeat) { e.preventDefault(); setCompare(true); return; }
  if (!Ed.a || Ed.loading) { if (e.key === " ") { e.preventDefault(); Ed.wantPlay = !Ed.wantPlay; } return; }
  const k = e.key.toLowerCase(), ctrl = e.ctrlKey || e.metaKey;
  if (e.key === "?") { e.preventDefault(); showShortcuts(); return; }
  if (k === " ") { e.preventDefault(); Ed.playing ? pause() : play(); }
  else if (ctrl && k === "z" && !e.shiftKey) { e.preventDefault(); undo(); }
  else if (ctrl && (k === "y" || (k === "z" && e.shiftKey))) { e.preventDefault(); redo(); }
  else if (ctrl && k === "e") { e.preventDefault(); openExportDialog(); }
  else if (ctrl && k === "0") { e.preventDefault(); fitPreview(); }
  else if (ctrl && (k === "=" || k === "+" || k === "-")) {
    e.preventDefault();
    const r = $("#ed-screen").getBoundingClientRect();
    zoomPreviewAt(Ed.pz * (k === "-" ? 1 / 1.25 : 1.25), r.left + r.width / 2, r.top + r.height / 2);
  }
  else if (ctrl && k === "a") { e.preventDefault(); selectAll(); }
  else if (ctrl && k === "b") { e.preventDefault(); splitAt(nowT()); }        // CapCut split
  else if (ctrl && e.shiftKey && k === "d") { e.preventDefault(); deleteSel(); }          // CapCut delete & close gap
  else if (ctrl && k === "d") { e.preventDefault(); duplicateSel(); }
  else if (ctrl && (k === "arrowup" || k === "arrowdown")) {  // move the selected overlay up/down a track, like CapCut
    e.preventDefault();
    const obj = Ed.sel && (Ed.sel.type === "text" || Ed.sel.type === "img") ? findItem(Ed.sel.type, Ed.sel.id) : null;
    if (obj) edit(() => { obj.track = Math.max(0, (obj.track | 0) + (k === "arrowup" ? 1 : -1)); });
  }
  else if (ctrl && (k === "[" || k === "]")) {  // reorder the selected video part earlier/later in the output
    if (Ed.sel?.type === "piece") { e.preventDefault(); movePart(Ed.sel.i, k === "[" ? -1 : 1); }
  }
  else if (ctrl) return;
  else if (k === "s" || (k === "b" && !e.shiftKey)) splitAt(nowT());
  else if (k === "q") deleteSide("left");
  else if (k === "w") deleteSide("right");
  else if (k === "n") addMarker();
  else if (k === "[") jumpMarker(-1);
  else if (k === "]") jumpMarker(1);
  else if (k === "delete" || k === "backspace") deleteSel();
  else if (k === "i") $("#t-in").click();
  else if (k === "o") $("#t-out").click();
  else if (k === "t") { e.preventDefault(); addText(); }
  else if (k === "m") muteRangeAtPlayhead();
  else if (k === "f") $("#tp-full").click();
  else if (k === "l") $("#tp-loop").click();
  else if (k === "j") seekOut(playOut(nowT()) - 5);
  else if (k === "k") Ed.playing ? pause() : play();
  else if (k === "arrowleft" || k === "arrowright") {
    e.preventDefault();
    const dir = k === "arrowleft" ? -1 : 1;
    const obj = Ed.sel ? findItem(Ed.sel.type, Ed.sel.id) : null;  // undefined for piece/mute/cut selections
    if (e.altKey && obj) moveItemTo(obj, obj.start + dir * frameStep() * (e.shiftKey ? 10 : 1));  // nudge the selected item
    else { pause(); seekOut(playOut(nowT()) + dir * (e.shiftKey ? 1 : frameStep())); }   // step along the timeline, across cuts
  }
  else if (k === "home") seekOut(0);
  else if (k === "end") seekOut(finalLength() - 0.04);
  else if (k === "escape") { Ed.sel = null; Ed.multi = []; renderTL(); updateTools(); }
  else if (k === "+" || k === "=") { $("#t-zoom").value = Math.min(16, Ed.zoom * 1.5); $("#t-zoom").oninput({ target: $("#t-zoom") }); }
  else if (k === "-") { $("#t-zoom").value = Math.max(0.3, Ed.zoom / 1.5); $("#t-zoom").oninput({ target: $("#t-zoom") }); }
});
