"use strict";
/* Waver UI core: helpers, icons, API, toasts, menus, dialogs, tooltips, themes. */

const BASE = location.pathname.replace(/[^/]*$/, "");
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];

function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "style") for (const [p, val] of Object.entries(v)) p.startsWith("--") ? el.style.setProperty(p, val) : (el.style[p] = val);
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "html") el.innerHTML = v;
    else if (k === "value") el.value = v;
    else if (k === "checked") el.checked = !!v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat(Infinity)) if (kid != null && kid !== false) el.append(kid.nodeType ? kid : String(kid));
  return el;
}
function put(el, ...kids) { el.replaceChildren(...kids.flat(Infinity).filter((k) => k != null && k !== false)); }

async function api(name, args = {}) {
  const r = await fetch(BASE + "api/" + name, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(args) });
  const j = await r.json();
  if (!j.ok) throw new Error(j.error || "Something went wrong");
  return j.result;
}

/* ------------------------------------------------------------------ icons (24px, 1.9 stroke) */
const I = {
  home: '<path d="M3 11l9-7 9 7"/><path d="M5 10v10h14V10"/><path d="M10 20v-6h4v6"/>',
  grid: '<rect x="3" y="3" width="7.5" height="7.5" rx="1.5"/><rect x="13.5" y="3" width="7.5" height="7.5" rx="1.5"/><rect x="3" y="13.5" width="7.5" height="7.5" rx="1.5"/><rect x="13.5" y="13.5" width="7.5" height="7.5" rx="1.5"/>',
  film: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 4v16M17 4v16M3 9h4M3 15h4M17 9h4M17 15h4"/>',
  video: '<rect x="2" y="6" width="14" height="12" rx="2"/><path d="M16 10l6-3v10l-6-3z"/>',
  image: '<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="10" r="2"/><path d="M21 16l-5-5-9 9"/>',
  star: '<path d="M12 3.5l2.6 5.3 5.9.9-4.2 4.1 1 5.8L12 16.9l-5.3 2.7 1-5.8L3.5 9.7l5.9-.9z"/>',
  starFill: '<path fill="currentColor" d="M12 3.5l2.6 5.3 5.9.9-4.2 4.1 1 5.8L12 16.9l-5.3 2.7 1-5.8L3.5 9.7l5.9-.9z"/>',
  trash: '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/>',
  export: '<path d="M12 15V3M7 8l5-5 5 5"/><path d="M5 13v6a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-6"/>',
  capture: '<rect x="2" y="4" width="15" height="11" rx="2"/><path d="M6 19h7M9.5 15v4"/><path d="M19.5 8.5v6M22 10v3"/>',
  disk: '<ellipse cx="12" cy="6" rx="8" ry="3"/><path d="M4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6"/><path d="M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
  activity: '<path d="M3 12h4l3-8 4 16 3-8h4"/>',
  bell: '<path d="M6 8a6 6 0 0 1 12 0c0 7 3 8 3 8H3s3-1 3-8"/><path d="M10 20a2 2 0 0 0 4 0"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/>',
  x: '<path d="M6 6l12 12M18 6L6 18"/>',
  check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
  minus: '<path d="M6 12h12"/>',
  down: '<path d="M6 9l6 6 6-6"/>',
  up: '<path d="M6 15l6-6 6 6"/>',
  left: '<path d="M15 18l-6-6 6-6"/>',
  pause: '<rect x="6" y="5" width="4" height="14" rx="1"/><rect x="14" y="5" width="4" height="14" rx="1"/>',
  back5: '<path d="M11 17l-5-5 5-5"/><path d="M18 17l-5-5 5-5"/>',
  fwd5: '<path d="M13 17l5-5-5-5"/><path d="M6 17l5-5-5-5"/>',
  shrink: '<path d="M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5"/>',
  right: '<path d="M9 6l6 6-6 6"/>',
  sort: '<path d="M7 4v16M3 16l4 4 4-4M17 20V4M13 8l4-4 4 4"/>',
  folder: '<path d="M3 6a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
  folderPlus: '<path d="M3 6a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><path d="M12 10v6M9 13h6"/>',
  more: '<circle cx="12" cy="5" r="1.4" fill="currentColor"/><circle cx="12" cy="12" r="1.4" fill="currentColor"/><circle cx="12" cy="19" r="1.4" fill="currentColor"/>',
  play: '<path d="M8 5v14l11-7z" fill="currentColor"/>',
  edit: '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M13.5 6.5l4 4"/>',
  copy: '<rect x="8" y="8" width="13" height="13" rx="2"/><path d="M16 8V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h3"/>',
  open: '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5v.5"/>',
  restore: '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/>',
  bookmark: '<path d="M6 3h12v18l-6-4-6 4z"/>',
  scissors: '<circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M20 4L8.1 15.9M14.5 14.5L20 20M8.1 8.1L12 12"/>',
  music: '<path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/>',
  mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
  monitor: '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>',
  window: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18"/><circle cx="6.5" cy="6.5" r=".6" fill="currentColor"/><circle cx="9" cy="6.5" r=".6" fill="currentColor"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  refresh: '<path d="M21 12a9 9 0 1 1-2.6-6.4L21 8"/><path d="M21 3v5h-5"/>',
  list: '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
  record: '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3.5" fill="currentColor"/>',
  stop: '<rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor"/>',
  shot: '<path d="M3 8a2 2 0 0 1 2-2h2l2-2h6l2 2h2a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><circle cx="12" cy="13" r="4"/>',
  key: '<rect x="2" y="6" width="20" height="12" rx="2"/><path d="M6 10h.01M10 10h.01M14 10h.01M18 10h.01M7 14h10"/>',
  palette: '<circle cx="12" cy="12" r="9"/><circle cx="7.5" cy="10.5" r="1.2" fill="currentColor"/><circle cx="12" cy="7.5" r="1.2" fill="currentColor"/><circle cx="16.5" cy="10.5" r="1.2" fill="currentColor"/><path d="M12 21a3 3 0 0 1 0-6h2"/>',
  volume: '<path d="M11 5L6 9H2v6h4l5 4z"/><path d="M15.5 8.5a5 5 0 0 1 0 7M19 5a10 10 0 0 1 0 14"/>',
  muted: '<path d="M11 5L6 9H2v6h4l5 4z"/><path d="M22 9l-6 6M16 9l6 6"/>',
  upload: '<path d="M12 3v12M7 8l5-5 5 5"/><path d="M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2"/>',
  layers: '<path d="M12 3l9 5-9 5-9-5z"/><path d="M3 13l9 5 9-5"/>',
  gamepad: '<rect x="2" y="7" width="20" height="11" rx="5"/><path d="M7 11v3M5.5 12.5h3M15 11.5h.01M18 13.5h.01"/>',
  wand: '<path d="M15 4V2M15 10V8M11 6H9M21 6h-2M4 20L14 10"/><path d="M17.8 3.2l-1.4 1.4M17.8 8.8l-1.4-1.4"/>',
  zap: '<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>',
  shield: '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/>',
  bolt: '<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>',
  link: '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
  combine: '<rect x="3" y="5" width="7" height="14" rx="1.5"/><rect x="14" y="5" width="7" height="14" rx="1.5"/><path d="M10 12h4"/>',
  discord: '<path d="M8 8.5c2.6-1 5.4-1 8 0M7.5 16c2.9 1.3 6.1 1.3 9 0"/><path d="M6.5 6.5L5 9c-1.2 2.6-1.3 5.6-.5 8.5 1.2.8 2.4 1.3 3.5 1.5l1-2M17.5 6.5L19 9c1.2 2.6 1.3 5.6.5 8.5-1.2.8-2.4 1.3-3.5 1.5l-1-2"/><circle cx="9.5" cy="12.5" r="1.2"/><circle cx="14.5" cy="12.5" r="1.2"/>',
  lock: '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
  sparkle: '<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"/>',
  eye: '<path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  eyeOff: '<path d="M10.6 5.1A10.6 10.6 0 0 1 12 5c6.4 0 10 7 10 7a17.6 17.6 0 0 1-3.2 4.1M6.6 6.6A17.4 17.4 0 0 0 2 12s3.6 7 10 7a9.8 9.8 0 0 0 5.4-1.6"/><path d="M3 3l18 18"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/>',
  text: '<path d="M5 6V4h14v2M12 4v16M9 20h6"/>',
};
const icon = (name) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">${I[name] || ""}</svg>`;
const ic = (name) => h("span", { html: icon(name), style: { display: "contents" } });

