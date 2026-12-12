"use strict";
/* Direct manipulation on the preview. Click text or an image on the video to select it, drag it to move it (it snaps to
   the frame's centre lines, hold Alt to move freely), drag a corner to scale it about its middle, drag the round handle
   to rotate it (snaps to 0/90/180/270; Shift for 15° steps), use the × to delete it, double-click text to type in place.
   Positions are fractions of the frame (centre of the item), so the export draws it in the same place at any size. */

const TEXT_SLOTS = { top: 0.12, center: 0.5, bottom: 0.86 };
const SNAP_PX = 7;

/* Font size in preview pixels. Texts made before move/scale/rotate existed keep their old layout until first moved. */
function textPx(x, r) {
  let size = Math.min(r.w, r.h) * x.size / 100;
  if (x.x == null) {
    const longest = Math.max(...x.text.split("\n").map((l) => l.length), 1);
    return Math.min(size, (0.92 * r.w) / (0.58 * longest));
  }
  return size * (x.scale || 1);
}
const textStyle = (x, size) => ({ fontSize: size + "px", fontFamily: FONT_CSS[x.font] || FONT_CSS.bold, color: x.color || "#fff",
  paintOrder: "stroke fill", lineHeight: (+x.lh || 1.12).toString(), letterSpacing: (((+x.tracking || 0) * size).toFixed(2)) + "px",
  textTransform: { upper: "uppercase", lower: "lowercase", title: "capitalize" }[x.case] || "none", ...tsCss(x, size) });
/* A bubble (one rounded shape around the whole text) as inline-block styles on the <span>. */
function bubbleStyle(x, size) {
  const b = x.bubble;
  if (!b) return null;
  const n = parseInt(String(b.color || "#000000").slice(1), 16);
  return { display: "inline-block", background: `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${b.opacity ?? 0.55})`,
    padding: `${((b.pad ?? 0.3) * 0.5).toFixed(3)}em ${(b.pad ?? 0.3).toFixed(3)}em`, borderRadius: `${((b.radius ?? 0.2)).toFixed(3)}em`,
    "-webkit-box-decoration-break": "clone", "box-decoration-break": "clone" };
}

function renderTextLayer(t) {
  const layer = $("#ed-text-layer");
  if (!Ed.active || !Ed.a) return put(layer);
  if (Ed.textEditing) return;
  const r = frameRect();
  Object.assign(layer.style, { left: r.x + "px", width: r.w + "px", top: r.y + "px", height: r.h + "px" });
  const caps = (Ed.captions || []).filter((c) => t >= c.start && t < c.end && String(c.text || "").trim()).map(capText);
  const vis = [...Ed.texts.filter((x) => t >= x.start && t < x.end && x.text.trim() && !x.hidden), ...caps];
  const Z = computeOvZ();
  const zOf = (x) => Z.get(x.caption ? x.id : x) || 1;
  const effs = vis.map((x) => kfAt(x, t));
  const key = JSON.stringify([r.w, r.h, effs, vis.map(zOf)]);
  if (layer.dataset.k !== key) {
    layer.dataset.k = key;
    put(layer, vis.map((x0, vi) => {
      const x = effs[vi];
      const size = textPx(x, r);
      const pos = x.x != null ? { left: x.x * 100 + "%", top: x.y * 100 + "%", transform: `translate(-50%, -50%) rotate(${x.rot || 0}deg)` }
        : x.pos === "top" ? { left: "4%", right: "4%", top: "7%" } : x.pos === "center" ? { left: "4%", right: "4%", top: "50%", transform: "translateY(-50%)" }
          : { left: "4%", right: "4%", bottom: "12%" };
      const el = h("div", { class: ((x.background && !x.bubble) ? "boxed " : "") + (x.x != null ? "free" : "") + (x.style?.fill2 ? " grad" : "") + (x.style?.o2 ? " o2" : "") + (x.caption ? " caption" : ""),
        "data-id": x.id, "data-t": x.text, style: { ...pos, ...textStyle(x, size), opacity: x.opacity ?? 1, zIndex: zOf(x0) } }, h("span", { style: bubbleStyle(x, size) }, x.text));
      if (!x0.caption) {
        el.addEventListener("mousedown", (e) => startMove(e, "text", x0));
        el.addEventListener("dblclick", (e) => { e.preventDefault(); beginTextEdit(x0); });
        el.addEventListener("contextmenu", (e) => { e.preventDefault(); e.stopPropagation(); pickFor({ type: "text", id: x0.id }); blockMenu(e.clientX, e.clientY, "text", x0); });
      }
      return el;
    }));
  }
  animateTexts(t);
  renderGizmo();
}

