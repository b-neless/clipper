"use strict";
/* Clipper UI. Talks to the local Python app over /api/* and listens on /events. */

const BASE = location.pathname.endsWith("/") ? location.pathname : location.pathname.replace(/[^/]*$/, "");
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

const ICON = {
  star: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M12 3.2l2.7 5.6 6.1.8-4.5 4.2 1.1 6.1L12 17l-5.4 2.9 1.1-6.1-4.5-4.2 6.1-.8z"/></svg>',
  more: '<svg viewBox="0 0 24 24" fill="currentColor"><circle cx="5" cy="12" r="1.8"/><circle cx="12" cy="12" r="1.8"/><circle cx="19" cy="12" r="1.8"/></svg>',
  edit: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 20h4L19 9l-4-4L4 16z"/></svg>',
  folder: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"><path d="M3 6a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>',
  open: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/></svg>',
  trash: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/></svg>',
  rename: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 7V5h11v2M9.5 5v14M7 19h5M15 12h5M17.5 12v7"/></svg>',
  x: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>',
  check: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
  speaker: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M11 5L6 9H2v6h4l5 4z"/><path d="M15.5 8.5a5 5 0 0 1 0 7"/></svg>',
  muted: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M11 5L6 9H2v6h4l5 4z"/><path d="M22 9l-6 6M16 9l6 6"/></svg>',
  play: '<path d="M8 5v14l11-7z"/>',
  pause: '<path d="M7 5h4v14H7zM13 5h4v14h-4z"/>',
};

const fmt = (t, dec = 1) => {
  t = Math.max(0, t || 0);
  const m = Math.floor(t / 60), s = t - m * 60;
  return `${m}:${s.toFixed(dec).padStart(dec ? 3 + dec : 2, "0")}`;
};
const fmtLen = (s) => (s < 60 ? `${s}s` : s % 60 ? `${Math.floor(s / 60)}m ${s % 60}s` : `${s / 60}m`);
const prettyKey = (k) => (k || "").split("+").map((p) => (p.length <= 1 ? p.toUpperCase() : p[0].toUpperCase() + p.slice(1))).join(" + ");
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));

const TRACK_COLORS = { "Game & PC": "var(--t-game)", Discord: "var(--t-discord)", Mic: "var(--t-mic)" };
const APP_COLORS = ["var(--t-app)", "var(--t-app2)", "#7fd8ff", "#c6a4ff"];
function trackColor(name, i = 0) {
  return TRACK_COLORS[name] || APP_COLORS[i % APP_COLORS.length];
}

function ago(iso) {
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}
function dayLabel(iso) {
  const d = new Date(iso), today = new Date();
  const days = Math.round((new Date(today.toDateString()) - new Date(d.toDateString())) / 86400000);
  if (days === 0) return "Today";
  if (days === 1) return "Yesterday";
  return d.toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });
}

/* ------------------------------------------------------------ toasts, menus, modals */
function toast(title, sub, opts = {}) {
  const img = opts.thumb ? h("img", { src: opts.thumb }) : h("div", { class: "no-img" });
  const actions = h("div", {}, (opts.actions || []).map((a) => h("button", { class: "btn" + (a.primary ? " primary" : ""), onclick: () => { a.run(); el.remove(); } }, a.label)));
  const el = h("div", { class: "toast" + (opts.kind === "error" ? " error" : "") }, img, h("div", {}, h("div", { class: "t1" }, title), sub ? h("div", { class: "t2" }, sub) : null), actions);
  $("#toasts").append(el);
  setTimeout(() => el.remove(), opts.ms || 6000);
}
const errorToast = (e) => toast(String(e.message || e), null, { kind: "error" });

function closeLayer() { put($("#layer"), ); }
function openMenu(x, y, items) {
  closeLayer();
  const menu = h("div", { class: "menu", role: "menu" }, items.map((it) =>
    h("button", { class: it.danger ? "danger" : "", role: "menuitem", onclick: () => { closeLayer(); it.run(); } }, h("span", { html: ICON[it.icon] || "" }), it.label)));
  $("#layer").append(menu);
  const r = menu.getBoundingClientRect();
  menu.style.left = Math.min(x, innerWidth - r.width - 8) + "px";
  menu.style.top = Math.min(y, innerHeight - r.height - 8) + "px";
  setTimeout(() => document.addEventListener("mousedown", function off(e) { if (!menu.contains(e.target)) { closeLayer(); document.removeEventListener("mousedown", off); } }), 0);
}
function modal(title, text, body, actions) {
  closeLayer();
  const box = h("div", { class: "modal", role: "dialog", "aria-modal": "true" }, h("h3", {}, title), text ? h("p", {}, text) : null, body,
    actions ? h("div", { class: "actions" }, actions) : null);
  const ov = h("div", { class: "overlay", onmousedown: (e) => { if (e.target === ov) closeLayer(); } }, box);
  $("#layer").append(ov);
  return box;
}
function confirmBox(title, text, okLabel, danger) {
  return new Promise((res) => {
    modal(title, text, null, [
      h("button", { class: "btn ghost", onclick: () => { closeLayer(); res(false); } }, "Cancel"),
      h("button", { class: "btn " + (danger ? "danger" : "primary"), onclick: () => { closeLayer(); res(true); } }, okLabel),
    ]);
  });
}
function promptBox(title, value, okLabel) {
  return new Promise((res) => {
    const input = h("input", { type: "text", value, style: { width: "100%" } });
    const done = (v) => { closeLayer(); res(v); };
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") done(input.value); });
    modal(title, null, input, [h("button", { class: "btn ghost", onclick: () => done(null) }, "Cancel"), h("button", { class: "btn primary", onclick: () => done(input.value) }, okLabel)]);
    setTimeout(() => { input.focus(); input.select(); }, 0);
  });
}

/* ----------------------------------------------------------------------- state */
const S = { state: null, status: null, library: [], page: "library", filter: "all", search: "" };

async function loadState() {
  S.state = await api("state");
  S.status = S.state.status;
  renderLive();
  renderUpdate();
  renderSetup();
  if (S.page === "capture") renderCapture();
  if (S.page === "settings") renderSettings();
}
async function loadLibrary() {
  S.library = await api("library");
  $("#nav-count").textContent = S.library.length || "";
  if (S.page === "library") renderLibrary();
}

function connect() {
  const es = new EventSource(BASE + "events");
  es.onmessage = (e) => {
    const { event, data } = JSON.parse(e.data);
    if (event === "status") { S.status = data; renderLive(); if (S.page === "capture") liveCapture(); }
    else if (event === "state") loadState();
    else if (event === "library") loadLibrary();
    else if (event === "saving") { $("#live-label").textContent = `Saving ${data.game}...`; }
    else if (event === "clip_saved") onClipSaved(data);
    else if (event === "export") Ed.onExport(data);
    else if (event === "update") { S.state.update = data; renderUpdate(); }
    else if (event === "toast") toast(data.text, null, { kind: data.kind });
  };
}

function onClipSaved({ entries, game }) {
  const rib = $("#ribbon");
  rib.classList.add("flash");
  setTimeout(() => rib.classList.remove("flash"), 450);
  loadLibrary();
  if (!entries || !entries.length) return toast("Nothing to save yet", "The recording just started - try again in a second.", { kind: "error" });
  const first = entries[0];
  const extra = entries.length > 1 ? `, ${entries.length} videos` : "";
  setTimeout(() => toast(`Saved ${fmtLen(Math.round(first.duration || 0))} from ${game}`, `${first.title}${extra}`, {
    thumb: `${BASE}thumb/${first.id}.jpg?t=${Date.now()}`,
    actions: [{ label: "Edit", primary: true, run: () => openEditor(first.id) }],
  }), 400);
}

/* -------------------------------------------------------------------- navigation */
function showPage(page) {
  if (S.page === "editor" && page !== "editor") Ed.close();
  S.page = page;
  $$("[data-page]").forEach((el) => (el.hidden = el.dataset.page !== page));
  $$(".nav").forEach((b) => b.classList.toggle("on", b.dataset.nav === page));
  if (page === "library") renderLibrary();
  if (page === "capture") renderCapture();
  if (page === "settings") renderSettings();
}
$$(".nav").forEach((b) => b.addEventListener("click", () => showPage(b.dataset.nav)));

/* ---------------------------------------------------------------------- sidebar */
function describeSources(st) {
  const src = st.sources || [];
  const screens = src.filter((s) => s.kind === "screen");
  const wins = src.filter((s) => s.kind === "window");
  const parts = [];
  if (screens.length === 1) parts.push(screens[0].label);
  else if (screens.length) parts.push(`${screens.length} screens`);
  wins.forEach((w) => parts.push(w.label));
  return parts.join(" + ") || "nothing";
}

