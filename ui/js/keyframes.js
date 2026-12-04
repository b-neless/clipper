"use strict";
/* Keyframes for texts and images: position, size and rotation at moments in time, eased between (smoothstep),
   held before the first and after the last. The export (keyframes.py) uses the same rule frame by frame.
   item.keys = [{t, x, y, s, rot, o}] (s = text scale, or image width as a fraction of the frame; o = opacity 0..1). */

const KF_PROPS = ["x", "y", "s", "rot", "o"];
const kfVal = (k, p) => k[p] ?? (p === "o" ? 1 : 0);  // keyframes made before opacity was keyed have no "o"
const kfSize = (item) => (item.w != null && item.asset ? "w" : "scale");
function kfAt(item, t) {
  const keys = item.keys;
  if (!keys?.length || Ed.kfDrag === item.id) return item;
  const k = kfSize(item);
  const pick = (a) => ({ ...item, x: a.x, y: a.y, [k]: a.s, rot: a.rot, opacity: a.o ?? 1 });
  if (t <= keys[0].t) return pick(keys[0]);
  if (t >= keys[keys.length - 1].t) return pick(keys[keys.length - 1]);
  const i = keys.findIndex((x) => x.t > t), a = keys[i - 1], b = keys[i];
  let f = (t - a.t) / Math.max(b.t - a.t, 1e-6); f = f * f * (3 - 2 * f);
  const out = {};
  for (const p of KF_PROPS) out[p] = kfVal(a, p) + (kfVal(b, p) - kfVal(a, p)) * f;
  return pick(out);
}
/* Write the item's current place into a keyframe at the playhead (adding one, or updating one within a frame). */
function kfUpsert(item, t = video.currentTime) {
  const k = kfSize(item), fr = 1 / (trFps() || 30);
  const v = { t: +t.toFixed(3), x: item.x, y: item.y, s: item[k] ?? 1, rot: item.rot || 0, o: item.opacity ?? 1 };
  item.keys = [...(item.keys || []).filter((x) => Math.abs(x.t - v.t) > fr / 2), v].sort((a, b) => a.t - b.t);
}
function kfButtonRow(kind, item) {
  const t = video.currentTime, fr = 1 / (trFps() || 30);
  const here = (item.keys || []).find((x) => Math.abs(x.t - t) < fr / 2);
  const refresh = () => { $("#ed-text-layer").dataset.k = ""; $("#ed-ov-layer").dataset.k = ""; renderTextLayer(video.currentTime); renderOverlayLayer(video.currentTime); renderTL(); renderInspector(); };
  const jump = (dir) => { const ks = (item.keys || []).map((x) => x.t); const n = dir > 0 ? ks.find((x) => x > t + fr / 2) : [...ks].reverse().find((x) => x < t - fr / 2); if (n != null) seek(n); };
  return h("div", { class: "kf-row" },
    h("button", { class: "icon-btn", "aria-label": "Previous keyframe", "data-tip": "Previous keyframe", onclick: () => jump(-1), html: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2"><path d="M15 6l-6 6 6 6"/></svg>' }),
    h("button", { class: "btn small" + (here ? " on" : ""), onclick: () => { edit(() => { if (here) { item.keys = item.keys.filter((x) => x !== here); if (!item.keys.length) delete item.keys; } else { if (kind === "text") makeFree(item); kfUpsert(item, t); } }); refresh(); } },
      h("i", { class: "kf-dia" + (here ? " on" : "") }), here ? "Remove keyframe" : "Add keyframe"),
    h("button", { class: "icon-btn", "aria-label": "Next keyframe", "data-tip": "Next keyframe", onclick: () => jump(1), html: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2"><path d="M9 6l6 6-6 6"/></svg>' }),
    item.keys?.length ? h("span", { class: "hint" }, `${item.keys.length} keyframe${item.keys.length > 1 ? "s" : ""}; moving it on the video sets one at the playhead`) : null);
}