function renderOverlayLayer(t) {
  const layer = $("#ed-ov-layer");
  if (!Ed.active || !Ed.a) return put(layer);
  const r = frameRect();
  Object.assign(layer.style, { left: r.x + "px", width: r.w + "px", top: r.y + "px", height: r.h + "px" });
  const vis = Ed.overlays.filter((o) => t >= o.start && t < o.end && !o.hidden);
  const Z = computeOvZ();
  const effs = vis.map((o) => kfAt(o, t));
  const key = JSON.stringify([r.w, r.h, effs, vis.map((v) => Z.get(v) || 1)]);
  if (layer.dataset.k !== key) {
    layer.dataset.k = key;
    put(layer, vis.map((o0, vi) => {
      const o = effs[vi];
      const img = h("img", { src: `${BASE}asset/${o.asset}`, alt: "", draggable: "false", "data-id": o.id,
        style: { left: o.x * 100 + "%", top: o.y * 100 + "%", width: o.w * r.w + "px", transform: `translate(-50%, -50%) rotate(${o.rot || 0}deg) scale(${(o.flip || "").includes("h") ? -1 : 1}, ${(o.flip || "").includes("v") ? -1 : 1})`, opacity: o.opacity ?? 1, zIndex: Z.get(o0) || 1 } });
      img.addEventListener("mousedown", (e) => startMove(e, "img", o0));
      img.addEventListener("load", renderGizmo);
      img.addEventListener("contextmenu", (e) => { e.preventDefault(); e.stopPropagation(); pickFor({ type: "img", id: o0.id }); blockMenu(e.clientX, e.clientY, "img", o0); });
      return img;
    }));
  }
  animateOverlays(t);
  renderGizmo();
}

/* ---------------------------------------------------------------- the selection box */
function gizmoTarget() {
  const s = Ed.sel;
  if (!s || (s.type !== "text" && s.type !== "img") || (Ed.multi || []).length) return null;
  const item = findItem(s.type, s.id);
  const el = item && $(`${s.type === "text" ? "#ed-text-layer" : "#ed-ov-layer"} [data-id="${s.id}"]`);
  return el ? { kind: s.type, item, el } : null;
}
function renderGizmo() {
  const g = $("#ed-gizmo");
  if (!g) return;
  const r = frameRect(), tg = Ed.active && Ed.a ? gizmoTarget() : null;
  Object.assign(g.style, { left: r.x + "px", width: r.w + "px", top: r.y + "px", height: r.h + "px", "--gz": 1 / (Ed.pz || 1) });
  const box = $("#gz-box");
  box.hidden = !tg || Ed.textEditing;
  if (box.hidden) return;
  const { el } = tg, item = kfAt(tg.item, video.currentTime), free = tg.kind === "img" || item.x != null;
  const cx = free ? item.x * r.w : el.offsetLeft + el.offsetWidth / 2, cy = free ? item.y * r.h : el.offsetTop + el.offsetHeight / 2;
  // a legacy text's box spans the frame; frame its words instead
  const span = el.querySelector("span"), bw = free ? el.offsetWidth : span?.offsetWidth || el.offsetWidth, bh = free ? el.offsetHeight : span?.offsetHeight || el.offsetHeight;
  Object.assign(box.style, { left: cx + "px", top: cy + "px", width: bw + "px", height: bh + "px", transform: `translate(-50%, -50%) rotate(${item.rot || 0}deg)` });
}
function gzRect() { return $("#ed-gizmo").getBoundingClientRect(); }
function centreOnScreen(item) { const R = gzRect(); return [R.left + item.x * R.width, R.top + item.y * R.height]; }
function badge(text, item) {
  const b = $("#gz-badge"), r = frameRect();
  if (text == null) { b.hidden = true; return; }
  const el = gizmoTarget()?.el, half = el ? Math.hypot(el.offsetWidth, el.offsetHeight) / 2 : 40;
  Object.assign(b.style, { left: item.x * r.w + "px", top: Math.max(14, item.y * r.h - half - 18) + "px" });
  b.textContent = text; b.hidden = false;
}
function guides(v, hz) { $("#gz-gv").hidden = !v; $("#gz-gh").hidden = !hz; }