function renderLive() {
  const st = S.status, state = S.state;
  if (!st || !state) return;
  const live = $("#live");
  const recording = st.recording && st.sources.some((s) => s.state === "recording");
  live.classList.toggle("rec", recording);
  let label;
  if (!state.ffmpeg.found) label = "FFmpeg is needed to record";
  else if (!state.booted) label = state.setup_message || "Starting up";
  else if (!st.recording) label = "Paused";
  else if (!recording) label = st.sources.find((s) => s.detail)?.detail || "Starting recording";
  else label = `Recording ${describeSources(st)}`;
  if (!st.saving) $("#live-label").textContent = label;
  const tog = $("#rec-toggle");
  tog.hidden = !state.booted || !state.ffmpeg.found;
  tog.textContent = st.recording ? "Pause" : "Record";

  const clip = st.clip_seconds || state.settings.clip_seconds;
  const bars = Math.min(clip, 40);
  const buffered = Math.max(0, ...st.sources.map((s) => s.buffered || 0));
  const filled = Math.round((buffered / clip) * bars);
  const rib = $("#ribbon");
  if (rib.children.length !== bars) put(rib, ...Array.from({ length: bars }, () => h("i")));
  [...rib.children].forEach((b, i) => {
    const on = i >= bars - filled;
    b.className = on ? (i === bars - 1 && recording ? "head" : "on") : "";
  });
  $("#ribbon-left").textContent = `${fmtLen(clip)} ago`;

  const lt = $("#live-tracks");
  const tracks = st.tracks || [];
  if (lt.children.length !== tracks.length || [...lt.children].some((c, i) => c.dataset.id !== tracks[i].id)) {
    put(lt, ...tracks.map((t, i) => h("div", { class: "lt", "data-id": t.id, style: { "--c": trackColor(t.name, i) } }, h("span", {}, t.name), h("div", { class: "bar" }, h("b")))));
  }
  tracks.forEach((t, i) => {
    const row = lt.children[i];
    row.classList.toggle("off", t.state !== "ok");
    row.title = t.detail || "";
    $("b", row).style.width = `${Math.round(Math.min(1, t.level * 1.6) * 100)}%`;
  });
  const btn = $("#clip-btn");
  btn.disabled = !recording;
  $("#clip-text").textContent = `Save last ${fmtLen(clip)}`;
  $("#clip-key").textContent = prettyKey(state.settings.hotkey);
}
$("#clip-btn").addEventListener("click", () => api("clip_now").catch(errorToast));
$("#rec-toggle").addEventListener("click", () => api("set_recording", { on: !S.status.recording }).catch(errorToast));

function renderUpdate() {
  const u = S.state?.update;
  $("#update-box").hidden = !(u && u.available);
  if (u && u.available) $("#update-msg").textContent = u.message || "";
}
$("#update-restart").addEventListener("click", () => api("restart"));

function renderSetup() {
  let el = $("#setup");
  if (S.state.ffmpeg.found) { el?.remove(); return; }
  const preview = S.state.platform !== "windows";
  if (!el) { el = h("div", { class: "setup", id: "setup" }); document.body.append(el); }
  const busy = !!S.state.setup_message && S.state.booted === false;
  put(el, h("div", { class: "card" },
    h("h1", {}, "One more thing to install"),
    h("p", {}, "Clipper uses FFmpeg, a free video tool, to record and export. It's not on this PC yet."),
    preview ? h("p", {}, "Install it with your package manager, then reopen Clipper.") :
      h("div", {}, h("button", { class: "btn rec", disabled: busy, onclick: () => api("install_ffmpeg").then(loadState).catch(errorToast) }, busy ? "Installing FFmpeg..." : "Install FFmpeg"),
        h("p", { style: { marginTop: "16px", fontSize: "13px" } }, "Or run ", h("code", {}, "winget install Gyan.FFmpeg"), " in a terminal and restart Clipper."))));
}

/* ---------------------------------------------------------------------- library */
$("#lib-search").addEventListener("input", (e) => { S.search = e.target.value.toLowerCase(); renderLibrary(); });
$("#lib-folder").addEventListener("click", () => api("show_in_folder").catch(errorToast));

function renderLibrary() {
  const all = S.library;
  const games = {};
  all.forEach((c) => (games[c.game] = (games[c.game] || 0) + 1));
  const favs = all.filter((c) => c.favorite).length, edits = all.filter((c) => c.kind === "edit").length;
  const chip = (key, label, n) => h("button", { class: "chip" + (S.filter === key ? " on" : ""), onclick: () => { S.filter = key; renderLibrary(); } }, label, h("b", {}, n));
  put($("#lib-chips"), 
    chip("all", "All clips", all.length),
    favs ? chip("fav", "Favorites", favs) : null,
    edits ? chip("edit", "Edits", edits) : null,
    ...Object.entries(games).sort((a, b) => b[1] - a[1]).map(([g, n]) => chip("game:" + g, g, n)),
  );
  let list = all;
  if (S.filter === "fav") list = list.filter((c) => c.favorite);
  else if (S.filter === "edit") list = list.filter((c) => c.kind === "edit");
  else if (S.filter.startsWith("game:")) list = list.filter((c) => c.game === S.filter.slice(5));
  if (S.search) list = list.filter((c) => (c.title + " " + c.game).toLowerCase().includes(S.search));

  const empty = $("#lib-empty");
  empty.hidden = list.length > 0;
  if (!all.length) {
    const key = S.state ? prettyKey(S.state.settings.hotkey) : "F9";
    put(empty, h("h2", {}, "No clips yet"), h("p", {}, "Start a game and press ", h("kbd", {}, key), " right after something good happens. The last ",
      S.state ? fmtLen(S.state.settings.clip_seconds) : "30s", " land here, ready to edit."));
  } else if (!list.length) {
    put(empty, h("h2", {}, "No matching clips"), h("p", {}, "Try another search or pick All clips."));
  }
  const grid = $("#lib-grid");
  const items = [];
  let day = null;
  for (const c of list) {
    const d = dayLabel(c.created);
    if (d !== day) { items.push(h("div", { class: "day" }, d)); day = d; }
    items.push(clipCard(c));
  }
  put(grid, ...items);
}

function clipCard(c) {
  const img = h("img", { src: `${BASE}thumb/${c.id}.jpg`, loading: "lazy", alt: "" });
  img.onerror = () => { if (!img.dataset.retry) { img.dataset.retry = 1; setTimeout(() => (img.src = `${BASE}thumb/${c.id}.jpg?r=${Date.now()}`), 1500); } };
  const vid = h("video", { loop: true, preload: "none", playsinline: true });
  vid.muted = true;
  let timer;
  const star = h("button", { class: "star" + (c.favorite ? " on" : ""), title: c.favorite ? "Remove from favorites" : "Add to favorites", html: ICON.star,
    onclick: (e) => { e.stopPropagation(); api("favorite", { id: c.id, value: !c.favorite }).then(loadLibrary).catch(errorToast); } });
  const tracks = (c.tracks || []).filter((t) => t !== "Mixed audio");
  const card = h("article", { class: "clip", tabindex: "0", title: c.title,
      onclick: () => openEditor(c.id),
      onkeydown: (e) => { if (e.key === "Enter") openEditor(c.id); },
      onmouseenter: () => { timer = setTimeout(() => { vid.src = `${BASE}media/${c.id}`; vid.play().then(() => vid.classList.add("playing")).catch(() => {}); }, 380); },
      onmouseleave: () => { clearTimeout(timer); vid.pause(); vid.classList.remove("playing"); vid.removeAttribute("src"); vid.load(); } },
    h("div", { class: "thumb" }, img, vid,
      c.kind === "edit" ? h("span", { class: "tag edit" }, "Edit") : c.group ? h("span", { class: "tag" }, c.source) : null,
      star, h("span", { class: "dur" }, fmt(c.duration, 0))),
    h("div", { class: "meta" },
      h("div", { class: "title" }, c.title),
      h("div", { class: "sub" }, h("span", {}, c.game),
        tracks.length ? h("span", { class: "track-dots", title: tracks.join(", ") }, tracks.map((t, i) => h("i", { style: { "--c": trackColor(t, i) } }))) : null,
        h("span", { class: "ago" }, ago(c.created)))),
    h("button", { class: "more", title: "More", html: ICON.more, onclick: (e) => { e.stopPropagation(); const r = e.currentTarget.getBoundingClientRect(); clipMenu(c, r.right - 180, r.bottom + 4); } }),
  );
  card.addEventListener("contextmenu", (e) => { e.preventDefault(); clipMenu(c, e.clientX, e.clientY); });
  return card;
}

function clipMenu(c, x, y) {
  openMenu(x, y, [
    { label: "Edit", icon: "edit", run: () => openEditor(c.id) },
    { label: "Rename", icon: "rename", run: async () => { const t = await promptBox("Rename clip", c.title, "Rename"); if (t) api("rename", { id: c.id, title: t }).then(loadLibrary).catch(errorToast); } },
    { label: "Show in folder", icon: "folder", run: () => api("show_in_folder", { id: c.id }).catch(errorToast) },
    { label: "Open in video player", icon: "open", run: () => api("open_clip", { id: c.id }).catch(errorToast) },
    { label: "Delete", icon: "trash", danger: true, run: async () => {
      if (await confirmBox("Delete this clip?", `"${c.title}" goes to the Recycle Bin, so you can still get it back.`, "Delete", true))
        api("delete", { id: c.id }).then(loadLibrary).catch(errorToast);
    } },
  ]);
}

/* ---------------------------------------------------------------------- capture */
let captureTimer = null;
async function saveSettings(patch) {
  try {
    S.state = await api("save_settings", { patch });
    renderLive();
    if (S.page === "capture") renderCapture();
    if (S.page === "settings") renderSettings();
    return true;
  } catch (e) { errorToast(e); if (S.page === "settings") renderSettings(); return false; }
}

