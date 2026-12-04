"use strict";
/* Clip animations: how a part comes in (In), goes out (Out) or moves the whole time (Combo).
   - The catalogue and shaders come from app/animations.py, written in the same formula language as the transitions;
     the export renders the same formulas with numpy, frame k of an n-frame animation at progress k/n.
   - piece.anim = { in: {id, dur, params}, out: {...} } or { combo: {id, params} }.
   - Timing follows anim_plan() in app/editor.py: an animation covers the part's frames that its transitions don't,
     and a transition on a cut takes the place of the In or Out animation at that cut. */

const AN = { cat: null, byId: {}, canvas: null, G: null, kind: "in", shown: false };

AN.load = async () => {
  if (AN.cat) return AN.cat;
  try {
    const c = await api("animations");
    c.animations.forEach((a) => { AN.byId[a.id] = a; TR.byId[a.id] = a; });  // TR's WebGL helpers find shaders by id
    AN.cat = c;
  } catch { AN.cat = { animations: [] }; }
  return AN.cat;
};
AN.params = (x) => ({ ...TR.defaults(x.id), ...(x.params || {}) });

/* Where each animation runs, in clip time: [{seg, kind, id, params, a, b}] (b - a = frames / fps * speed). */
function anRanges() {
  const segs = keptSegs(), fps = trFps(), plan = trPlan(), out = [];
  const half = {};
  for (const it of plan) if (!it.none) half[it.k] = it.half;
  segs.forEach((s, k) => {
    const an = s.anim;
    if (!an) return;
    const hIn = half[k - 1] || 0, hOut = half[k] || 0, sp = s.speed;
    const n = Math.floor(((s.b - s.a) / sp - hIn - hOut) * fps + 1e-6);
    if (n < 2) return;
    const start = s.a + hIn * sp, len = (f) => (f / fps) * sp;
    const push = (kind, x, f0, f) => out.push({ seg: s, k, kind, id: x.id, params: AN.params(x), a: start + len(f0), b: start + len(f0 + f) });
    if (an.combo && AN.byId[an.combo.id]) return push("combo", an.combo, 0, n);
    const hasIn = an.in && AN.byId[an.in.id] && !(k - 1 in half), hasOut = an.out && AN.byId[an.out.id] && !(k in half);
    const nIn = hasIn ? Math.min(Math.round(an.in.dur * fps), hasOut ? Math.floor(n / 2) : n) : 0;
    const nOut = hasOut ? Math.min(Math.round(an.out.dur * fps), n - nIn) : 0;
    if (nIn >= 2) push("in", an.in, 0, nIn);
    if (nOut >= 2) push("out", an.out, n - nOut, nOut);
  });
  return out;
}

/* Little bands on each part showing its animations (In at the start, Out at the end, Combo across it). The inner edge
   of an In or Out band drags to change that animation's length. */
function animTimeline() {
  if (!AN.cat) return [];
  const sel = Ed.sel?.type === "piece" ? Ed.sel.i : null;
  return anRanges().map((r) => {
    const l = xOf(r.a), w = Math.max(6, xOf(r.b) - l), name = AN.byId[r.id]?.name || "Animation";
    const label = r.kind === "in" ? "In" : r.kind === "out" ? "Out" : "Loop";
    return h("div", { class: `anim-ind ${r.kind}` + (sel === r.seg.p ? " on" : ""), "data-piece": r.seg.p, style: { left: l + "px", width: w + "px" },
      "data-tip": `${label}: ${name}${r.kind === "combo" ? "" : `, ${((r.b - r.a) / r.seg.speed).toFixed(1)}s — drag to change`}` },
      r.kind === "out" ? h("span", { class: "anim-grip", "data-anim-handle": `${r.seg.p}:out` }) : null,
      w > 26 ? h("span", { class: "anim-tag" }, label) : null,
      r.kind === "in" ? h("span", { class: "anim-grip", "data-anim-handle": `${r.seg.p}:in` }) : null);
  });
}
/* Drag the inner edge of an In/Out indicator to change its length. */
function dragAnim(e, pieceIndex, kind) {
  const p = Ed.pieces[pieceIndex], an = p?.anim?.[kind], def = an && AN.byId[an.id];
  if (!def) return;
  const r = anRanges().find((x) => x.seg.p === pieceIndex && x.kind === kind);
  if (!r) return;
  const anchor = kind === "in" ? r.a : r.b, sp = r.seg.speed, before = Ed.snapshot(), max = Math.min(def.duration.max, 5);
  Ed.sel = { type: "piece", i: pieceIndex }; Ed.multi = []; renderTL(); updateTools();
  drag(e, (ev) => {
    const d = Math.abs(tOf(canvasX(ev)) - anchor) / sp;
    an.dur = clamp(+(Math.round(d * 10) / 10).toFixed(1), def.duration.min, max);
    renderTL();
    if (Ed.tab === "part") renderInspector();
  }, (_, moved) => { if (moved) { edit(null, { before }); AN.preview(pieceIndex, kind); } });
}