function selectOnPreview(kind, item) {
  const same = Ed.sel?.type === kind && Ed.sel.id === item.id && !(Ed.multi || []).length;
  Ed.sel = { type: kind, id: item.id }; Ed.multi = [];
  if (!same) { renderTL(); updateTools(); renderInspector(kind === "text" ? "text" : "part"); }
  renderGizmo();
}

/* An old-style text (top/middle/bottom slot) becomes a free one at the same place and size when it's first moved. */
function makeFree(x) {
  if (x.x != null) return;
  const r = frameRect(), el = $(`#ed-text-layer [data-id="${x.id}"]`), span = el?.querySelector("span");
  const px = textPx(x, r), full = Math.min(r.w, r.h) * x.size / 100;
  if (span) { x.x = (el.offsetLeft + span.offsetLeft + span.offsetWidth / 2) / r.w; x.y = (el.offsetTop + span.offsetTop + span.offsetHeight / 2) / r.h; }
  else { x.x = 0.5; x.y = TEXT_SLOTS[x.pos] ?? TEXT_SLOTS.bottom; }
  x.scale = full ? px / full : 1; x.rot = 0;
}
function refresh() { renderTextLayer(video.currentTime); renderOverlayLayer(video.currentTime); }
/* A keyframed item is dragged from where it's shown; letting go writes a keyframe at the playhead. */
function kfBegin(item) {
  if (!item.keys?.length) return;
  const e = kfAt(item, video.currentTime), k = kfSize(item);
  item.x = e.x; item.y = e.y; item[k] = e[k]; item.rot = e.rot; item.opacity = e.opacity; Ed.kfDrag = item.id;
}
function kfEnd(item) { if (Ed.kfDrag === item.id) { Ed.kfDrag = null; kfUpsert(item); } }
/* Change a property from the panel: on a keyframed item, start from what's shown and set a keyframe at the playhead. */
function kfSet(item, change) {
  if (!item.keys?.length) return change();
  const e = kfAt(item, video.currentTime), k = kfSize(item);
  Object.assign(item, { x: e.x, y: e.y, [k]: e[k], rot: e.rot, opacity: e.opacity });
  change(); kfUpsert(item);
}

function startMove(e, kind, item) {
  if (e.button !== 0 || Ed.textEditing === item.id) return;
  e.preventDefault(); e.stopPropagation();
  if (Ed.playing) pause();
  selectOnPreview(kind, item);
  if (e.detail > 1) return;
  const before = Ed.snapshot(), sx = e.clientX, sy = e.clientY;
  let x0, y0, moved = false;
  const move = (ev) => {
    if (!moved) {
      if (Math.hypot(ev.clientX - sx, ev.clientY - sy) < 3) return;
      moved = true;
      if (kind === "text") makeFree(item);
      kfBegin(item);
      x0 = item.x; y0 = item.y;
    }
    const R = gzRect();
    let nx = x0 + (ev.clientX - sx) / R.width, ny = y0 + (ev.clientY - sy) / R.height;
    const snapX = !ev.altKey && Math.abs(nx - 0.5) * R.width < SNAP_PX, snapY = !ev.altKey && Math.abs(ny - 0.5) * R.height < SNAP_PX;
    if (snapX) nx = 0.5;
    if (snapY) ny = 0.5;
    item.x = clamp(nx, -0.5, 1.5); item.y = clamp(ny, -0.5, 1.5);
    guides(snapX, snapY); refresh();
  };
  const up = () => { removeEventListener("mousemove", move); removeEventListener("mouseup", up); guides(false, false); if (moved) { kfEnd(item); edit(null, { before }); refresh(); renderTL(); renderInspector(); } };
  addEventListener("mousemove", move); addEventListener("mouseup", up);
}