function stateText(sourceId) {
  const s = (S.status?.sources || []).find((x) => x.id === sourceId);
  if (!s) return ["", ""];
  if (s.state === "recording") return ["recording", "Recording"];
  if (s.state === "waiting") return ["waiting", "Waiting for it to open"];
  if (s.state === "error") return ["error", s.detail || "Problem - retrying"];
  return ["", "Starting"];
}

function renderCapture() {
  if (!S.state) return;
  const st = S.state, set = st.settings;
  const notes = [];
  if (st.platform !== "windows") notes.push(h("div", { class: "note" }, h("span", {}, h("b", {}, "Preview mode. "), "This isn't Windows, so Clipper records test pictures and tones instead of your screen.")));
  if (st.ffmpeg.found && !st.ffmpeg.windows) notes.push(h("div", { class: "note" }, h("span", {}, h("b", {}, "Recording single windows needs a newer FFmpeg (8.1+). "), "Screens work as they are."),
    h("button", { class: "btn", onclick: () => api("install_ffmpeg").catch(errorToast) }, "Update FFmpeg")));
  if (!st.per_app_audio) notes.push(h("div", { class: "note" }, h("span", {}, h("b", {}, "Separate Discord audio needs Windows 10 version 2004 or newer. "), "Game and voice chat are recorded together on this PC.")));
  put($("#cap-notes"), ...notes);

  // screens
  const screens = st.screens.length ? st.screens : set.screens.map((i) => ({ index: i, label: `Screen ${i + 1}` }));
  put($("#cap-screens"), ...screens.map((sc) => {
    const on = set.screens.includes(sc.index);
    const [cls, txt] = on ? stateText(`screen-${sc.index}`) : ["", ""];
    return h("button", { class: "screen" + (on ? " on" : ""), "data-screen": sc.index, "aria-pressed": on, onclick: () => {
        const next = on ? set.screens.filter((i) => i !== sc.index) : [...set.screens, sc.index];
        if (!next.length && !set.windows.length) return toast("Keep at least one screen or window", "Clipper needs something to record.", { kind: "error" });
        saveSettings({ screens: next });
      } },
      h("div", { class: "shot" }, h("img", { src: `${BASE}live/screen/${sc.index}.jpg?t=${Date.now()}`, alt: "" })),
      h("div", { class: "row" }, h("span", { class: "check", html: ICON.check }), h("b", {}, sc.label),
        sc.width ? h("span", { class: "res" }, `${sc.width} × ${sc.height}`) : null,
        h("span", { class: "rec-state state " + cls, "data-state": `screen-${sc.index}` }, txt)));
  }));

  // windows
  const winRows = set.windows.map((w) => {
    const id = "window-" + w.exe.replace(/[^\w\- .]+/g, " ").replace(/\s+/g, " ").trim().replace(/[ .]+$/, "");
    const [cls, txt] = stateText(id);
    return h("div", { class: "row-item", style: { "--c": "var(--raise-2)" } }, h("span", { class: "stripe" }),
      h("div", {}, h("div", { class: "name" }, w.title || w.exe), h("div", { class: "desc" }, w.exe)),
      h("div", { class: "controls" }, h("span", { class: "rec-state " + cls, "data-state": id }, txt),
        h("button", { class: "icon-btn", title: "Stop recording this window", html: ICON.x, onclick: () => {
          const next = set.windows.filter((x) => x.exe !== w.exe);
          if (!next.length && !set.screens.length) return toast("Keep at least one screen or window", null, { kind: "error" });
          saveSettings({ windows: next });
        } })));
  });
  put($("#cap-windows"), ...(winRows.length ? winRows : [h("p", { class: "muted-note" }, "No windows yet. Add one to record a single game or app.")]));
  $("#add-window").disabled = !st.ffmpeg.windows;

  // audio tracks
  const rows = [];
  const track = (id, name, desc, key, extra, i) => {
    const on = key ? set[key] : true;
    return h("div", { class: "row-item" + (on ? "" : " off"), style: { "--c": trackColor(name, i) } }, h("span", { class: "stripe" }),
      h("div", {}, h("div", { class: "name" }, name), h("div", { class: "desc" }, desc)),
      h("div", { class: "controls" }, extra, h("div", { class: "meter", title: "Live level" }, h("b", { "data-meter": id })),
        key ? h("label", { class: "switch", title: on ? "Turn off" : "Turn on" }, h("input", { type: "checkbox", checked: on, "aria-label": name, onchange: (e) => saveSettings({ [key]: e.target.checked }) }), h("span")) : null));
  };
  rows.push(track("game", "Game & PC", st.per_app_audio ? "Everything you hear except Discord" : "Everything you hear", "audio_game"));
  if (st.per_app_audio) rows.push(track("discord", "Discord", "Voice chat and sounds from Discord", "audio_discord"));
  const micSel = h("select", { "aria-label": "Microphone", onchange: (e) => saveSettings({ mic_device: e.target.value }) }, h("option", { value: "" }, "Windows default mic"));
  if (set.mic_device) micSel.append(h("option", { value: set.mic_device }, set.mic_device));
  micSel.value = set.mic_device;
  api("microphones").then((mics) => {
    put(micSel, h("option", { value: "" }, "Windows default mic"), ...mics.map((m) => h("option", { value: m }, m)));
    micSel.value = set.mic_device;
  }).catch(() => {});
  rows.push(track("mic", "Mic", "Your microphone", "audio_mic", micSel));
  set.audio_apps.forEach((a, i) => rows.push(track("app:" + a.exe, a.name, `Only sound from ${a.exe}`, null,
    h("button", { class: "icon-btn", title: "Remove this track", html: ICON.x, onclick: () => saveSettings({ audio_apps: set.audio_apps.filter((x) => x.exe !== a.exe) }) }), i)));
  put($("#cap-tracks"), ...rows);
  $("#add-app-track").disabled = !st.per_app_audio;
  liveCapture();

  clearInterval(captureTimer);
  captureTimer = setInterval(() => {
    if (S.page !== "capture") return clearInterval(captureTimer);
    $$("#cap-screens img").forEach((img, i) => { const idx = img.closest("[data-screen]").dataset.screen; img.src = `${BASE}live/screen/${idx}.jpg?t=${Date.now()}`; });
  }, 4000);
}

function liveCapture() {
  for (const t of S.status?.tracks || []) {
    const m = $(`[data-meter="${CSS.escape(t.id)}"]`);
    if (m) m.style.width = `${Math.round(Math.min(1, t.level * 1.6) * 100)}%`;
  }
  $$("[data-state]").forEach((el) => {
    const [cls, txt] = stateText(el.dataset.state);
    el.className = "rec-state " + cls;
    el.textContent = txt;
  });
}

$("#screens-refresh").addEventListener("click", async () => { await api("screens", { refresh: true }); loadState(); });
$("#add-window").addEventListener("click", async () => {
  const list = h("div", { class: "list" }, h("p", { class: "muted-note" }, "Looking for open windows..."));
  modal("Add a window", "Pick the game or app to record. Only that window is recorded.", list, [h("button", { class: "btn ghost", onclick: closeLayer }, "Cancel")]);
  try {
    const wins = await api("windows");
    const have = new Set(S.state.settings.windows.map((w) => w.exe.toLowerCase()));
    const items = wins.filter((w) => !have.has(w.exe.toLowerCase())).map((w) => h("button", { class: "pick", onclick: () => { closeLayer(); saveSettings({ windows: [...S.state.settings.windows, { exe: w.exe, title: w.title }] }); } },
      h("div", { class: "pv" }, w.minimized ? "Minimized" : h("img", { src: `${BASE}live/window/${w.hwnd}.jpg`, alt: "", onerror: (e) => e.target.replaceWith(w.exe.slice(0, 1).toUpperCase()) })),
      h("div", {}, h("b", {}, w.title), h("span", {}, `${w.exe}, ${w.width} × ${w.height}`))));
    put(list, ...(items.length ? items : [h("p", { class: "muted-note" }, "No other windows are open.")]));
  } catch (e) { put(list, h("p", {}, String(e.message))); }
});
$("#add-app-track").addEventListener("click", async () => {
  const list = h("div", { class: "list" }, h("p", { class: "muted-note" }, "Looking for running apps..."));
  modal("Add an app as its own track", "Its sound gets a separate track, like Discord does. It's still in Game & PC too.", list, [h("button", { class: "btn ghost", onclick: closeLayer }, "Cancel")]);
  try {
    const apps = await api("running_apps");
    const have = new Set(S.state.settings.audio_apps.map((a) => a.exe.toLowerCase()));
    const items = apps.filter((a) => !have.has(a.exe.toLowerCase())).map((a) => h("button", { class: "pick simple", onclick: () => { closeLayer(); saveSettings({ audio_apps: [...S.state.settings.audio_apps, a] }); } },
      h("div", {}, h("b", {}, a.name), h("span", {}, a.exe))));
    put(list, ...(items.length ? items : [h("p", { class: "muted-note" }, "No other apps with windows are running.")]));
  } catch (e) { put(list, h("p", {}, String(e.message))); }
});

