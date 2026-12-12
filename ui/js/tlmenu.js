"use strict";
/* Waver timeline: right-click menus for every kind of thing on the timeline, the timeline clipboard (copy, cut, paste
   texts, images, effects and sounds) and copy/paste attributes (a thing's settings onto others of the same kind). */

const CLIP = { items: null, attrs: null };
const ITEM_KEYS = { text: "texts", img: "overlays", sfx: "sfx", fx: "effects" };
const ATTR_KEYS = {
  text: ["size", "font", "color", "case", "background", "bubble", "tracking", "lh", "style", "anim", "x", "y", "pos", "scale", "rot", "opacity"],
  img: ["x", "y", "w", "scale", "rot", "opacity", "anim", "flip"],
  fx: ["effect", "params", "pk", "mask"],
  sfx: ["volume"],
  piece: ["speed", "flip", "anim"],
  cut: ["tr"],
};
const KIND_NAME = { text: "text", img: "image", fx: "effect", sfx: "sound", piece: "part", cut: "cut" };
const clone = (v) => (v === undefined ? undefined : JSON.parse(JSON.stringify(v)));
const itemEnd = (o) => o.end ?? o.start + (o.dur || 1);
const objOf = (s) => (s.type === "piece" ? Ed.pieces[s.i] : s.type === "cut" ? Ed.pieces[s.id] : ITEM_KEYS[s.type] ? findItem(s.type, s.id) : null);
function redrawAll() { renderTL(); updateTools(); renderTextLayer(video.currentTime); renderOverlayLayer(video.currentTime); drawPlayhead(video.currentTime); renderInspector(); }

/* ---------------------------------------------------------------- clipboard: texts, images, effects, sounds */
function copyItems(cut) {
  const sel = selection().filter((x) => ITEM_KEYS[x.type]).map((x) => ({ type: x.type, obj: findItem(x.type, x.id) })).filter((x) => x.obj);
  if (!sel.length) return toast("Select a text, image, effect or sound first", "Parts of the video can't be copied; split and duplicate texts or images instead.", { kind: "info", ms: 3000 });
  const t0 = Math.min(...sel.map((x) => x.obj.start));
  CLIP.items = sel.map((x) => ({ type: x.type, obj: clone(x.obj), off: x.obj.start - t0 }));
  if (cut) {
    edit(() => { for (const [type, key] of Object.entries(ITEM_KEYS)) { const ids = new Set(sel.filter((x) => x.type === type).map((x) => x.obj.id)); if (ids.size) Ed[key] = Ed[key].filter((x) => !ids.has(x.id)); } Ed.sel = null; Ed.multi = []; });
    redrawAll();
  }
  toast(`${cut ? "Cut" : "Copied"} ${sel.length === 1 ? `the ${KIND_NAME[sel[0].type]}` : `${sel.length} items`}`, "Ctrl+V pastes at the playhead", { kind: "info", ms: 1800 });
}
function pasteItems(at = video.currentTime) {
  if (!CLIP.items?.length) return toast("Nothing to paste", "Copy a text, image, effect or sound first (Ctrl+C).", { kind: "info", ms: 2500 });
  const added = [];
  edit(() => {
    for (const { type, obj, off } of CLIP.items) {
      const c = clone(obj), len = itemEnd(obj) - obj.start;
      const start = clamp(at + off, 0, Math.max(0, Ed.D - Math.min(len, 0.2)));
      c.id = uid(); c.start = +start.toFixed(3);
      if (obj.end != null) c.end = +Math.min(Ed.D, start + len).toFixed(3);
      if (c.keys) c.keys = c.keys.map((k) => ({ ...k, t: +(k.t + start - obj.start).toFixed(3) }));
      Ed[ITEM_KEYS[type]].push(c);
      added.push({ type, id: c.id });
    }
    Ed.sel = added[0]; Ed.multi = added.slice(1);
  });
  redrawAll();
}