function anCanvas() {
  if (!AN.canvas) {
    AN.canvas = h("canvas", { class: "gl-layer", "aria-hidden": "true" });
    AN.canvas.hidden = true;
    video.after(AN.canvas);
    AN.G = glCtx(AN.canvas);
  }
  return AN.canvas;
}
AN.hide = () => { if (AN.canvas) AN.canvas.hidden = true; AN.shown = false; };
/* Draw the main video through an animation's shader over the frame (fill or fit, like TR.draw). */
AN.draw = (id, params, prog, flip) => {
  const c = anCanvas();
  if (!AN.G || !video.videoWidth) return false;
  const r = frameRect(), vw = video.clientWidth || 1, vh = video.clientHeight || 1;
  Object.assign(c.style, { left: r.x + "px", top: r.y + "px", width: r.w + "px", height: r.h + "px", filter: video.style.filter, opacity: video.style.opacity });
  const fit = fitMode();
  const crop = fit ? [0, 0, 1, 1] : [r.x / vw, r.y / vh, r.w / vw, r.h / vh];
  const res = fit ? [r.w * 2, r.h * 2] : [video.videoWidth * crop[2], video.videoHeight * crop[3]];
  const scale = Math.min((devicePixelRatio || 1) * Math.max(1, Ed.pz || 1), res[0] / r.w);
  const W = Math.max(2, Math.round(r.w * scale)), H = Math.max(2, Math.round(r.h * scale));
  if (c.width !== W) c.width = W;
  if (c.height !== H) c.height = H;
  const src = fit ? trCompose(0, video, W, H) : video;
  const cr = flipCrop(crop, flip);
  let ok = false;
  try { ok = glDraw(AN.G, id, params, src, src, prog, res, cr, cr, W, H); } catch (e) { console.warn(e); }
  c.hidden = !ok; AN.shown = ok;
  return ok;
};
/* Called with every playhead update: draw the animation under the playhead, if any. */
AN.update = (t) => {
  if (!Ed.active || !Ed.a || !AN.cat || (TR.canvas && !TR.canvas.hidden)) return AN.hide();
  const hit = anRanges().find((x) => t >= x.a - 1e-4 && t < x.b);
  if (!hit) return AN.hide();
  AN.draw(hit.id, hit.params, (t - hit.a) / (hit.b - hit.a), hit.seg.flip);
};
AN.reset = () => AN.hide();

/* Play one part's animation once. */
AN.preview = (pieceIndex, kind) => {
  const r = anRanges().find((x) => x.seg.p === pieceIndex && x.kind === kind) || anRanges().find((x) => x.seg.p === pieceIndex);
  if (!r) return;
  pause();
  seek(Math.max(0, r.a - (kind === "in" || kind === "combo" ? 0 : 0.3)));
  TR.previewUntil = Math.min(r.b + (kind === "out" ? 0.05 : 0.4), Ed.D);
  play();
};

/* The Animation block of the Edit panel for a selected part. */
function renderAnimationPanel(field, i) {
  const piece = Ed.pieces[i];
  if (!piece || piece.off || !AN.cat) return [];
  const an = piece.anim || {};
  const kind = AN.kind, cur = an[kind];
  const set = (fn) => { edit(() => { piece.anim = JSON.parse(JSON.stringify(piece.anim || {})); fn(piece.anim); if (!Object.keys(piece.anim).length) delete piece.anim; }); renderInspector(); };
  const pick = (a) => {
    set((x) => {
      if (kind === "combo") { delete x.in; delete x.out; x.combo = { id: a.id }; }
      else { delete x.combo; x[kind] = { id: a.id, dur: x[kind]?.dur || a.duration.default }; }
    });
    setTimeout(() => AN.preview(i, kind), 50);
  };
  const tabs = h("div", { class: "seg" }, [["in", "In"], ["out", "Out"], ["combo", "Combo"]].map(([k, l]) =>
    h("button", { class: AN.kind === k ? "on" : "", onclick: () => { AN.kind = k; renderInspector(); } }, l, an[k] ? h("i", { class: "dot-on", "aria-label": "set" }) : null)));
  const parts = [h("b", {}, "Animation"), tabs];
  const near = trPlan().find((it) => !it.none && ((kind === "in" && keptSegs()[it.k + 1]?.p === i) || (kind === "out" && it.p === i)));
  if (near && cur) parts.push(h("div", { class: "hint warn" }, `The transition on this cut plays instead of the ${kind === "in" ? "In" : "Out"} animation.`));
  if (cur && AN.byId[cur.id]) {
    const def = AN.byId[cur.id];
    if (kind !== "combo") {
      let before;
      const v = h("span", {}, `${(+cur.dur).toFixed(1)}s`);
      parts.push(field(h("span", {}, `${def.name}, length `, v), h("input", { type: "range", min: def.duration.min, max: Math.min(def.duration.max, 5), step: 0.1, value: cur.dur, "aria-label": "Animation length",
        onpointerdown: () => (before = Ed.snapshot()), oninput: (e) => { cur.dur = +e.target.value; v.textContent = `${cur.dur.toFixed(1)}s`; }, onchange: () => { edit(null, { before }); AN.preview(i, kind); } })));
    } else parts.push(h("div", { class: "hint" }, `${def.name}: ${def.description} It runs for the whole part.`));
    parts.push(h("div", { class: "split-2" }, h("button", { class: "btn small", onclick: () => AN.preview(i, kind) }, ic("play"), "Preview"),
      h("button", { class: "btn small danger", onclick: () => set((x) => delete x[kind]) }, "Remove")));
  }
  const list = AN.cat.animations.filter((a) => a.kind === kind);
  const fams = [...new Set(list.map((a) => a.family))];
  for (const f of fams) parts.push(h("div", { class: "tr-fam" }, f), h("div", { class: "tr-grid" }, list.filter((a) => a.family === f).map((a) => trTile(a, cur?.id === a.id, pick))));
  return parts;
}