/* ---------------------------------------------------------------------- settings */
const KEY_NAMES = { ArrowUp: "up", ArrowDown: "down", ArrowLeft: "left", ArrowRight: "right" };
function keyFromEvent(e) {
  const c = e.code;
  if (/^F\d{1,2}$/.test(c)) return c;
  if (/^Key[A-Z]$/.test(c)) return c.slice(3);
  if (/^Digit\d$/.test(c)) return c.slice(5);
  if (/^Numpad\d$/.test(c)) return c;
  if (KEY_NAMES[c]) return KEY_NAMES[c];
  if (["Insert", "Delete", "Home", "End", "PageUp", "PageDown", "Pause", "ScrollLock", "Backquote", "Minus", "Equal", "BracketLeft", "BracketRight",
    "Semicolon", "Quote", "Comma", "Period", "Slash", "Backslash", "NumpadMultiply", "NumpadAdd", "NumpadSubtract", "NumpadDecimal", "NumpadDivide", "Space", "Tab"].includes(c)) return c.toLowerCase();
  return null;
}

let keyError = "";
function renderSettings() {
  if (!S.state) return;
  const st = S.state, s = st.settings, ch = st.choices;
  const row = (label, hint, ...ctl) => h("div", { class: "set-row" }, h("div", { class: "lbl" }, label, hint ? h("small", {}, hint) : null), h("div", { class: "ctl" }, ctl));
  const seg = (key, options, current) => h("div", { class: "seg", role: "group" }, options.map(([val, label, small]) =>
    h("button", { class: String(current) === String(val) ? "on" : "", "aria-pressed": String(current) === String(val), onclick: () => saveSettings({ [key]: val }) }, label, small ? h("small", {}, small) : null)));
  const toggle = (key, label, disabled) => h("label", { class: "switch" }, h("input", { type: "checkbox", checked: s[key], disabled, "aria-label": label, onchange: (e) => saveSettings({ [key]: e.target.checked }) }), h("span"));

  const kb = h("button", { class: "keybind", title: "Click, then press the keys you want" }, prettyKey(s.hotkey));
  kb.addEventListener("click", () => {
    kb.classList.add("listening");
    kb.textContent = "Press your keys...";
    const onKey = (e) => {
      e.preventDefault(); e.stopPropagation();
      if (e.key === "Escape") return stop();
      if (["Control", "Shift", "Alt", "Meta"].includes(e.key)) return;
      const key = keyFromEvent(e);
      if (!key) { keyError = "That key can't be used. Try an F key or a combo like Ctrl + Shift + C."; return stop(); }
      const mods = [e.ctrlKey && "ctrl", e.altKey && "alt", e.shiftKey && "shift"].filter(Boolean);
      if (!mods.length && /^([A-Z0-9]|space|tab|backquote|minus|equal|comma|period|slash|semicolon|quote)$/.test(key)) {
        keyError = "On its own, that key would stop working while you type. Add Ctrl, Alt or Shift.";
        return stop();
      }
      keyError = "";
      stop();
      saveSettings({ hotkey: [...mods, key].join("+") }).then((ok) => { if (!ok) keyError = "That key is taken by another app. Pick another one."; renderSettings(); });
    };
    const stop = () => { window.removeEventListener("keydown", onKey, true); renderSettings(); };
    window.addEventListener("keydown", onKey, true);
  });

  const lengths = ch.clip_lengths.map((v) => [v, fmtLen(v)]);
  const custom = h("input", { type: "number", class: "custom-len", min: 5, max: 600, value: s.clip_seconds, "aria-label": "Custom length in seconds",
    onchange: (e) => saveSettings({ clip_seconds: clamp(parseInt(e.target.value, 10) || 30, 5, 600) }) });
  const encoders = st.ffmpeg.encoders || [];
  const best = encoders[0]?.label || "CPU";
  const encSel = h("select", { "aria-label": "Video encoder", onchange: (e) => saveSettings({ encoder: e.target.value }) },
    h("option", { value: "auto" }, `Automatic (${best})`), encoders.map((e) => h("option", { value: e.id }, e.label)));
  encSel.value = s.encoder;
  const u = st.update || {};
  const updText = u.dev ? "This folder is a developer copy (git), so it doesn't update itself. Use git pull."
    : u.error ? u.error
    : u.available ? `New version ready: ${u.message}`
    : u.latest ? `You're on the newest version (${u.current}).` : `Version ${u.current}. Checks GitHub (${u.repo}) for new commits.`;

  put($("#settings"), 
    h("h2", {}, "Clipping"),
    row("Clip hotkey", "Works while you're in a game", kb, keyError || st.hotkey_error ? h("div", { class: "err" }, keyError || st.hotkey_error) : null),
    row("Clip length", "How far back each clip goes", seg("clip_seconds", lengths, s.clip_seconds), h("span", { class: "muted-note" }, "or"), custom, h("span", { class: "muted-note" }, "seconds")),
    row("Sound when a clip is saved", null, toggle("clip_sound", "Sound when a clip is saved")),
    h("h2", {}, "Video"),
    row("Quality", "Higher looks sharper and makes bigger files", seg("quality", Object.entries(ch.quality).map(([k, v]) => [k, k[0].toUpperCase() + k.slice(1), `${v} Mbps`]), s.quality)),
    row("Frame rate", null, seg("fps", ch.fps.map((f) => [f, `${f} fps`]), s.fps)),
    row("Resolution", "Lower saves space; Native keeps your screen's size", seg("resolution", ch.resolutions.map((r) => [r, r === "native" ? "Native" : `${r}p`]), s.resolution)),
    row("Encoder", "Your graphics card does the work, so games don't slow down", encSel),
    h("h2", {}, "Storage"),
    row("Clips folder", null, h("span", { class: "path", title: s.clips_dir }, s.clips_dir),
      h("button", { class: "btn", onclick: async () => { const p = await api("pick_folder").catch(errorToast); if (p) saveSettings({ clips_dir: p }); } }, "Change"),
      h("button", { class: "btn ghost", onclick: () => api("show_in_folder").catch(errorToast) }, "Open")),
    h("h2", {}, "App"),
    row("Start recording when Clipper opens", null, toggle("record_on_start", "Start recording when Clipper opens")),
    row("Open Clipper when Windows starts", "Opens minimized", toggle("start_with_windows", "Open Clipper when Windows starts", st.platform !== "windows")),
    row("Update automatically", "New changes pushed to GitHub install the next time Clipper opens",
      toggle("auto_update", "Update automatically"),
      h("button", { class: "btn", onclick: async (e) => { e.target.disabled = true; e.target.textContent = "Checking..."; S.state.update = await api("check_update").catch(errorToast) || S.state.update; renderSettings(); renderUpdate(); } }, "Check now"),
      u.available ? h("button", { class: "btn primary", onclick: () => api("restart") }, "Restart to update") : null,
      h("div", { class: "muted-note", style: { width: "100%" } }, updText)),
  );
}

/* ======================================================================= EDITOR */
const Ed = {
  active: false, id: null, a: null, D: 1, pieces: [], inT: 0, outT: 1, tracks: [], texts: [], exp: null, sel: null,
  hist: [], fut: [], gen: 0, zoom: 1, playing: false, loop: false, job: null, ctx: null, gains: [], audios: [], W: 0, saveAs: "",
};
const video = $("#ed-video");
const LANE = { ruler: 28, video: 64, text: 34, audio: 54 };

function defaultExport() { return { resolution: "source", quality: "high", fps: "source", aspect: "original", crop_x: 0.5, audio: "mix" }; }

async function openEditor(id) {
  closeLayer();
  showPage("editor");
  Ed.close();
  Ed.active = true;
  Ed.id = id;
  $("#ed-screen").classList.add("loading");
  put($("#tl-canvas"), h("div", { class: "loading", style: { height: "200px" } }, "Getting the clip ready..."));
  put($("#tl-heads"), );
  let a;
  try { a = await api("editor_load", { id }); } catch (e) { errorToast(e); showPage("library"); return; }
  if (Ed.id !== id) return;
  Ed.a = a;
  Ed.D = a.duration;
  Ed.pieces = [{ a: 0, b: a.duration, off: false }];
  Ed.inT = 0; Ed.outT = a.duration;
  Ed.tracks = a.tracks.map((t, i) => ({ index: t.index, name: t.name, file: t.file, peaks: t.peaks, color: trackColor(t.name, i), volume: 1, muted: false, mutes: [] }));
  Ed.texts = []; Ed.exp = defaultExport(); Ed.sel = null; Ed.hist = []; Ed.fut = []; Ed.job = null; Ed.zoom = 1;
  Ed.saveAs = `${a.title} edit`;
  try { const saved = JSON.parse(localStorage.getItem("edit:" + id) || "null"); if (saved && Math.abs(saved.D - a.duration) < 0.05) Ed.restore(saved.snap); } catch { /* fresh edit */ }
  $("#t-zoom").value = 1;
  $("#ed-title").value = a.title;
  video.src = `${BASE}media/${id}`;
  Ed.audios = Ed.tracks.map((t) => { const au = new Audio(`${BASE}cache/${id}/${t.file}`); au.preload = "auto"; return au; });
  video.onloadedmetadata = () => { fitVideo(); };
  $("#ed-screen").classList.remove("loading");
  buildTimeline();
  renderInspector("export");
  const gen = ++Ed.gen;
  requestAnimationFrame(() => frame(gen));
}