function startScale(e) {
  const tg = gizmoTarget();
  if (!tg) return;
  e.preventDefault(); e.stopPropagation();
  const { kind, item } = tg, before = Ed.snapshot();
  if (kind === "text") makeFree(item);
  kfBegin(item);
  const [cx, cy] = centreOnScreen(item), d0 = Math.max(4, Math.hypot(e.clientX - cx, e.clientY - cy));
  const s0 = kind === "text" ? item.scale || 1 : item.w;
  const move = (ev) => {
    const f = Math.hypot(ev.clientX - cx, ev.clientY - cy) / d0;
    if (kind === "text") { item.scale = +clamp(s0 * f, 0.1, 12).toFixed(3); badge(`${Math.round(item.scale * 100)}%`, item); }
    else { item.w = +clamp(s0 * f, 0.02, 4).toFixed(4); badge(`${Math.round(item.w * 100)}%`, item); }
    refresh();
  };
  const up = () => { removeEventListener("mousemove", move); removeEventListener("mouseup", up); badge(null); kfEnd(item); edit(null, { before }); refresh(); renderTL(); renderInspector(); };
  addEventListener("mousemove", move); addEventListener("mouseup", up);
}

const normDeg = (a) => { a = ((a + 180) % 360 + 360) % 360 - 180; return a === -180 ? 180 : a; };
function snapAngle(a, ev) {
  if (ev.altKey) return a;
  if (ev.shiftKey) return Math.round(a / 15) * 15;
  const q = Math.round(a / 90) * 90;
  return Math.abs(a - q) < 4 ? q : a;
}
function startRotate(e) {
  const tg = gizmoTarget();
  if (!tg) return;
  e.preventDefault(); e.stopPropagation();
  const { kind, item } = tg, before = Ed.snapshot();
  if (kind === "text") makeFree(item);
  kfBegin(item);
  const [cx, cy] = centreOnScreen(item), a0 = Math.atan2(e.clientY - cy, e.clientX - cx) * 180 / Math.PI, r0 = item.rot || 0;
  const move = (ev) => {
    const a = Math.atan2(ev.clientY - cy, ev.clientX - cx) * 180 / Math.PI;
    item.rot = +normDeg(snapAngle(normDeg(r0 + a - a0), ev)).toFixed(2);
    badge(`${item.rot.toFixed(1)}°`, item); refresh();
  };
  const up = () => { removeEventListener("mousemove", move); removeEventListener("mouseup", up); badge(null); kfEnd(item); edit(null, { before }); refresh(); renderTL(); renderInspector(); };
  addEventListener("mousemove", move); addEventListener("mouseup", up);
}

