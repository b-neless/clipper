"use strict";
/* Text animations (In, Out, Loop). The table and formulas match app/textanim.py exactly; the export draws each frame
   with Pillow the way this file transforms the text (or each letter) in the preview.
   text.anim = { in: {id, dur}, out: {id, dur} } or { loop: {id, speed} }. */

const TA = { list: null, byId: {}, kind: "in" };
TA.load = async () => {
  if (TA.list) return TA.list;
  try { TA.list = (await api("text_animations")).animations; } catch { TA.list = []; }
  TA.list.forEach((a) => (TA.byId[a.id] = a));
  return TA.list;
};
const TA_EASE = {
  linear: (x) => x, out: (x) => 1 - (1 - x) ** 3, in: (x) => x ** 3,
  smooth: (x) => (x < 0.5 ? 4 * x ** 3 : 1 - (2 - 2 * x) ** 3 / 2),
  back: (x) => 1 + 2.70158 * (x - 1) ** 3 + 1.70158 * (x - 1) ** 2, step: (x) => (x > 0 ? 1 : 0),
};
const taHash = (x) => { const s = Math.sin(x * 12.9898) * 43758.5453; return s - Math.floor(s); };
const TA_NEUTRAL = { alpha: 1, dx: 0, dy: 0, scale: 1, sx: 1, sy: 1, rot: 0, blur: 0, wipe: 1 };