/* ------------------------------------------------------------------ formatting */
const fmt = (t, dec = 1) => { t = Math.max(0, t || 0); const m = Math.floor(t / 60), s = t - m * 60; return `${m}:${s.toFixed(dec).padStart(dec ? 3 + dec : 2, "0")}`; };
const fmtDur = (t) => { t = Math.round(t || 0); const hh = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), s = t % 60; return hh ? `${hh}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}` : `${m}:${String(s).padStart(2, "0")}`; };
const fmtLen = (s) => (s < 60 ? `${s}s` : s % 60 ? `${Math.floor(s / 60)}m ${s % 60}s` : `${s / 60}m`);
const fmtBytes = (b) => { b = b || 0; const u = ["B", "KB", "MB", "GB", "TB"]; let i = 0; while (b >= 1024 && i < 4) { b /= 1024; i++; } return `${b.toFixed(b < 10 && i ? 1 : 0)} ${u[i]}`; };
const prettyKey = (k) => (k || "").split("+").map((p) => (p.length <= 1 ? p.toUpperCase() : p[0].toUpperCase() + p.slice(1))).join(" + ") || "Not set";
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
function ago(iso) {
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  if (s < 86400 * 6) return `${Math.floor(s / 86400)} d ago`;
  return new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric", year: new Date(iso).getFullYear() === new Date().getFullYear() ? undefined : "numeric" });
}
function dayKey(iso) { const d = new Date(iso); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; }
function dayLabel(iso) {
  const d = new Date(iso), today = new Date();
  const days = Math.round((new Date(today.toDateString()) - new Date(d.toDateString())) / 86400000);
  if (days === 0) return "Today";
  if (days === 1) return "Yesterday";
  return d.toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric", year: d.getFullYear() === today.getFullYear() ? undefined : "numeric" });
}
const TRACK_COLORS = { "Game & PC": "var(--t-game)", Discord: "var(--t-discord)", Mic: "var(--t-mic)", "Sound effects": "var(--t-sfx)" };
const APP_COLORS = ["var(--t-app)", "var(--t-app2)", "#7fd8ff", "#c6a4ff"];
const trackColor = (name, i = 0) => TRACK_COLORS[name] || APP_COLORS[i % APP_COLORS.length];

