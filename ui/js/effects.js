"use strict";
/* Effects track: an effect laid over a stretch of the edit (time in clip seconds, like texts).
   Shaders and formulas come from app/effects.py; the export renders them with numpy on the joined picture.
   r runs 0..1 over the effect's stretch and the hidden "len" parameter is its length in seconds. */

const FX = { cat: null, byId: {}, canvas: null, G: null, shown: false };
/* The effect's parameters at time t, with any keyframes (e.pk = [{t, params}]) eased linearly over its stretch. */
function fxParamsAt(e, t) {
  const base = { ...TR.defaults(e.effect), ...(e.params || {}) };
  const pk = e.pk;
  if (!pk || !pk.length) return base;
  const span = Math.max(1e-6, e.end - e.start), prog = (t - e.start) / span;
  const pts = pk.map((k) => ({ p: Math.min(1, Math.max(0, (k.t - e.start) / span)), params: k.params })).sort((a, b) => a.p - b.p);
  let kp = pts[0].params;
  if (prog >= pts[pts.length - 1].p) kp = pts[pts.length - 1].params;
  else if (prog > pts[0].p) {
    for (let i = 0; i < pts.length - 1; i++) {
      const a = pts[i], b = pts[i + 1];
      if (prog >= a.p && prog <= b.p) {
        const f = b.p > a.p ? (prog - a.p) / (b.p - a.p) : 0; kp = {};
        new Set([...Object.keys(a.params), ...Object.keys(b.params)]).forEach((key) => {
          const va = a.params[key], vb = b.params[key];
          kp[key] = typeof va === "number" && typeof vb === "number" ? va + (vb - va) * f : (va !== undefined ? va : vb);
        });
        break;
      }
    }
  }
  return { ...base, ...kp };
}
const fxNearestKf = (e, t) => (e.pk || []).find((k) => Math.abs(k.t - t) < 0.06);
function fxEnsureKf(e, t) {  // the keyframe at t, created from the current look if there isn't one
  let k = fxNearestKf(e, t);
  if (!k) { k = { t: +t.toFixed(3), params: { ...fxParamsAt(e, t) } }; delete k.params.len; (e.pk = e.pk || []).push(k); e.pk.sort((a, b) => a.t - b.t); }
  return k;
}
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
    const params = { ...fxParamsAt(e, t), len: Math.max(0.1, e.end - e.start) };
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
    const def = FX.byId[sel.effect], keyed = !!(sel.pk && sel.pk.length), now = video.currentTime;
    const prm = keyed ? { ...TR.defaults(sel.effect), ...fxParamsAt(sel, now) } : { ...TR.defaults(sel.effect), ...(sel.params || {}) };
    parts.push(h("b", {}, def.name), h("div", { class: "hint" }, def.description));
    parts.push(h("div", { class: "split-2" },
      h("button", { class: "btn small" + (fxNearestKf(sel, now) ? " primary" : ""), onclick: () => { edit(() => fxEnsureKf(sel, now)); renderTL(); renderInspector(); toast("Keyframe added", "Move the playhead and change a setting to animate it.", { kind: "info", ms: 2200 }); } }, ic("sparkle"), keyed ? "Add keyframe here" : "Animate (add keyframe)"),
      keyed ? h("button", { class: "btn small ghost", onclick: () => { edit(() => { delete sel.pk; }); renderTL(); renderInspector(); } }, "Clear keyframes") : null));
    if (keyed) parts.push(h("div", { class: "hint" }, `${sel.pk.length} keyframe${sel.pk.length > 1 ? "s" : ""}. Changing a setting adds or updates the one at the playhead; drag the diamonds on the Effects lane.`));
    for (const p of def.params) {
      if (p.id === "len") continue;
      if (p.kind === "range") {
        let before; const v = h("span", {}, fmtP(prm[p.id], p));
        parts.push(field(h("span", {}, p.name, " ", v), h("input", { type: "range", min: p.min, max: p.max, step: p.step, value: prm[p.id], "aria-label": p.name,
          onpointerdown: () => (before = Ed.snapshot()),
          oninput: (e) => { const val = +e.target.value; if (keyed) { fxEnsureKf(sel, video.currentTime).params[p.id] = val; } else { sel.params = { ...(sel.params || {}), [p.id]: val }; } v.textContent = fmtP(val, p); FX.update(video.currentTime); COL.draw(); },
          onchange: () => edit(null, { before }) })));
      } else if (p.kind === "enum") {
        parts.push(field(p.name, h("div", { class: "seg" }, p.options.map(([k, l], i) => h("button", { class: prm[p.id] === i ? "on" : "", onclick: () => { edit(() => { if (keyed) fxEnsureKf(sel, now).params[p.id] = i; else sel.params = { ...(sel.params || {}), [p.id]: i }; }); renderInspector(); } }, l)))));
      } else if (p.kind === "color") {
        parts.push(field(p.name, h("input", { type: "color", value: prm[p.id], "aria-label": p.name, onchange: (e) => { edit(() => { if (keyed) fxEnsureKf(sel, now).params[p.id] = e.target.value; else sel.params = { ...(sel.params || {}), [p.id]: e.target.value }; }); renderInspector(); } })));
      }
    }
    parts.push(h("div", { class: "split-2" },
      h("button", { class: "btn small", onclick: () => { edit(() => { sel.start = Math.min(video.currentTime, sel.end - 0.2); }); renderTL(); renderInspector(); } }, `Start ${fmt(sel.start)}`),
      h("button", { class: "btn small", onclick: () => { edit(() => { sel.end = Math.max(video.currentTime, sel.start + 0.2); }); renderTL(); renderInspector(); } }, `End ${fmt(sel.end)}`)),
    h("div", { class: "split-2" },
      h("button", { class: "btn small ghost", onclick: () => saveFxPreset(sel) }, ic("sparkle"), "Save as preset"),
      h("button", { class: "btn danger", onclick: () => { deleteSel(); renderInspector(); } }, "Remove effect")),
    h("hr", { style: { border: 0, borderTop: "1px solid var(--line)", width: "100%" } }));
    const fxp = (ui().fx_presets || []).filter((x) => x.effect === sel.effect);
    if (fxp.length) parts.push(h("b", {}, "My presets"), h("div", { class: "rows" }, fxp.map((pr) => h("div", { class: "pick simple", style: { display: "flex", justifyContent: "space-between", alignItems: "center" } },
      h("button", { class: "btn small ghost", style: { flex: 1, justifyContent: "flex-start" }, onclick: () => { edit(() => { sel.params = { ...(pr.params || {}) }; if (pr.pk) sel.pk = JSON.parse(JSON.stringify(pr.pk)); else delete sel.pk; }); FX.update(video.currentTime); renderTL(); renderInspector(); } }, pr.name),
      h("button", { class: "icon-btn", "aria-label": "Delete preset", html: icon("trash"), onclick: () => deleteFxPreset(pr.name) })))));
  } else parts.push(h("div", { class: "hint" }, "Click an effect to add it at the playhead for 3 seconds. Drag its block on the Effects lane to move it or change its length."));
  const fams = [...new Set(FX.cat.effects.map((e) => e.family))];
  for (const f of fams) parts.push(h("div", { class: "tr-fam" }, f), h("div", { class: "tr-grid" }, FX.cat.effects.filter((e) => e.family === f).map((e) => trTile({ ...e, duration: { default: 2 } }, sel?.effect === e.id, addEffect))));
  return parts;
}

async function saveFxPreset(sel) {
  const name = (await promptBox("Save effect preset", "", "Save", "Saves this effect's settings (and any keyframes) to reuse on the same effect."))?.trim();
  if (!name) return;
  const list = (ui().fx_presets || []).filter((x) => !(x.name === name && x.effect === sel.effect))
    .concat([{ name, effect: sel.effect, params: { ...(sel.params || {}) }, pk: sel.pk ? JSON.parse(JSON.stringify(sel.pk)) : null }]);
  if (await saveSettings({ ui: { fx_presets: list } })) { toast(`Saved preset ${name}`); renderInspector(); }
}
async function deleteFxPreset(name) {
  await saveSettings({ ui: { fx_presets: (ui().fx_presets || []).filter((x) => x.name !== name) } });
  renderInspector();
}