Ed.close = function () {
  if (!Ed.active) return;
  pause();
  Ed.active = false;
  Ed.audios.forEach((au) => { au.pause(); au.removeAttribute("src"); au.load(); });
  Ed.audios = []; Ed.gains = [];
  if (Ed.ctx) { Ed.ctx.close().catch(() => {}); Ed.ctx = null; }
  video.removeAttribute("src"); video.load();
};

Ed.snapshot = () => JSON.stringify({ pieces: Ed.pieces, inT: Ed.inT, outT: Ed.outT, texts: Ed.texts, exp: Ed.exp,
  tracks: Ed.tracks.map((t) => ({ index: t.index, volume: t.volume, muted: t.muted, mutes: t.mutes })) });
Ed.restore = (snap) => {
  const s = JSON.parse(snap);
  Ed.pieces = s.pieces; Ed.inT = s.inT; Ed.outT = s.outT; Ed.texts = s.texts; Ed.exp = { ...defaultExport(), ...s.exp };
  s.tracks.forEach((st) => { const t = Ed.tracks.find((x) => x.index === st.index); if (t) Object.assign(t, st); });
};
function edit(fn, opts = {}) {
  Ed.hist.push(opts.before || Ed.snapshot());
  if (Ed.hist.length > 200) Ed.hist.shift();
  Ed.fut = [];
  if (fn) fn();
  changed();
}
function changed() {
  try { localStorage.setItem("edit:" + Ed.id, JSON.stringify({ D: Ed.D, snap: Ed.snapshot() })); } catch { /* storage unavailable */ }
  renderTL();
  if (!$("#insp").contains(document.activeElement)) renderInspector();
  updateTools();
}
function undo() { if (!Ed.hist.length) return; Ed.fut.push(Ed.snapshot()); Ed.restore(Ed.hist.pop()); Ed.sel = null; changed(); buildHeads(); }
function redo() { if (!Ed.fut.length) return; Ed.hist.push(Ed.snapshot()); Ed.restore(Ed.fut.pop()); Ed.sel = null; changed(); buildHeads(); }

function keptSegs() {
  const out = [];
  for (const p of Ed.pieces) {
    if (p.off) continue;
    const a = Math.max(p.a, Ed.inT), b = Math.min(p.b, Ed.outT);
    if (b - a > 0.04) {
      const last = out[out.length - 1];
      if (last && Math.abs(last[1] - a) < 0.001) last[1] = b; else out.push([a, b]);
    }
  }
  return out;
}
const finalLength = () => keptSegs().reduce((s, [a, b]) => s + b - a, 0);
const isKept = (t) => keptSegs().some(([a, b]) => t >= a && t < b);

/* ---- playback */
function ensureAudio() {
  if (Ed.ctx || !window.AudioContext) return;
  try {
    Ed.ctx = new AudioContext();
    Ed.gains = Ed.audios.map((au) => { const g = Ed.ctx.createGain(); Ed.ctx.createMediaElementSource(au).connect(g).connect(Ed.ctx.destination); return g; });
  } catch { Ed.ctx = null; Ed.gains = []; }
}
function setGain(i, g) {
  if (Ed.gains[i]) Ed.gains[i].gain.value = g; else if (Ed.audios[i]) Ed.audios[i].volume = clamp(g, 0, 1);
}
function seek(t) {
  t = clamp(t, 0, Ed.D);
  video.currentTime = t;
  Ed.audios.forEach((au) => { try { au.currentTime = t; } catch { /* not loaded yet */ } });
  if (!Ed.playing) drawPlayhead(t);
}
async function play() {
  const segs = keptSegs();
  if (!segs.length) return toast("Everything is cut", "Restore a part to play it.", { kind: "error" });
  ensureAudio();
  if (Ed.ctx?.state === "suspended") Ed.ctx.resume();
  const t = video.currentTime;
  if (!segs.some(([a, b]) => t >= a && t < b - 0.05)) seek((segs.find(([a]) => a > t) || segs[0])[0]);
  Ed.playing = true;
  setPlayIcon();
  try { await video.play(); } catch { /* interrupted */ }
  Ed.audios.forEach((au) => { au.currentTime = video.currentTime; au.play().catch(() => {}); });
}
function pause() {
  Ed.playing = false;
  video.pause();
  Ed.audios.forEach((au) => au.pause());
  setPlayIcon();
}
function setPlayIcon() { $("#tp-play-icon").innerHTML = Ed.playing ? ICON.pause : ICON.play; }

function frame(gen) {
  if (!Ed.active || gen !== Ed.gen) return;
  let t = video.currentTime;
  if (Ed.playing) {
    const segs = keptSegs();
    if (!segs.some(([a, b]) => t >= a - 0.02 && t < b)) {
      const next = segs.find(([a]) => a > t);
      if (next) { seek(next[0]); t = next[0]; }
      else if (Ed.loop && segs.length) { seek(segs[0][0]); t = segs[0][0]; }
      else { pause(); t = Math.min(t, Ed.outT); seek(t); }
    }
  }
  Ed.tracks.forEach((tr, i) => {
    const muted = tr.muted || tr.mutes.some(([a, b]) => t >= a && t < b);
    setGain(i, muted ? 0 : tr.volume);
    const au = Ed.audios[i];
    if (Ed.playing && au && au.readyState > 1 && Math.abs(au.currentTime - t) > 0.15) au.currentTime = t;
  });
  drawPlayhead(t);
  requestAnimationFrame(() => frame(gen));
}

function drawPlayhead(t) {
  $("#tp-time").textContent = fmt(t);
  const ph = $("#tl-playhead");
  if (ph) ph.style.left = xOf(t) + "px";
  $("#ed-veil").hidden = isKept(t) || !Ed.a;
  renderTextLayer(t);
  if (Ed.playing) {
    const sc = $("#tl-scroll"), x = xOf(t);
    if (x > sc.scrollLeft + sc.clientWidth - 40 || x < sc.scrollLeft) sc.scrollLeft = x - 80;
  }
}

/* ---- video box sizing, text preview, vertical crop */
function fitVideo() {
  const wrap = $("#ed-screen");
  const vw = video.videoWidth || 16, vh = video.videoHeight || 9;
  const s = Math.min((wrap.clientWidth - 2) / vw, (wrap.clientHeight - 2) / vh);
  video.style.width = Math.floor(vw * s) + "px";
  video.style.height = Math.floor(vh * s) + "px";
  renderCrop();
  renderTextLayer(video.currentTime);
}
addEventListener("resize", () => { if (Ed.active) { fitVideo(); buildTimeline(); } });

function frameRect() {
  const w = video.clientWidth, hgt = video.clientHeight;
  if (Ed.exp?.aspect === "vertical") {
    const cw = hgt * 9 / 16;
    return { x: (w - cw) * Ed.exp.crop_x, w: cw, h: hgt };
  }
  return { x: 0, w, h: hgt };
}
const FONT_CSS = { bold: "Arial, sans-serif", impact: "Impact, 'Arial Black', sans-serif", clean: "'Segoe UI', sans-serif" };
function renderTextLayer(t) {
  const layer = $("#ed-text-layer");
  if (!Ed.active || !Ed.a) return put(layer, );
  const r = frameRect();
  layer.style.left = r.x + "px"; layer.style.width = r.w + "px"; layer.style.right = "auto";
  const items = Ed.texts.filter((x) => t >= x.start && t < x.end && x.text.trim());
  put(layer, ...items.map((x) => {
    let size = Math.min(r.w, r.h) * x.size / 100;
    const longest = Math.max(...x.text.split("\n").map((l) => l.length), 1);
    size = Math.min(size, (0.92 * r.w) / (0.58 * longest));
    const pos = x.pos === "top" ? { top: "7%" } : x.pos === "center" ? { top: "50%", transform: "translateY(-50%)" } : { bottom: "12%" };
    return h("div", { style: { ...pos, fontSize: size + "px", fontFamily: FONT_CSS[x.font] || FONT_CSS.bold, color: x.color || "#fff",
      webkitTextStroke: `${Math.max(2, size / 14)}px rgba(0,0,0,.85)`, paintOrder: "stroke fill" } }, x.text);
  }));
}
function renderCrop() {
  const box = $("#ed-crop");
  box.hidden = Ed.exp?.aspect !== "vertical";
  if (box.hidden) return;
  const r = frameRect();
  box.style.left = r.x + "px"; box.style.width = r.w + "px";
}
$("#ed-crop").addEventListener("mousedown", (e) => {
  e.preventDefault();
  const before = Ed.snapshot(), startX = e.clientX, start = Ed.exp.crop_x;
  const room = video.clientWidth - frameRect().w;
  const move = (ev) => { Ed.exp.crop_x = clamp(start + (ev.clientX - startX) / Math.max(room, 1), 0, 1); renderCrop(); renderTextLayer(video.currentTime); };
  const up = () => { removeEventListener("mousemove", move); removeEventListener("mouseup", up); edit(null, { before }); };
  addEventListener("mousemove", move); addEventListener("mouseup", up);
});

/* ---- timeline */
const xOf = (t) => (t / Ed.D) * Ed.W;
const tOf = (x) => clamp((x / Ed.W) * Ed.D, 0, Ed.D);
function canvasX(e) { const r = $("#tl-canvas").getBoundingClientRect(); return e.clientX - r.left; }