/* Double-click text: type straight onto the video. Enter adds a line; Esc or clicking away finishes. */
function beginTextEdit(x) {
  const el = $(`#ed-text-layer [data-id="${x.id}"]`), span = el?.querySelector("span");
  if (!span) return;
  if (Ed.playing) pause();
  const before = Ed.snapshot(), was = x.text;
  Ed.textEditing = x.id;
  $("#gz-box").hidden = true;
  el.classList.add("editing");
  try { span.contentEditable = "plaintext-only"; } catch { span.contentEditable = "true"; }
  if (span.contentEditable !== "plaintext-only") span.contentEditable = "true";
  span.focus();
  const range = document.createRange(); range.selectNodeContents(span);
  const s = getSelection(); s.removeAllRanges(); s.addRange(range);
  const sync = () => { x.text = span.innerText.replace(/\n$/, ""); renderTL(); const b = $(`[data-text="${x.id}"] b`); if (b) b.textContent = x.text || "Text"; const ta = $("#insp textarea"); if (ta) ta.value = x.text; };
  const finish = () => {
    span.removeEventListener("input", sync); span.removeEventListener("blur", finish); span.removeEventListener("keydown", keys);
    span.contentEditable = "false"; el.classList.remove("editing");
    Ed.textEditing = null;
    if (!x.text.trim()) x.text = was;
    if (x.text !== was) edit(null, { before });
    $("#ed-text-layer").dataset.k = ""; refresh(); renderInspector();
  };
  const keys = (ev) => { ev.stopPropagation(); if (ev.key === "Escape") { ev.preventDefault(); span.blur(); } };
  span.addEventListener("input", sync); span.addEventListener("blur", finish); span.addEventListener("keydown", keys);
}

/* Align the selected text or image to an edge or the middle of the frame. */
function alignSel(where) {
  const tg = gizmoTarget();
  if (!tg) return;
  const { kind, item, el } = tg, r = frameRect();
  edit(() => {
    if (kind === "text") makeFree(item);
    const a = (item.rot || 0) * Math.PI / 180, w = el.offsetWidth, hh = el.offsetHeight;
    const hw = (Math.abs(w * Math.cos(a)) + Math.abs(hh * Math.sin(a))) / 2 / r.w, hh2 = (Math.abs(w * Math.sin(a)) + Math.abs(hh * Math.cos(a))) / 2 / r.h;
    if (where === "left") item.x = hw; else if (where === "hcenter") item.x = 0.5; else if (where === "right") item.x = 1 - hw;
    else if (where === "top") item.y = hh2; else if (where === "vcenter") item.y = 0.5; else if (where === "bottom") item.y = 1 - hh2;
  });
  refresh(); renderInspector();
}
const ALIGN_BUTTONS = [["left", "Align left", "M5 4v16M9 8h10v3H9zM9 13h6v3H9z"], ["hcenter", "Centre horizontally", "M12 4v16M6 8h12v3H6zM8 13h8v3H8z"],
  ["right", "Align right", "M19 4v16M5 8h10v3H5zM9 13h6v3H9z"], ["top", "Align top", "M4 5h16M8 9v10h3V9zM13 9v6h3V9z"],
  ["vcenter", "Centre vertically", "M4 12h16M8 6v12h3V6zM13 8v8h3V8z"], ["bottom", "Align bottom", "M4 19h16M8 5v10h3V5zM13 9v6h3V9z"]];