/* ---------------------------------------------------------------- attributes */
function copyAttrs() {
  const s = Ed.sel, obj = s && objOf(s), keys = s && ATTR_KEYS[s.type];
  if (!obj || !keys) return toast("Select a part, text, image, effect, sound or cut first", null, { kind: "info", ms: 2500 });
  if (s.type === "cut" && !obj.tr) return toast("This cut has no transition to copy", null, { kind: "info", ms: 2500 });
  const values = {};
  keys.forEach((k) => (values[k] = obj[k] === undefined ? null : clone(obj[k])));
  CLIP.attrs = { type: s.type, values, from: s.type === "fx" ? FX.byId[obj.effect]?.name : s.type === "cut" ? TR.byId?.[obj.tr.id]?.name : null };
  const what = { text: "style, animation, size and placement", img: "size, placement, opacity and animation", fx: "effect and its settings", sfx: "volume", piece: "speed, mirroring and animations", cut: "transition and its settings" }[s.type];
  toast(`Copied the ${KIND_NAME[s.type]}'s ${what}`, `Select other ${KIND_NAME[s.type]}s and press Ctrl+Shift+V`, { kind: "info", ms: 2600 });
}
function pasteAttrs() {
  const a = CLIP.attrs;
  if (!a) return toast("Copy attributes first", "Right-click something and choose Copy attributes (Ctrl+Shift+C).", { kind: "info", ms: 2800 });
  const targets = selection().filter((x) => x.type === a.type).map(objOf).filter(Boolean);
  if (!targets.length) return toast(`Select a ${KIND_NAME[a.type]} to paste onto`, `The copied attributes are from a ${KIND_NAME[a.type]}.`, { kind: "info", ms: 2800 });
  if (a.type === "cut" && !Ed.pieces.length) return;
  edit(() => targets.forEach((o) => Object.entries(a.values).forEach(([k, v]) => { if (v === null) delete o[k]; else o[k] = clone(v); })));
  if (a.type === "cut" || a.type === "piece") TR.invalidate();
  redrawAll();
  toast(`Pasted onto ${targets.length} ${KIND_NAME[a.type]}${targets.length > 1 ? "s" : ""}`, null, { kind: "info", ms: 1600 });
}

/* ---------------------------------------------------------------- item actions */
function toggleItemsOff() {
  const objs = selection().filter((x) => ITEM_KEYS[x.type]).map((x) => findItem(x.type, x.id)).filter(Boolean);
  if (!objs.length) return toast("Select a text, image, effect or sound", "Turning off hides it in the preview and the export without deleting it. Parts of the video are cut with Delete.", { kind: "info", ms: 3200 });
  const on = objs.every((o) => o.hidden);
  edit(() => objs.forEach((o) => (on ? delete o.hidden : (o.hidden = true))));
  redrawAll();
}
function splitItem(type, obj, t) {
  if (!(t > obj.start + 0.05 && t < itemEnd(obj) - 0.05) || obj.end == null) return toast("Move the playhead inside it first", null, { kind: "info", ms: 2200 });
  edit(() => {
    const second = clone(obj);
    second.id = uid(); second.start = +t.toFixed(3);
    obj.end = +t.toFixed(3);
    if (obj.keys) { obj.keys = obj.keys.filter((k) => k.t <= t); second.keys = second.keys.filter((k) => k.t >= t); }
    if (obj.anim && (obj.anim.in || obj.anim.out)) {  // the In animation stays at the start, the Out at the end
      const { in: aIn, out: aOut, ...rest } = obj.anim;
      obj.anim = { ...rest, ...(aIn ? { in: aIn } : {}) }; second.anim = { ...rest, ...(aOut ? { out: aOut } : {}) };
    }
    const list = Ed[ITEM_KEYS[type]];
    list.splice(list.indexOf(obj) + 1, 0, second);
    Ed.sel = { type, id: second.id }; Ed.multi = [];
  });
  redrawAll();
}
function setItemEdge(obj, edge, t) {
  if (edge === "start") { if (obj.end != null && t >= obj.end - 0.2) return toast("That's past its end", null, { kind: "info", ms: 2000 }); edit(() => { obj.start = +t.toFixed(3); }); }
  else { if (t <= obj.start + 0.2) return toast("That's before its start", null, { kind: "info", ms: 2000 }); edit(() => { obj.end = +Math.min(Ed.D, t).toFixed(3); }); }
  redrawAll();
}
function moveItemTo(obj, t) {
  const len = itemEnd(obj) - obj.start, d = clamp(t, 0, Math.max(0, Ed.D - Math.min(len, 0.2))) - obj.start;
  edit(() => { obj.start = +(obj.start + d).toFixed(3); if (obj.end != null) obj.end = +Math.min(Ed.D, obj.end + d).toFixed(3); if (obj.keys) obj.keys = obj.keys.map((k) => ({ ...k, t: +(k.t + d).toFixed(3) })); });
  redrawAll();
}
function setPieceSpeed(i, sp) { edit(() => { Ed.pieces[i].speed = sp; }); TR.invalidate(); redrawAll(); }