function buildHeads() {
  const heads = [h("div", { class: "ruler-head" }),
    h("div", { class: "lane-head", style: { height: LANE.video + "px", "--c": "var(--text)" } }, h("span", { class: "sw" }), h("span", { class: "nm" }, "Video", h("small", {}, "Click a part to select it"))),
    h("div", { class: "lane-head", style: { height: LANE.text + "px", "--c": "var(--t-text)" } }, h("span", { class: "sw" }), h("span", { class: "nm" }, "Text"))];
  Ed.tracks.forEach((t, i) => {
    let before = null;
    const volLabel = h("span", { class: "vol num" }, Math.round(t.volume * 100) + "%");
    const slider = h("input", { type: "range", min: 0, max: 2, step: 0.05, value: t.volume, "aria-label": `${t.name} volume`, title: "Volume",
      onpointerdown: () => (before = Ed.snapshot()),
      oninput: (e) => { t.volume = +e.target.value; volLabel.textContent = Math.round(t.volume * 100) + "%"; },
      onchange: () => edit(null, { before: before || Ed.snapshot() }) });
    heads.push(h("div", { class: "lane-head audio", style: { height: LANE.audio + "px", "--c": t.color } }, h("span", { class: "sw" }),
      h("div", { class: "info" },
        h("span", { class: "nm", title: t.name }, t.name, t.mutes.length ? h("small", {}, ` ${t.mutes.length} muted`) : null),
        h("div", { class: "ctl" },
          h("button", { class: "mute" + (t.muted ? " on" : ""), title: t.muted ? `Unmute ${t.name}` : `Mute all of ${t.name}`, html: t.muted ? ICON.muted : ICON.speaker,
            onclick: () => edit(() => { t.muted = !t.muted; buildHeads(); }) }),
          slider, volLabel))));
  });
  put($("#tl-heads"), ...heads);
}

function buildTimeline() {
  if (!Ed.a) return;
  const sc = $("#tl-scroll");
  const need = 46 + LANE.ruler + LANE.video + LANE.text + LANE.audio * Ed.tracks.length + 18;
  $(".timeline").style.height = Math.min(Math.round(innerHeight * 0.52), need) + "px";
  Ed.W = Math.max(200, sc.clientWidth * Ed.zoom);
  const canvas = $("#tl-canvas");
  canvas.style.width = Ed.W + "px";
  buildHeads();
  const ruler = h("div", { class: "ruler", id: "tl-ruler" });
  const vlane = h("div", { class: "lane video", id: "tl-video" }, Ed.a.strip ? h("div", { class: "filmstrip", style: { backgroundImage: `url("${BASE}cache/${Ed.id}/${Ed.a.strip}")` } }) : null, h("div", { id: "tl-pieces" }));
  const tlane = h("div", { class: "lane text", id: "tl-text" });
  const alanes = Ed.tracks.map((t, i) => {
    const c = h("canvas", { class: "wave" });
    return h("div", { class: "lane audio" + (t.muted ? " muted" : ""), "data-track": i, style: { "--c": t.color } }, c, h("div", { class: "regions" }));
  });
  put(canvas, ruler, vlane, tlane, ...alanes, h("div", { id: "tl-overlay" }), h("div", { class: "playhead", id: "tl-playhead" }));
  drawRuler();
  alanes.forEach((lane, i) => drawWave($("canvas", lane), Ed.tracks[i]));
  wireTimeline();
  renderTL();
  updateTools();
  drawPlayhead(video.currentTime || 0);
}

function drawRuler() {
  const pps = Ed.W / Ed.D;
  const steps = [0.1, 0.25, 0.5, 1, 2, 5, 10, 15, 30, 60, 120];
  const step = steps.find((s) => s * pps >= 80) || 300;
  const minor = step / 5;
  const ticks = [];
  for (let t = 0; t <= Ed.D + 1e-6; t += minor) {
    const major = Math.abs(t / step - Math.round(t / step)) < 1e-6;
    if (!major && minor * pps < 9) continue;
    ticks.push(h("div", { class: "tick" + (major ? " major" : ""), style: { left: xOf(t) + "px" } }, major ? h("span", {}, step < 1 ? fmt(t) : fmt(t, 0)) : null));
  }
  put($("#tl-ruler"), ...ticks);
}

function drawWave(canvas, t) {
  const dpr = devicePixelRatio || 1;
  const w = Math.min(16000, Math.round(Ed.W * dpr)), hh = Math.round(LANE.audio * dpr);
  canvas.width = w; canvas.height = hh;
  const g = canvas.getContext("2d");
  g.clearRect(0, 0, w, hh);
  g.fillStyle = getComputedStyle(canvas.parentElement).getPropertyValue("--c").trim() || "#4cc3ff";
  const col = g.fillStyle;
  if (col.startsWith("var(")) g.fillStyle = "#4cc3ff";
  const peaks = t.peaks || [];
  if (!peaks.length) return;
  const mid = hh / 2;
  for (let x = 0; x < w; x++) {
    const i0 = Math.floor((x / w) * peaks.length), i1 = Math.max(i0 + 1, Math.floor(((x + 1) / w) * peaks.length));
    let p = 0;
    for (let i = i0; i < i1 && i < peaks.length; i++) p = Math.max(p, peaks[i]);
    const amp = Math.max(1 * dpr, p * (hh * 0.42));
    g.fillRect(x, mid - amp, 1, amp * 2);
  }
}

function renderTL() {
  if (!Ed.a || !$("#tl-pieces")) return;
  // video pieces
  const pieces = Ed.pieces.map((p, i) => h("div", {
    class: "piece" + (p.off ? " off" : "") + (Ed.sel?.type === "piece" && Ed.sel.i === i ? " sel" : ""),
    style: { left: xOf(p.a) + "px", width: Math.max(2, xOf(p.b) - xOf(p.a)) + "px" }, "data-piece": i,
  }));
  const splits = Ed.pieces.slice(1).map((p) => h("div", { class: "split-line", style: { left: xOf(p.a) + "px" } }));
  put($("#tl-pieces"), ...pieces, ...splits);
  // texts
  put($("#tl-text"), ...Ed.texts.map((x) => h("div", {
    class: "text-block" + (Ed.sel?.type === "text" && Ed.sel.id === x.id ? " sel" : ""), "data-text": x.id,
    style: { left: xOf(x.start) + "px", width: Math.max(10, xOf(x.end) - xOf(x.start)) + "px" },
  }, h("span", { class: "grip l" }), x.text || "Text", h("span", { class: "grip r" }))));
  // mute regions
  $$(".lane.audio").forEach((lane) => {
    const ti = +lane.dataset.track, t = Ed.tracks[ti];
    lane.classList.toggle("muted", t.muted);
    put($(".regions", lane), ...t.mutes.map(([a, b], mi) => h("div", {
      class: "mute-region" + (Ed.sel?.type === "mute" && Ed.sel.t === ti && Ed.sel.i === mi ? " sel" : ""), "data-mute": mi,
      style: { left: xOf(a) + "px", width: Math.max(6, xOf(b) - xOf(a)) + "px" }, title: `Muted ${fmt(a)} to ${fmt(b)}`,
    }, h("span", { class: "grip l" }), xOf(b) - xOf(a) > 46 ? h("span", {}, "Muted") : null, h("span", { class: "grip r" }))));
  });
  // trim shading + cut parts across all lanes, and the trim handles
  const top = LANE.ruler;
  const over = [
    h("div", { class: "trim-shade", style: { left: 0, width: xOf(Ed.inT) + "px", top: top + "px" } }),
    h("div", { class: "trim-shade", style: { left: xOf(Ed.outT) + "px", right: 0, top: top + "px" } }),
    ...Ed.pieces.filter((p) => p.off).map((p) => h("div", { class: "trim-shade", style: { left: xOf(p.a) + "px", width: (xOf(p.b) - xOf(p.a)) + "px", top: (top + LANE.video) + "px", background: "rgba(5,6,14,.5)" } })),
    h("div", { class: "trim-handle in", "data-trim": "in", style: { left: xOf(Ed.inT) + "px" }, title: "Drag to change where the clip starts" }),
    h("div", { class: "trim-handle out", "data-trim": "out", style: { left: xOf(Ed.outT) + "px" }, title: "Drag to change where the clip ends" }),
  ];
  put($("#tl-overlay"), ...over);
  $("#ed-final").textContent = fmt(finalLength());
  $("#tp-dur").textContent = fmt(Ed.D);
  renderCrop();
  renderTextLayer(video.currentTime);
}

function updateTools() {
  const sel = Ed.sel;
  const p = sel?.type === "piece" ? Ed.pieces[sel.i] : null;
  $("#t-delete-label").textContent = p?.off ? "Restore part" : sel?.type === "text" ? "Delete text" : sel?.type === "mute" ? "Unmute part" : "Cut part";
  $("#t-delete").disabled = !sel || sel.type === "track";
  $("#t-undo").disabled = !Ed.hist.length;
  $("#t-redo").disabled = !Ed.fut.length;
}

function drag(e, onMove, onUp) {
  e.preventDefault();
  const sx = e.clientX;
  let moved = false;
  const move = (ev) => { if (Math.abs(ev.clientX - sx) > 3) moved = true; if (moved) onMove(ev, ev.clientX - sx); };
  const up = (ev) => { removeEventListener("mousemove", move); removeEventListener("mouseup", up); onUp(ev, moved); };
  addEventListener("mousemove", move); addEventListener("mouseup", up);
}