function alignRow() {
  return h("div", { class: "align-row" }, ALIGN_BUTTONS.map(([k, label, d]) => h("button", { class: "icon-btn", "aria-label": label, "data-tip": label, onclick: () => alignSel(k),
    html: `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="${d}"/></svg>` })));
}
/* Numeric transform fields shared by the text and image inspectors. */
function transformFields(kind, item, field) {
  const num = (label, get, set, step, suffix) => {
    let before;
    return h("label", { class: "num" }, h("span", {}, label), h("input", { type: "number", step, value: get(), "aria-label": label,
      onfocus: () => (before = Ed.snapshot()),
      onchange: (ev) => { const v = parseFloat(ev.target.value); if (!Number.isFinite(v)) return; if (kind === "text") makeFree(item); kfSet(item, () => set(v)); edit(null, { before }); refresh(); } }), suffix ? h("i", {}, suffix) : null);
  };
  const free = kind === "img" || item.x != null;
  return [
    field("Position", h("div", { class: "num-row" },
      num("X", () => free ? Math.round((item.x - 0.5) * 1000) / 10 : 0, (v) => (item.x = 0.5 + v / 100), 0.5, "%"),
      num("Y", () => free ? Math.round((0.5 - item.y) * 1000) / 10 : 0, (v) => (item.y = 0.5 - v / 100), 0.5, "%"))),
    field("Scale and rotation", h("div", { class: "num-row" },
      kind === "text" ? num("Scale", () => Math.round((free ? item.scale || 1 : 1) * 100), (v) => (item.scale = clamp(v / 100, 0.1, 12)), 1, "%")
        : num("Size", () => Math.round(item.w * 100), (v) => (item.w = clamp(v / 100, 0.02, 4)), 1, "%"),
      num("Rotate", () => item.rot || 0, (v) => (item.rot = normDeg(v)), 1, "°"))),
    alignRow(),
    kind === "img" ? field("Mirror and flip", h("div", { class: "seg" },
      h("button", { class: (item.flip || "").includes("h") ? "on" : "", onclick: () => { edit(() => { const f = item.flip || ""; item.flip = (f.includes("h") ? f.replace("h", "") : f + "h").split("").sort().join(""); if (!item.flip) delete item.flip; }); renderOverlayLayer(video.currentTime); renderInspector(); } }, "Mirror"),
      h("button", { class: (item.flip || "").includes("v") ? "on" : "", onclick: () => { edit(() => { const f = item.flip || ""; item.flip = (f.includes("v") ? f.replace("v", "") : f + "v").split("").sort().join(""); if (!item.flip) delete item.flip; }); renderOverlayLayer(video.currentTime); renderInspector(); } }, "Flip"))) : null,
    (() => { let before; const shown = kfAt(item, video.currentTime), lbl = h("span", {}, `${Math.round((shown.opacity ?? 1) * 100)}%`);
      return field(h("span", {}, "Opacity ", lbl), h("input", { type: "range", min: 0, max: 1, step: 0.01, value: shown.opacity ?? 1, "aria-label": "Opacity",
        onpointerdown: () => (before = Ed.snapshot()), oninput: (ev) => { const v = +ev.target.value; lbl.textContent = `${Math.round(v * 100)}%`; kfSet(item, () => (item.opacity = v)); refresh(); },
        onchange: () => { edit(null, { before: before || Ed.snapshot() }); renderTL(); } })); })(),
    kfButtonRow(kind, item),
    h("button", { class: "btn small ghost", onclick: () => { edit(() => { if (kind === "text") { item.x = 0.5; item.y = TEXT_SLOTS.bottom; item.scale = 1; } else { item.x = 0.5; item.y = 0.5; item.w = 0.3; } item.rot = 0; }); refresh(); renderInspector(); } }, "Reset position, size and rotation"),
  ];
}

/* wiring */
$("#gz-box").addEventListener("mousedown", (e) => {
  const hdl = e.target.closest("[data-h]")?.dataset.h;
  if (hdl === "scale") startScale(e);
  else if (hdl === "rotate") startRotate(e);
  else if (hdl === "delete") { e.preventDefault(); e.stopPropagation(); deleteSel(); renderInspector(); renderGizmo(); }
});
$("#ed-screen").addEventListener("mousedown", (e) => {   // click anywhere in the preview away from an item (the dark area too) to deselect, like CapCut
  if (e.button !== 0 || e.target.closest("#ed-text-layer [data-id], #ed-ov-layer [data-id], #gz-box, #ed-crop, #ed-fs, #ed-pz, button, input")) return;
  if (Ed.sel?.type === "text" || Ed.sel?.type === "img") { Ed.sel = null; Ed.multi = []; renderTL(); updateTools(); renderGizmo(); }
});
$("#ed-box").addEventListener("contextmenu", (e) => {   // right-click the video itself: act on the part under the playhead, like CapCut
  if (!Ed.active || !Ed.a || e.target.closest("#ed-text-layer [data-id], #ed-ov-layer [data-id]")) return;  // items handle their own menu
  e.preventDefault();
  const t = video.currentTime, i = Ed.pieces.findIndex((p) => t >= p.a - 1e-6 && t < p.b + 1e-6);
  if (i >= 0) { pickFor({ type: "piece", i }); pieceMenu(e.clientX, e.clientY, i); }
});
addEventListener("resize", () => requestAnimationFrame(renderGizmo));
