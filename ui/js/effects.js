"use strict";
/* Effects track: an effect laid over a stretch of the edit (time in clip seconds, like texts).
   Shaders and formulas come from app/effects.py; the export renders them with numpy on the joined picture.
   r runs 0..1 over the effect's stretch and the hidden "len" parameter is its length in seconds. */

const FX = { cat: null, byId: {}, canvas: null, G: null, shown: false };
FX.load = async () => {
  if (FX.cat) return FX.cat;
  try { const c = await api("effects"); c.effects.forEach((e) => { FX.byId[e.id] = e; TR.byId[e.id] = e; }); FX.cat = c; } catch { FX.cat = { effects: [] }; }
  return FX.cat;
};
FX.hide = () => { if (FX.canvas) FX.canvas.hidden = true; FX.shown = false; };
function fxCanvas() {
  if (!FX.canvas) { FX.canvas = h("canvas", { class: "gl-layer", "aria-hidden": "true" }); FX.canvas.hidden = true; (AN.canvas || TR.canvas || video).after(FX.canvas); FX.G = glCtx(FX.canvas); }
  return FX.canvas;
}
/* Draw the effects under the playhead over what's on screen (the video, or a transition/animation canvas). */
FX.update = (t) => {
  if (!Ed.active || !Ed.a || !FX.cat || !video.videoWidth) return FX.hide();
  const live = (Ed.effects || []).filter((e) => t >= e.start && t < e.end && FX.byId[e.effect] && !e.hidden);
  if (!live.length) return FX.hide();
  const c = fxCanvas();
  if (!FX.G) return;
  const r = frameRect(), vw = video.clientWidth || 1, vh = video.clientHeight || 1, fit = fitMode();
  const over = AN.shown && !AN.canvas.hidden ? AN.canvas : TR.canvas && !TR.canvas.hidden ? TR.canvas : null;
  const scale = Math.min((devicePixelRatio || 1) * Math.max(1, Ed.pz || 1), fit ? 2 : (video.videoWidth * (r.w / vw)) / r.w);
  const W = Math.max(2, Math.round(r.w * scale)), H = Math.max(2, Math.round(r.h * scale));
  if (c.width !== W) c.width = W;
  if (c.height !== H) c.height = H;
  Object.assign(c.style, { left: r.x + "px", top: r.y + "px", width: r.w + "px", height: r.h + "px", opacity: video.style.opacity, transform: "" });
  let src = over || (fit ? trCompose(1, video, W, H) : video);
  // transition/animation canvases already carry a mirrored part's flip; the plain video is flipped by sampling
  let crop = over ? [0, 0, 1, 1] : flipCrop(fit ? [0, 0, 1, 1] : [r.x / vw, r.y / vh, r.w / vw, r.h / vh], segAt(t)?.flip);
  const res = [W, H];
  live.forEach((e, i) => {  // several effects at once: each one draws over the previous result
    const params = { ...TR.defaults(e.effect), ...(e.params || {}), len: Math.max(0.1, e.end - e.start) };
    if (i > 0) { FX.tmp = FX.tmp || document.createElement("canvas"); FX.tmp.width = W; FX.tmp.height = H; FX.tmp.getContext("2d").drawImage(c, 0, 0); src = FX.tmp; crop = [0, 0, 1, 1]; }
    glDraw(FX.G, e.effect, params, src, src, (t - e.start) / (e.end - e.start), res, crop, crop, W, H);
  });
  c.hidden = false; FX.shown = true;
};
function addEffect(def) {
  const id = "e" + Date.now().toString(36), t = video.currentTime;
  edit(() => { Ed.effects.push({ id, effect: def.id, start: t, end: Math.min(Ed.D, t + 3), params: {} }); Ed.sel = { type: "fx", id }; });
  renderTL(); updateTools(); renderInspector("fx");
}
/* The Effects panel: the selected effect's settings, then every effect (click one to add it at the playhead). */
function renderEffectsPanel(field, seg) {
  if (!FX.cat) { FX.load().then(() => { if (Ed.tab === "fx") renderInspector(); }); return [h("div", { class: "hint" }, "Loading effects…")]; }
  const parts = [];
  const sel = Ed.sel?.type === "fx" ? Ed.effects.find((x) => x.id === Ed.sel.id) : null;
  if (sel && FX.byId[sel.effect]) {
    const def = FX.byId[sel.effect], prm = { ...TR.defaults(sel.effect), ...(sel.params || {}) };
    parts.push(h("b", {}, def.name), h("div", { class: "hint" }, def.description));
    for (const p of def.params) {
      if (p.id === "len") continue;
      if (p.kind === "range") {
        let before; const v = h("span", {}, fmtP(prm[p.id], p));
        parts.push(field(h("span", {}, p.name, " ", v), h("input", { type: "range", min: p.min, max: p.max, step: p.step, value: prm[p.id], "aria-label": p.name,
          onpointerdown: () => (before = Ed.snapshot()), oninput: (e) => { sel.params = { ...(sel.params || {}), [p.id]: +e.target.value }; v.textContent = fmtP(+e.target.value, p); FX.update(video.currentTime); COL.draw(); },
          onchange: () => edit(null, { before }) })));
      } else if (p.kind === "enum") {
        parts.push(field(p.name, h("div", { class: "seg" }, p.options.map(([k, l], i) => h("button", { class: prm[p.id] === i ? "on" : "", onclick: () => { edit(() => (sel.params = { ...(sel.params || {}), [p.id]: i })); renderInspector(); } }, l)))));
      } else if (p.kind === "color") {
        parts.push(field(p.name, h("input", { type: "color", value: prm[p.id], "aria-label": p.name, onchange: (e) => { edit(() => (sel.params = { ...(sel.params || {}), [p.id]: e.target.value })); renderInspector(); } })));
      }
    }
    parts.push(h("div", { class: "split-2" },
      h("button", { class: "btn small", onclick: () => { edit(() => { sel.start = Math.min(video.currentTime, sel.end - 0.2); }); renderTL(); renderInspector(); } }, `Start ${fmt(sel.start)}`),
      h("button", { class: "btn small", onclick: () => { edit(() => { sel.end = Math.max(video.currentTime, sel.start + 0.2); }); renderTL(); renderInspector(); } }, `End ${fmt(sel.end)}`)),
    h("button", { class: "btn danger", onclick: () => { deleteSel(); renderInspector(); } }, "Remove effect"),
    h("hr", { style: { border: 0, borderTop: "1px solid var(--line)", width: "100%" } }));
  } else parts.push(h("div", { class: "hint" }, "Click an effect to add it at the playhead for 3 seconds. Drag its block on the Effects lane to move it or change its length."));
  const fams = [...new Set(FX.cat.effects.map((e) => e.family))];
  for (const f of fams) parts.push(h("div", { class: "tr-fam" }, f), h("div", { class: "tr-grid" }, FX.cat.effects.filter((e) => e.family === f).map((e) => trTile({ ...e, duration: { default: 2 } }, sel?.effect === e.id, addEffect))));
  return parts;
}