function wireTimeline() {
  const canvas = $("#tl-canvas");
  canvas.onmousedown = (e) => {
    if (e.button !== 0) return;
    const x = canvasX(e), t = tOf(x);
    const trim = e.target.closest("[data-trim]");
    const textEl = e.target.closest("[data-text]");
    const muteEl = e.target.closest("[data-mute]");
    const lane = e.target.closest(".lane");

    if (trim) {
      const before = Ed.snapshot(), which = trim.dataset.trim;
      return drag(e, (ev) => {
        const tt = tOf(canvasX(ev));
        if (which === "in") Ed.inT = clamp(tt, 0, Ed.outT - 0.2); else Ed.outT = clamp(tt, Ed.inT + 0.2, Ed.D);
        renderTL(); seek(which === "in" ? Ed.inT : Ed.outT);
      }, (_, moved) => { if (moved) edit(null, { before }); });
    }
    if (textEl || muteEl) {  // move / resize blocks
      const isText = !!textEl;
      const ti = muteEl ? +muteEl.closest(".lane").dataset.track : null;
      const mi = muteEl ? +muteEl.dataset.mute : null;
      const obj = isText ? Ed.texts.find((x) => x.id === textEl.dataset.text) : null;
      const range = isText ? [obj.start, obj.end] : [...Ed.tracks[ti].mutes[mi]];
      const grip = e.target.classList.contains("l") ? "l" : e.target.classList.contains("r") ? "r" : "move";
      const before = Ed.snapshot();
      Ed.sel = isText ? { type: "text", id: obj.id } : { type: "mute", t: ti, i: mi };
      renderTL(); updateTools(); if (isText) renderInspector("text");
      return drag(e, (ev, dx) => {
        const dt = (dx / Ed.W) * Ed.D, len = range[1] - range[0];
        let [a, b] = range;
        if (grip === "l") a = clamp(range[0] + dt, 0, range[1] - 0.2);
        else if (grip === "r") b = clamp(range[1] + dt, range[0] + 0.2, Ed.D);
        else { a = clamp(range[0] + dt, 0, Ed.D - len); b = a + len; }
        if (isText) { obj.start = a; obj.end = b; } else Ed.tracks[ti].mutes[mi] = [a, b];
        renderTL();
      }, (_, moved) => { if (moved) edit(null, { before }); else seek(t); });
    }
    if (lane?.classList.contains("audio")) {  // drag on an audio lane = mute that part
      const ti = +lane.dataset.track;
      const ghost = h("div", { class: "drag-ghost" });
      return drag(e, (ev) => {
        const x2 = canvasX(ev);
        if (!ghost.parentNode) $(".regions", lane).append(ghost);
        ghost.style.left = Math.min(x, x2) + "px"; ghost.style.width = Math.abs(x2 - x) + "px";
      }, (ev, moved) => {
        ghost.remove();
        if (!moved) { Ed.sel = { type: "track", t: ti }; seek(t); renderTL(); updateTools(); return; }
        const t2 = tOf(canvasX(ev)), a = Math.min(t, t2), b = Math.max(t, t2);
        if (b - a < 0.1) return;
        edit(() => { Ed.tracks[ti].mutes.push([a, b]); Ed.tracks[ti].mutes.sort((m, n) => m[0] - n[0]); Ed.sel = { type: "mute", t: ti, i: Ed.tracks[ti].mutes.findIndex((m) => m[0] === a) }; });
        buildHeads();
      });
    }
    const pieceEl = e.target.closest("[data-piece]");
    if (pieceEl) { Ed.sel = { type: "piece", i: +pieceEl.dataset.piece }; renderTL(); updateTools(); }
    else if (lane?.classList.contains("text")) { Ed.sel = null; renderTL(); updateTools(); }
    // ruler / anywhere else: scrub
    seek(t);
    drag(e, (ev) => seek(tOf(canvasX(ev))), () => {});
  };
}

/* ---- editing actions */
function splitAt(t) {
  const i = Ed.pieces.findIndex((p) => t > p.a + 0.08 && t < p.b - 0.08);
  if (i < 0) return toast("Can't split here", "Move the playhead inside a part, away from its edges.", { kind: "error", ms: 3000 });
  edit(() => { const p = Ed.pieces[i]; Ed.pieces.splice(i, 1, { a: p.a, b: t, off: p.off }, { a: t, b: p.b, off: p.off }); Ed.sel = { type: "piece", i: i + 1 }; });
}
function deleteSel() {
  const s = Ed.sel;
  if (!s) return;
  if (s.type === "piece") {
    const p = Ed.pieces[s.i];
    if (!p.off && Ed.pieces.filter((x) => !x.off).length === 1) return toast("Keep at least one part", "Split the clip first (S), then cut the part you don't want.", { kind: "error" });
    edit(() => { p.off = !p.off; });
  } else if (s.type === "text") {
    edit(() => { Ed.texts = Ed.texts.filter((x) => x.id !== s.id); Ed.sel = null; });
    renderInspector("text");
  } else if (s.type === "mute") {
    edit(() => { Ed.tracks[s.t].mutes.splice(s.i, 1); Ed.sel = null; });
    buildHeads();
  }
}
function addText() {
  const t = video.currentTime;
  const id = Math.random().toString(36).slice(2, 8);
  edit(() => { Ed.texts.push({ id, text: "Nice shot", start: t, end: Math.min(Ed.D, t + 3), pos: "bottom", size: 8, font: "impact", color: "#ffffff" }); Ed.sel = { type: "text", id }; });
  renderInspector("text");
  setTimeout(() => $("#insp textarea")?.select(), 0);
}
function muteRangeAtPlayhead() {
  let ti = Ed.sel?.type === "track" || Ed.sel?.type === "mute" ? Ed.sel.t : Ed.tracks.findIndex((t) => t.name === "Mic");
  if (ti < 0) ti = 0;
  if (!Ed.tracks[ti]) return;
  const t = video.currentTime;
  edit(() => { const tr = Ed.tracks[ti]; tr.mutes.push([t, Math.min(Ed.D, t + 2)]); tr.mutes.sort((m, n) => m[0] - n[0]); Ed.sel = { type: "mute", t: ti, i: tr.mutes.findIndex((m) => m[0] === t) }; });
  buildHeads();
  toast(`Muted 2s of ${Ed.tracks[ti].name}`, "Drag its edges on the timeline to change how long.", { ms: 3500 });
}

$("#t-split").onclick = () => splitAt(video.currentTime);
$("#t-delete").onclick = deleteSel;
$("#t-in").onclick = () => edit(() => { Ed.inT = clamp(video.currentTime, 0, Ed.outT - 0.2); });
$("#t-out").onclick = () => edit(() => { Ed.outT = clamp(video.currentTime, Ed.inT + 0.2, Ed.D); });
$("#t-text").onclick = addText;
$("#t-mute").onclick = muteRangeAtPlayhead;
$("#t-undo").onclick = undo;
$("#t-redo").onclick = redo;
$("#t-zoom").oninput = (e) => {
  const sc = $("#tl-scroll"), t = video.currentTime;
  Ed.zoom = +e.target.value;
  buildTimeline();
  sc.scrollLeft = xOf(t) - sc.clientWidth / 2;
};
$("#tp-play").onclick = () => (Ed.playing ? pause() : play());
$("#tp-start").onclick = () => seek(keptSegs()[0]?.[0] ?? 0);
$("#tp-end").onclick = () => seek(Ed.outT - 0.05);
const frameStep = () => 1 / (Ed.a?.fps || 60);
$("#tp-back").onclick = () => { pause(); seek(video.currentTime - frameStep()); };
$("#tp-fwd").onclick = () => { pause(); seek(video.currentTime + frameStep()); };
$("#tp-loop").onclick = (e) => { Ed.loop = !Ed.loop; e.currentTarget.classList.toggle("on", Ed.loop); };
$("#ed-back").onclick = () => showPage("library");
$("#ed-title").addEventListener("keydown", (e) => { if (e.key === "Enter") e.target.blur(); });
$("#ed-title").addEventListener("change", (e) => {
  const title = e.target.value.trim();
  if (title) api("rename", { id: Ed.id, title }).then(loadLibrary).catch(errorToast);
});
$("#ed-export").onclick = () => startExport();

/* ---- inspector */
let inspTab = "export";
$$(".tabs button").forEach((b) => b.addEventListener("click", () => renderInspector(b.dataset.tab)));