/* ------------------------------------------------------------------ state + events */
const S = { state: null, status: null, lib: { items: [], folders: [] }, page: "home", notes: [] };
const bus = { fns: {}, on(ev, fn) { (this.fns[ev] = this.fns[ev] || []).push(fn); }, emit(ev, d) { (this.fns[ev] || []).forEach((f) => { try { f(d); } catch (e) { console.error(e); } }); } };

/* ------------------------------------------------------------------ toasts */
function toast(title, sub, opts = {}) {
  const lead = opts.thumb ? h("img", { src: opts.thumb, alt: "" }) : h("span", { class: "bar" });
  const el = h("div", { class: `toast ${opts.kind || "ok"}`, role: opts.kind === "error" ? "alert" : "status" }, lead,
    h("div", {}, h("div", { class: "t1" }, title), sub ? h("div", { class: "t2" }, sub) : null),
    h("div", { class: "acts" }, (opts.actions || []).map((a) => h("button", { class: "btn small" + (a.primary ? " primary" : ""), onclick: () => { a.run(); dismiss(); } }, a.label))));
  const dismiss = () => { el.classList.add("out"); setTimeout(() => el.remove(), 200); };
  $("#toasts").append(el);
  while ($("#toasts").children.length > 4) $("#toasts").firstChild.remove();
  setTimeout(dismiss, opts.ms || 5500);
  return { el, dismiss, sub: el.querySelector(".t2") };
}
const errorToast = (e) => toast(String(e.message || e), null, { kind: "error" });