/* Same as textanim.state(): letter i of n (or the whole text), progress p for In/Out, seconds t for loops. */
function taState(id, p, i = 0, n = 1, t = 0, speed = 1.5) {
  const a = TA.byId[id], out = { ...TA_NEUTRAL };
  if (!a) return out;
  if (a.kind === "loop") {
    const ph = t * speed * 2 * Math.PI + (a.per === "letter" ? i * 0.55 : 0), step = Math.floor(t * speed * 8);
    for (const [k, [base, amp, kind]] of Object.entries(a.props)) {
      if (kind === "sin") out[k] = base + amp * Math.sin(ph);
      else if (kind === "abs") out[k] = base + amp * Math.abs(Math.sin(ph));
      else if (kind === "lin") out[k] = base + (amp * ph) / (2 * Math.PI);
      else if (k === "alpha") out[k] = taHash(step) > 0.3 ? 1 : 1 - amp;
      else out[k] = base + amp * (taHash(step + (kind === "hash2" ? 31 : 0) + i * 7) - 0.5) * 2;
    }
    return out;
  }
  let q = a.kind === "in" ? p : 1 - p;
  const st = a.stagger;
  if (a.per === "letter" && n > 1) q = st < 1 ? clamp(q * (1 + st) - (st * i) / (n - 1), 0, 1) : clamp(q * n - i, 0, 1);
  else q = clamp(q, 0, 1);
  const e = TA_EASE[a.ease](q);
  for (const [k, [v0, v1]] of Object.entries(a.props)) out[k] = v0 + (v1 - v0) * e;
  out.alpha = clamp(out.alpha, 0, 1);
  return out;
}
/* Which animation runs at clip time t for a text, and where in it: same windows as the export. */
function taAt(x, t) {
  const an = x.anim;
  if (!an || t < x.start || t >= x.end) return null;
  const len = x.end - x.start;
  if (an.loop && TA.byId[an.loop.id]) return { id: an.loop.id, p: 0, t: t - x.start, speed: an.loop.speed || TA.byId[an.loop.id].speed.default };
  const din = an.in && TA.byId[an.in.id] ? Math.min(an.in.dur, an.out ? len / 2 : len) : 0;
  const dout = an.out && TA.byId[an.out.id] ? Math.min(an.out.dur, len - din) : 0;
  if (din && t < x.start + din) return { id: an.in.id, p: (t - x.start) / din, t: 0 };
  if (dout && t >= x.end - dout) return { id: an.out.id, p: (t - (x.end - dout)) / dout, t: 0 };
  return null;
}
const taTransform = (s, base) => `${base} translate(${s.dx}em, ${s.dy}em) rotate(${s.rot}deg) scale(${s.scale * s.sx}, ${s.scale * s.sy})`;
/* Apply the current animation state to every visible animated text (called after the text layer is built). */
function animateTexts(t) {
  if (!TA.list) return;
  for (const x of Ed.texts) {
    if (!x.anim || x.x == null || Ed.textEditing === x.id) continue;
    const el = $(`#ed-text-layer [data-id="${x.id}"]`);
    if (!el) continue;
    const at = taAt(x, t), a = at && TA.byId[at.id], base = `translate(-50%, -50%) rotate(${kfAt(x, t).rot || 0}deg)`;
    const size = parseFloat(el.style.fontSize) || 16;
    const span = el.querySelector("span");
    if (a?.per === "letter") {
      if (!span.dataset.split) { put(span, [...x.text].map((ch) => (ch === "\n" ? h("br") : h("i", { class: "ltr", "data-t": ch }, ch)))); span.dataset.split = "1"; el.classList.add("split"); }
      const letters = [...span.querySelectorAll(".ltr")];
      const n = [...x.text].filter((c) => c !== "\n").length;
      letters.forEach((lt, i) => {
        const s = taState(at.id, at.p, i, n, at.t, at.speed);
        Object.assign(lt.style, { transform: taTransform(s, ""), opacity: s.alpha, filter: s.blur > 0.001 ? `blur(${(s.blur * size).toFixed(2)}px)` : "" });
      });
      Object.assign(el.style, { transform: base, opacity: kfAt(x, t).opacity ?? 1, filter: tsFilter(x, size), clipPath: "" });
    } else {
      if (span.dataset.split) { span.textContent = x.text; delete span.dataset.split; el.classList.remove("split"); }
      const s = at ? taState(at.id, at.p, 0, 1, at.t, at.speed) : TA_NEUTRAL;
      Object.assign(el.style, { transform: taTransform(s, base), opacity: s.alpha * (kfAt(x, t).opacity ?? 1), filter: [tsFilter(x, size), s.blur > 0.001 ? `blur(${(s.blur * size).toFixed(2)}px)` : ""].join(" ").trim(),
        clipPath: s.wipe < 0.999 ? `inset(0 ${((1 - s.wipe) * 100).toFixed(2)}% 0 0)` : "" });
    }
  }
}
/* Images and GIFs: the same whole-picture animations; one motion unit is the shown height / 1.12. */
function animateOverlays(t) {
  if (!TA.list) return;
  for (const o of Ed.overlays) {
    if (!o.anim) continue;
    const el = $(`#ed-ov-layer [data-id="${o.id}"]`);
    if (!el) continue;
    const at = taAt(o, t), s = at && TA.byId[at.id]?.per !== "letter" ? taState(at.id, at.p, 0, 1, at.t, at.speed) : TA_NEUTRAL;
    const unit = (el.offsetHeight || 40) / 1.12, base = `translate(-50%, -50%) rotate(${kfAt(o, t).rot || 0}deg)`;
    Object.assign(el.style, { transform: `${base} translate(${s.dx * unit}px, ${s.dy * unit}px) rotate(${s.rot}deg) scale(${s.scale * s.sx}, ${s.scale * s.sy})`,
      opacity: s.alpha * (kfAt(o, t).opacity ?? 1), filter: s.blur > 0.001 ? `blur(${(s.blur * unit).toFixed(2)}px)` : "", clipPath: s.wipe < 0.999 ? `inset(0 ${((1 - s.wipe) * 100).toFixed(2)}% 0 0)` : "" });
  }
}
/* Play a text's animation window once. */
function taPreview(x, kind) {
  const len = x.end - x.start, an = x.anim || {};
  const din = an.in ? Math.min(an.in.dur, an.out ? len / 2 : len) : 0, dout = an.out ? Math.min(an.out.dur, len - din) : 0;
  const [a, b] = kind === "out" ? [x.end - dout - 0.3, x.end] : kind === "loop" ? [x.start, Math.min(x.end, x.start + 3)] : [x.start, x.start + din + 0.4];
  pause(); seek(Math.max(0, a)); TR.previewUntil = Math.min(b, Ed.D); play();
}
/* The Animation block of the Text panel. */
function renderTextAnimPanel(field, x, image = false) {
  if (!TA.list) { TA.load().then(() => renderInspector()); return [h("div", { class: "hint" }, "Loading animations…")]; }
  const an = x.anim || {}, kind = TA.kind, cur = an[kind];
  const set = (fn) => { edit(() => { if (!image && x.x == null) makeFree(x); x.anim = JSON.parse(JSON.stringify(x.anim || {})); fn(x.anim); if (!Object.keys(x.anim).length) delete x.anim; }); $("#ed-text-layer").dataset.k = ""; $("#ed-ov-layer").dataset.k = ""; renderTextLayer(video.currentTime); renderOverlayLayer(video.currentTime); renderInspector(); };
  const pick = (a) => { set((m) => { if (kind === "loop") { delete m.in; delete m.out; m.loop = { id: a.id, speed: m.loop?.speed || a.speed.default }; } else { delete m.loop; m[kind] = { id: a.id, dur: m[kind]?.dur || a.duration.default }; } }); setTimeout(() => taPreview(x, kind), 50); };
  const parts = [h("b", {}, "Animation"), h("div", { class: "seg" }, [["in", "In"], ["out", "Out"], ["loop", "Loop"]].map(([k, l]) =>
    h("button", { class: kind === k ? "on" : "", onclick: () => { TA.kind = k; renderInspector(); } }, l, an[k] ? h("i", { class: "dot-on", "aria-label": "set" }) : null)))];
  if (cur && TA.byId[cur.id]) {
    const def = TA.byId[cur.id], key = kind === "loop" ? "speed" : "dur", lim = kind === "loop" ? def.speed : def.duration;
    let before;
    const v = h("span", {}, kind === "loop" ? `${(+cur.speed).toFixed(1)} per second` : `${(+cur.dur).toFixed(1)}s`);
    parts.push(field(h("span", {}, `${def.name}, ${kind === "loop" ? "speed" : "length"} `, v), h("input", { type: "range", min: lim.min, max: Math.min(lim.max, 5), step: 0.1, value: cur[key], "aria-label": "Animation " + key,
      onpointerdown: () => (before = Ed.snapshot()), oninput: (e) => { cur[key] = +e.target.value; v.textContent = kind === "loop" ? `${cur.speed.toFixed(1)} per second` : `${cur.dur.toFixed(1)}s`; }, onchange: () => { edit(null, { before }); taPreview(x, kind); } })),
      h("div", { class: "split-2" }, h("button", { class: "btn small", onclick: () => taPreview(x, kind) }, ic("play"), "Preview"),
        h("button", { class: "btn small danger", onclick: () => set((m) => delete m[kind]) }, "Remove")));
  }
  parts.push(h("div", { class: "ta-grid" }, TA.list.filter((a) => a.kind === kind && !(image && a.per === "letter")).map((a) =>
    h("button", { class: "pick simple ta-pick" + (cur?.id === a.id ? " on" : ""), "data-ta": a.id, onclick: () => pick(a) }, a.name))));
  return parts;
}