function renderInspector(tab) {
  if (tab) inspTab = tab;
  $$(".tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === inspTab));
  const body = $("#insp");
  if (!Ed.a) return put(body, );
  const field = (label, ...ctl) => h("div", { class: "field" }, h("label", {}, label), ctl);
  const seg = (obj, key, options, after) => h("div", { class: "seg" }, options.map(([v, l]) =>
    h("button", { class: obj[key] === v ? "on" : "", "aria-pressed": obj[key] === v, onclick: () => { edit(() => { obj[key] = v; }); if (after) after(); renderInspector(); } }, l)));

  if (inspTab === "export") {
    const e = Ed.exp;
    const name = h("input", { type: "text", value: Ed.saveAs, "aria-label": "Export name", oninput: (ev) => (Ed.saveAs = ev.target.value) });
    const job = Ed.job;
    let jobBox = null;
    if (job) {
      const pct = Math.round((job.progress || 0) * 100);
      jobBox = h("div", { class: "export-state" },
        h("div", { class: "row" }, h("b", {}, job.state === "done" ? "Exported" : job.state === "error" ? "Export failed" : job.state === "cancelled" ? "Export cancelled" : "Exporting..."),
          h("span", { class: "num" }, job.state === "running" ? `${pct}%` : "")),
        job.state === "running" ? h("div", { class: "progress" }, h("b", { style: { width: pct + "%" } })) : null,
        job.error ? h("div", { class: "muted-note" }, job.error) : null,
        job.state === "running" ? h("button", { class: "btn", onclick: () => api("export_cancel", { job_id: job.id }) }, "Cancel") : null,
        job.state === "done" && job.entry ? h("div", { class: "row" },
          h("button", { class: "btn primary", onclick: () => api("open_clip", { id: job.entry.id }).catch(errorToast) }, "Play it"),
          h("button", { class: "btn", onclick: () => api("show_in_folder", { id: job.entry.id }).catch(errorToast) }, "Show in folder")) : null);
    }
    put(body, 
      field("Shape", seg(e, "aspect", [["original", "Original"], ["vertical", "Vertical 9:16"]], () => { renderCrop(); renderTextLayer(video.currentTime); })),
      e.aspect === "vertical" ? h("div", { class: "muted-note" }, "For TikTok, Shorts and Reels. Drag the box on the video to choose what stays in frame.") : null,
      field("Resolution", seg(e, "resolution", [["source", "Same"], ["1440", "1440p"], ["1080", "1080p"], ["720", "720p"]])),
      field("Quality", seg(e, "quality", [["low", "Low"], ["medium", "Medium"], ["high", "High"], ["max", "Max"]])),
      field("Frame rate", seg(e, "fps", [["source", "Same"], ["60", "60"], ["30", "30"]])),
      field("Audio", seg(e, "audio", [["mix", "Mix into one"], ["separate", "Keep tracks"]])),
      h("div", { class: "muted-note" }, e.audio === "mix" ? "One audio track plays everywhere: Discord, YouTube, TikTok." : "Each track stays separate, for editing in another app. Most players only play the first one."),
      field("Save as", name),
      h("button", { class: "btn primary", disabled: job?.state === "running", onclick: startExport }, `Export ${fmt(finalLength())}`),
      jobBox,
    );
  } else if (inspTab === "text") {
    const sel = Ed.sel?.type === "text" ? Ed.texts.find((x) => x.id === Ed.sel.id) : null;
    const list = Ed.texts.length ? h("div", { class: "rows" }, Ed.texts.map((x) => h("button", { class: "pick simple" + (sel === x ? " on" : ""), style: sel === x ? { borderColor: "var(--hl)" } : {},
      onclick: () => { Ed.sel = { type: "text", id: x.id }; seek(x.start + 0.01); renderTL(); updateTools(); renderInspector("text"); } },
      h("div", {}, h("b", {}, x.text || "Text"), h("span", {}, `${fmt(x.start)} to ${fmt(x.end)}`))))) : h("div", { class: "muted-note" }, "No text yet. Text shows on top of the video in the export.");
    const parts = [h("button", { class: "btn", onclick: addText }, "Add text at playhead"), list];
    if (sel) {
      let before = null;
      const ta = h("textarea", { value: sel.text, "aria-label": "Text", onfocus: () => (before = Ed.snapshot()), oninput: (ev) => { sel.text = ev.target.value; renderTL(); renderTextLayer(video.currentTime); }, onchange: () => edit(null, { before }) });
      const size = h("input", { type: "range", min: 3, max: 20, step: 0.5, value: sel.size, "aria-label": "Text size", onpointerdown: () => (before = Ed.snapshot()),
        oninput: (ev) => { sel.size = +ev.target.value; renderTextLayer(video.currentTime); }, onchange: () => edit(null, { before }) });
      const colors = ["#ffffff", "#ffc94d", "#ff4f64", "#4cc3ff", "#4be3a4"];
      parts.push(
        field("Text", ta),
        field("Size", size),
        field("Position", seg(sel, "pos", [["top", "Top"], ["center", "Middle"], ["bottom", "Bottom"]])),
        field("Font", seg(sel, "font", [["impact", "Impact"], ["bold", "Bold"], ["clean", "Clean"]])),
        field("Color", h("div", { class: "swatches" }, colors.map((c) => h("button", { class: sel.color === c ? "on" : "", style: { "--c": c }, "aria-label": `Color ${c}`, onclick: () => { edit(() => (sel.color = c)); renderInspector(); } })))),
        field("Shows from", h("div", { class: "seg" },
          h("button", { onclick: () => { edit(() => { sel.start = Math.min(video.currentTime, sel.end - 0.2); }); renderInspector(); } }, `Start ${fmt(sel.start)}`),
          h("button", { onclick: () => { edit(() => { sel.end = Math.max(video.currentTime, sel.start + 0.2); }); renderInspector(); } }, `End ${fmt(sel.end)}`))),
        h("div", { class: "muted-note" }, "Click Start or End to set it to the playhead, or drag the yellow block on the timeline."),
        h("button", { class: "btn danger", onclick: () => { Ed.sel = { type: "text", id: sel.id }; deleteSel(); } }, "Delete text"),
      );
    }
    put(body, ...parts);
  } else {
    const keys = [["Space", "Play or pause"], ["S", "Split at the playhead"], ["Delete", "Cut or restore the selected part"], ["I / O", "Start or end the clip here"],
      ["T", "Add text"], ["M", "Mute 2 seconds of the selected track"], ["← / →", "One frame back or forward"], ["Shift + ← / →", "One second"], ["Ctrl + Z / Y", "Undo or redo"],
      ["Drag on a track", "Mute that part of the track"], ["Drag the yellow edges", "Trim the start or end"]];
    put(body, h("div", { class: "rows" }, keys.map(([k, d]) => h("div", { class: "row", style: { display: "flex", justifyContent: "space-between", gap: "12px", fontSize: "13px" } }, h("kbd", {}, k), h("span", { style: { color: "var(--dim)", textAlign: "right" } }, d)))));
  }
}

async function startExport() {
  if (!Ed.a) return;
  if (!keptSegs().length) return toast("Everything is cut", "Restore a part before exporting.", { kind: "error" });
  pause();
  const project = {
    clip_id: Ed.id, segments: keptSegs(),
    tracks: Ed.tracks.map((t) => ({ index: t.index, volume: t.volume, muted: t.muted, mutes: t.mutes })),
    texts: Ed.texts, track_names: Ed.tracks.map((t) => t.name),
    export: { ...Ed.exp, title: (Ed.saveAs || `${Ed.a.title} edit`).trim() },
  };
  try { Ed.job = await api("export", { project }); renderInspector("export"); } catch (e) { errorToast(e); }
}
Ed.onExport = (job) => {
  if (Ed.job && job.id === Ed.job.id) { Ed.job = job; if (inspTab === "export" && S.page === "editor") renderInspector(); }
  if (job.state === "done" && job.entry) {
    loadLibrary();
    toast(`Exported ${job.entry.title}`, "It's in your library next to the original.", {
      thumb: `${BASE}thumb/${job.entry.id}.jpg?t=${Date.now()}`,
      actions: [{ label: "Play", primary: true, run: () => api("open_clip", { id: job.entry.id }) }],
    });
  } else if (job.state === "error") toast("Export failed", job.error, { kind: "error" });
};

/* ---- keyboard */
addEventListener("keydown", (e) => {
  if (e.target.closest("input, textarea, select") || $("#layer").children.length) {
    if (e.key === "Escape") closeLayer();
    return;
  }
  if (S.page !== "editor" || !Ed.a) return;
  const k = e.key.toLowerCase();
  const ctrl = e.ctrlKey || e.metaKey;
  if (k === " ") { e.preventDefault(); Ed.playing ? pause() : play(); }
  else if (ctrl && k === "z" && !e.shiftKey) { e.preventDefault(); undo(); }
  else if (ctrl && (k === "y" || (k === "z" && e.shiftKey))) { e.preventDefault(); redo(); }
  else if (ctrl) return;
  else if (k === "s") splitAt(video.currentTime);
  else if (k === "delete" || k === "backspace") deleteSel();
  else if (k === "i") $("#t-in").click();
  else if (k === "o") $("#t-out").click();
  else if (k === "t") { e.preventDefault(); addText(); }
  else if (k === "m") muteRangeAtPlayhead();
  else if (k === "arrowleft") { e.preventDefault(); pause(); seek(video.currentTime - (e.shiftKey ? 1 : frameStep())); }
  else if (k === "arrowright") { e.preventDefault(); pause(); seek(video.currentTime + (e.shiftKey ? 1 : frameStep())); }
  else if (k === "home") seek(keptSegs()[0]?.[0] ?? 0);
  else if (k === "end") seek(Ed.outT - 0.05);
  else if (k === "escape") { Ed.sel = null; renderTL(); updateTools(); }
});

/* --------------------------------------------------------------------------- boot */
(async function init() {
  try { await loadState(); } catch (e) { errorToast(e); }
  await loadLibrary().catch(errorToast);
  renderLibrary();
  connect();
})();