/* ------------------------------------------------------------------ menus & dialogs */
let _menuOff = null;
function closeLayer() { if (_menuOff) { document.removeEventListener("mousedown", _menuOff); _menuOff = null; } put($("#layer")); }
function openMenu(x, y, items, opts = {}) {
  closeLayer();
  const menu = h("div", { class: "menu", role: "menu" }, items.filter(Boolean).map((it) => {
    if (it === "-") return h("div", { class: "sep" });
    if (it.label && it.header) return h("div", { class: "label" }, it.label);
    return h("button", { class: (it.danger ? "danger " : "") + (it.active ? "active" : ""), role: "menuitem", disabled: it.disabled,
      onclick: () => { if (!it.keep) closeLayer(); it.run(); } }, it.icon ? ic(it.icon) : null, it.label, it.k ? h("span", { class: "k" }, it.k) : null);
  }));
  $("#layer").append(menu);
  const r = menu.getBoundingClientRect();
  menu.style.left = clamp(x, 6, innerWidth - r.width - 6) + "px";
  menu.style.top = clamp(y, 6, innerHeight - r.height - 6) + "px";
  _menuOff = (e) => { if (!menu.contains(e.target)) closeLayer(); };
  setTimeout(() => _menuOff && document.addEventListener("mousedown", _menuOff), 0);
  return menu;
}
function menuAt(el, items) { const r = el.getBoundingClientRect(); return openMenu(r.left, r.bottom + 4, items); }
function modal(title, text, body, actions, opts = {}) {
  closeLayer();
  const box = h("div", { class: "modal" + (opts.wide ? " wide" : "") + (opts.cls ? " " + opts.cls : ""), role: "dialog", "aria-modal": "true", "aria-label": title },
    title ? h("h3", {}, title) : null, text ? h("p", {}, text) : null, body ? h("div", { class: "body" }, body) : null,
    actions ? h("div", { class: "actions" }, actions) : null);
  const ov = h("div", { class: "overlay", onmousedown: (e) => { if (e.target === ov && !opts.sticky) closeLayer(); } }, box);
  $("#layer").append(ov);
  setTimeout(() => (box.querySelector("input, textarea, .btn.primary") || box).focus?.(), 0);
  return box;
}
function confirmBox(title, text, okLabel, danger) {
  return new Promise((res) => {
    modal(title, text, null, [h("button", { class: "btn ghost", onclick: () => { closeLayer(); res(false); } }, "Cancel"),
      h("button", { class: "btn " + (danger ? "danger" : "primary"), onclick: () => { closeLayer(); res(true); } }, okLabel)]);
  });
}
function promptBox(title, value, okLabel, text) {
  return new Promise((res) => {
    const input = h("input", { type: "text", value: value || "", style: { width: "100%" } });
    const done = (v) => { closeLayer(); res(v); };
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") done(input.value); });
    modal(title, text, input, [h("button", { class: "btn ghost", onclick: () => done(null) }, "Cancel"), h("button", { class: "btn primary", onclick: () => done(input.value) }, okLabel)]);
    setTimeout(() => { input.focus(); input.select(); }, 0);
  });
}