/* ---------------------------------------------------------------- the menus */
const K = { copy: "Ctrl+C", cut: "Ctrl+X", paste: "Ctrl+V", dup: "Ctrl+D", del: "Del", ca: "Ctrl+Shift+C", pa: "Ctrl+Shift+V", off: "V", split: "S", all: "Ctrl+A" };
function pickFor(target) {  // right-click selects what's under the mouse unless it's already part of the selection
  if (!isSelected(target)) { Ed.sel = target; Ed.multi = []; renderTL(); updateTools(); }
}
function attrItems(type) {
  const can = CLIP.attrs?.type === type;
  return [{ label: "Copy attributes", icon: "copy", k: K.ca, run: copyAttrs },
    { label: can && CLIP.attrs.from ? `Paste attributes (${CLIP.attrs.from})` : "Paste attributes", icon: "copy", k: K.pa, disabled: !can, run: pasteAttrs }];
}
function speedMenu(x, y, i) {
  const p = Ed.pieces[i];
  openMenu(x, y, [{ label: "Speed", header: true }, ...SPEEDS.map((sp) => ({ label: `${sp}×${sp === 1 ? " (normal)" : ""}`, active: (p.speed || 1) === sp, run: () => setPieceSpeed(i, sp) })),
    "-", { label: "Back", icon: "left", keep: true, run: () => pieceMenu(x, y, i) }]);
}
function pieceMenu(x, y, i) {
  const p = Ed.pieces[i], t = video.currentTime, inside = t > p.a + 0.08 && t < p.b - 0.08;
  const segs = keptSegs(), seg = segs.find((s) => s.p === i || (p.a >= s.a && p.b <= s.b)), last = seg && segs[segs.length - 1] === seg;
  const nParts = selection().filter((s) => s.type === "piece").length;
  openMenu(x, y, [
    { label: `Part ${i + 1}, ${fmt(p.a)} to ${fmt(p.b)}`, header: true },
    { label: "Split at playhead", icon: "scissors", k: K.split, disabled: !inside, run: () => splitAt(t) },
    { label: p.off ? "Restore this part" : nParts > 1 ? `Cut ${nParts} parts` : "Cut this part", icon: "trash", k: K.del, run: deleteSel },
    { label: "Delete left of playhead", k: "Q", disabled: !inside || p.off, run: () => deleteSide("left") },
    { label: "Delete right of playhead", k: "W", disabled: !inside || p.off, run: () => deleteSide("right") },
    "-",
    { label: "Move earlier", disabled: p.off || partOutPos(i).pos <= 0, run: () => movePart(i, -1) },
    { label: "Move later", disabled: p.off || partOutPos(i).pos >= partOutPos(i).n - 1, run: () => movePart(i, 1) },
    { label: "Duplicate this part", icon: "copy", disabled: p.off, run: () => duplicatePart(i) },
    "-",
    ...attrItems("piece"),
    "-",
    { label: `Speed (${p.speed || 1}×)`, icon: "zap", keep: true, run: () => speedMenu(x, y, i) },
    { label: (p.flip || "").includes("h") ? "Unmirror" : "Mirror", run: () => toggleFlip("h") },
    { label: (p.flip || "").includes("v") ? "Turn right way up" : "Turn upside down", run: () => toggleFlip("v") },
    { label: p.rev ? "Play forwards" : "Reverse (play backwards)", disabled: p.off, run: () => toggleReverse(i) },
    { label: "Animation...", icon: "sparkle", run: () => renderInspector("part") },
    !p.off && seg && !last ? { label: p.tr || seg.tr ? "Change the transition after it..." : "Add a transition after it...", icon: "wand", run: () => { Ed.sel = { type: "cut", id: seg.p }; Ed.multi = []; renderTL(); updateTools(); renderInspector("trans"); } } : null,
    "-",
    { label: "Select all", k: K.all, run: selectAll },
  ]);
}
function cutMenu(x, y, k) {
  const p = Ed.pieces[k], tr = p?.tr, segs = keptSegs();
  openMenu(x, y, [
    { label: tr ? `Transition: ${TR.byId?.[tr.id]?.name || tr.id}` : "Cut (no transition)", header: true },
    { label: tr ? "Change transition..." : "Add a transition...", icon: "wand", run: () => renderInspector("trans") },
    tr ? { label: "Remove transition", icon: "trash", k: K.del, run: () => { edit(() => { p.tr = null; }); TR.invalidate(); redrawAll(); } } : null,
    tr && segs.length > 2 ? { label: `Use on every cut (${segs.length - 1})`, run: () => { edit(() => segs.slice(0, -1).forEach((s) => (Ed.pieces[s.p].tr = clone(tr)))); TR.invalidate(); redrawAll(); toast(`Used on all ${segs.length - 1} cuts`, null, { kind: "info", ms: 1600 }); } } : null,
    "-",
    ...attrItems("cut"),
  ]);
}
function blockMenu(x, y, type, obj) {
  const t = video.currentTime, inside = t > obj.start + 0.05 && t < itemEnd(obj) - 0.05, n = selection().filter((s) => ITEM_KEYS[s.type]).length;
  const name = type === "text" ? `“${(obj.text || "Text").slice(0, 28)}”` : type === "fx" ? FX.byId[obj.effect]?.name || "Effect" : assetName(obj.asset);
  const tab = type === "text" ? "text" : type === "fx" ? "fx" : "part";
  openMenu(x, y, [
    { label: n > 1 ? `${n} selected` : name, header: true },
    { label: "Copy", icon: "copy", k: K.copy, run: () => copyItems(false) },
    { label: "Cut", icon: "scissors", k: K.cut, run: () => copyItems(true) },
    { label: "Paste at playhead", icon: "copy", k: K.paste, disabled: !CLIP.items?.length, run: () => pasteItems() },
    { label: "Duplicate", icon: "copy", k: K.dup, disabled: n > 1, run: duplicateSel },
    { label: n > 1 ? `Delete ${n}` : "Delete", icon: "trash", k: K.del, danger: true, run: deleteSel },
    "-",
    ...attrItems(type),
    "-",
    type !== "sfx" ? { label: "Split at playhead", icon: "scissors", disabled: !inside || n > 1, run: () => splitItem(type, obj, t) } : null,
    type !== "sfx" ? { label: "Start at playhead", disabled: n > 1, run: () => setItemEdge(obj, "start", t) } : null,
    type !== "sfx" ? { label: "End at playhead", disabled: n > 1, run: () => setItemEdge(obj, "end", t) } : null,
    { label: "Move to playhead", disabled: n > 1, run: () => moveItemTo(obj, t) },
    { label: obj.hidden ? "Turn on" : "Turn off", icon: obj.hidden ? "eye" : "eyeOff", k: K.off, run: toggleItemsOff },
    "-",
    type === "text" ? { label: "Edit text", icon: "text", run: () => { renderInspector("text"); setTimeout(() => $("#insp textarea")?.select(), 0); } } : null,
    type === "fx" ? { label: "Effect settings...", icon: "sparkle", run: () => renderInspector("fx") } : null,
    type === "img" || type === "text" ? { label: "Animation...", icon: "sparkle", run: () => renderInspector(tab) } : null,
    type === "sfx" ? { label: "Play sound", icon: "play", run: () => previewSound(obj.asset) } : null,
    type !== "sfx" && obj.keys?.length ? { label: `Remove ${obj.keys.length} keyframe${obj.keys.length > 1 ? "s" : ""}`, run: () => { edit(() => { delete obj.keys; }); redrawAll(); } } : null,
  ]);
}
function muteMenu(x, y, ti, mi) {
  const [a, b] = Ed.tracks[ti].mutes[mi];
  openMenu(x, y, [{ label: `${Ed.tracks[ti].name} muted ${fmt(a)} to ${fmt(b)}`, header: true },
    { label: "Unmute", icon: "volume", k: K.del, run: () => { edit(() => { Ed.tracks[ti].mutes.splice(mi, 1); Ed.sel = null; }); buildHeads(); redrawAll(); } },
    { label: "Unmute every part of this track", disabled: Ed.tracks[ti].mutes.length < 2, run: () => { edit(() => { Ed.tracks[ti].mutes = []; Ed.sel = null; }); buildHeads(); redrawAll(); } }]);
}
function trackMenu(x, y, ti, t) {
  const tr = Ed.tracks[ti];
  openMenu(x, y, [{ label: tr.name, header: true },
    { label: "Mute 2 seconds here", icon: "volume", k: "M", run: () => { seek(t); Ed.sel = { type: "track", t: ti }; muteRangeAtPlayhead(); } },
    { label: tr.muted ? "Unmute the whole track" : "Mute the whole track", run: () => { edit(() => { tr.muted = !tr.muted; }); buildHeads(); redrawAll(); } },
    "-", { label: "Paste at playhead", k: K.paste, disabled: !CLIP.items?.length, run: () => pasteItems() }]);
}
function emptyMenu(x, y, t) {
  openMenu(x, y, [{ label: fmt(t), header: true },
    { label: "Paste here", icon: "copy", k: K.paste, disabled: !CLIP.items?.length, run: () => pasteItems(t) },
    { label: "Add text here", icon: "text", k: "T", run: () => { seek(t); addText(); } },
    { label: "Add marker here", icon: "bookmark", k: "N", run: () => { seek(t); addMarker(); } },
    { label: "Split at playhead", icon: "scissors", k: K.split, run: () => splitAt(video.currentTime) },
    "-",
    { label: "Select all", k: K.all, run: selectAll },
    { label: Ed.snap ? "Turn snapping off" : "Turn snapping on", run: () => $("#t-snap").click() }]);
}
function timelineMenu(e) {
  if (!Ed.a) return;
  e.preventDefault();
  const x = e.clientX, y = e.clientY, t = tOf(canvasX(e));
  const chip = e.target.closest("[data-cut]"), trInd = e.target.closest("[data-tr]"), blk = e.target.closest("[data-blk]"), muteEl = e.target.closest("[data-mute]"), pieceEl = e.target.closest("[data-piece]"), lane = e.target.closest(".lane");
  if (chip || trInd) { const k = +(chip || trInd).dataset[chip ? "cut" : "tr"]; pickFor({ type: "cut", id: k }); return cutMenu(x, y, k); }
  if (blk) { const type = blk.dataset.blk, obj = findItem(type, blk.dataset.id); if (!obj) return; pickFor({ type, id: obj.id }); return blockMenu(x, y, type, obj); }
  if (muteEl) { const ti = +muteEl.closest(".lane").dataset.track, mi = +muteEl.dataset.mute; Ed.sel = { type: "mute", t: ti, i: mi }; Ed.multi = []; renderTL(); updateTools(); return muteMenu(x, y, ti, mi); }
  if (pieceEl) { const i = +pieceEl.dataset.piece; pickFor({ type: "piece", i }); return pieceMenu(x, y, i); }
  if (lane?.classList.contains("audio")) return trackMenu(x, y, +lane.dataset.track, t);
  emptyMenu(x, y, t);
}
$("#tl-canvas").addEventListener("contextmenu", timelineMenu);

/* Keys: Ctrl+C / X / V for items, Ctrl+Shift+C / V for attributes, V turns items off and on. */
addEventListener("keydown", (e) => {
  if (S.page !== "editor" || !Ed.a || Ed.loading || e.target.closest("input, textarea, select") || e.target.isContentEditable || $("#layer").children.length) return;
  const k = e.key.toLowerCase(), ctrl = e.ctrlKey || e.metaKey;
  if (ctrl && e.shiftKey && k === "c") { e.preventDefault(); copyAttrs(); }
  else if (ctrl && e.shiftKey && k === "v") { e.preventDefault(); pasteAttrs(); }
  else if (ctrl && !e.shiftKey && k === "c") { e.preventDefault(); copyItems(false); }
  else if (ctrl && !e.shiftKey && k === "x") { e.preventDefault(); copyItems(true); }
  else if (ctrl && !e.shiftKey && k === "v") { e.preventDefault(); pasteItems(); }
  else if (!ctrl && !e.altKey && k === "v") { e.preventDefault(); toggleItemsOff(); }
});