/* ------------------------------------------------------------------ tooltips */
let tipEl = null, tipTimer = null;
document.addEventListener("mouseover", (e) => {
  const t = e.target.closest("[data-tip]");
  clearTimeout(tipTimer);
  if (tipEl) { tipEl.remove(); tipEl = null; }
  if (!t) return;
  tipTimer = setTimeout(() => {
    if (!document.body.contains(t)) return;
    tipEl = h("div", { class: "tip", role: "tooltip" }, t.dataset.tip, t.dataset.key ? h("kbd", {}, t.dataset.key) : null);
    document.body.append(tipEl);
    const r = t.getBoundingClientRect(), tr = tipEl.getBoundingClientRect();
    if (t.closest(".rail")) { tipEl.style.left = r.right + 10 + "px"; tipEl.style.top = r.top + r.height / 2 - tr.height / 2 + "px"; }
    else { tipEl.style.left = clamp(r.left + r.width / 2 - tr.width / 2, 6, innerWidth - tr.width - 6) + "px"; tipEl.style.top = (r.top - tr.height - 8 < 4 ? r.bottom + 8 : r.top - tr.height - 8) + "px"; }
  }, 380);
});
document.addEventListener("mousedown", () => { clearTimeout(tipTimer); if (tipEl) { tipEl.remove(); tipEl = null; } });

/* ------------------------------------------------------------------ themes */
const THEME_INFO = {
  tide: ["Midnight Tide", ["#04080f", "#10283e", "#82bff0", "#bbdfff"]],
  obsidian: ["Obsidian", ["#090a0f", "#161922", "#818cf8", "#67e8f9"]], midnight: ["Midnight", ["#0a0f1e", "#151e3d", "#7aa2ff", "#5eead4"]],
  amoled: ["AMOLED Black", ["#000", "#0d0d11", "#a5b4fc", "#67e8f9"]], nebula: ["Nebula", ["#0c0913", "#1b1429", "#c084fc", "#f0abfc"]],
  ocean: ["Ocean", ["#051216", "#0e242c", "#22d3ee", "#5eead4"]], rose: ["Rose Quartz", ["#11090c", "#22151a", "#fb7185", "#fda4af"]],
  emerald: ["Emerald", ["#06100c", "#112119", "#34d399", "#a7f3d0"]], mono: ["Monochrome", ["#0a0a0a", "#181818", "#e5e5e5", "#a3a3a3"]],
  crt: ["Retro CRT", ["#040704", "#0d160d", "#7cff6b", "#ffb000"]], glacier: ["Glacier", ["#e9eef5", "#fff", "#5b6cf0", "#0ea5e9"]],
  arctic: ["Arctic Light", ["#f1f1f3", "#fff", "#6366f1", "#06b6d4"]],
  contrast: ["High contrast", ["#000", "#0b0b0b", "#7cc4ff", "#ffe066"]],
};
function applyTheme(ui) {
  if (!ui) return;
  const root = document.documentElement;
  root.dataset.theme = ui.theme || "tide";
  root.dataset.density = ui.density || "comfortable";
  root.dataset.motion = ui.motion || "full";
  root.dataset.cards = ui.card_size || "m";
  root.style.setProperty("--r", `${ui.radius ?? 8}px`);
  root.style.fontSize = `${ui.font_scale || 100}%`;
  document.body.style.fontSize = `${13.5 * (ui.font_scale || 100) / 100}px`;
  if (ui.accent) {
    root.style.setProperty("--accent", ui.accent);
    const c = ui.accent.replace("#", ""), n = parseInt(c.length === 3 ? c.split("").map((x) => x + x).join("") : c, 16);
    const lum = (0.299 * (n >> 16) + 0.587 * ((n >> 8) & 255) + 0.114 * (n & 255)) / 255;
    root.style.setProperty("--on-accent", lum > 0.55 ? "#0b0d14" : "#ffffff");
  } else { root.style.removeProperty("--accent"); root.style.removeProperty("--on-accent"); }
}

/* ------------------------------------------------------------------ interface sounds (previews only; the app plays real ones) */
function playClipSound(id) { api("clip_sound_file", { id }).then((url) => { const a = new Audio(BASE + url); a.play().catch(() => {}); }).catch(() => {}); }
function playSound(event, pack) { api("sound_file", { event, pack }).then((url) => { const a = new Audio(BASE + url); a.play().catch(() => {}); }).catch(() => {}); }
