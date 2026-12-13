"use strict";
/* Waver shell: navigation, rail, recording pill, notifications, command palette, shortcuts, onboarding. */

const PAGES = {};           // page name -> {render(arg), status?(), leave?()}
const NAV_ICONS = { home: "home", library: "grid", recordings: "video", screenshots: "image", favorites: "star", trash: "trash",
  exports: "export", capture: "capture", storage: "disk", performance: "activity", settings: "gear" };
const LIB_SCOPES = { library: "all", recordings: "recordings", screenshots: "screenshots", favorites: "favorites" };
const navHistory = [];

$$(".rail .rb[data-nav]").forEach((b) => { b.insertAdjacentHTML("afterbegin", icon(NAV_ICONS[b.dataset.nav])); });
$("#bell").insertAdjacentHTML("afterbegin", icon("bell"));

function go(page, arg, opts = {}) {
  if (LIB_SCOPES[page]) { arg = { scope: LIB_SCOPES[page], ...(arg || {}) }; page = "library"; }
  const prev = S.page;
  if (prev === "editor" && page !== "editor") Ed.close();
  if (!opts.noHistory && prev && !(prev === page && JSON.stringify(arg) === JSON.stringify(S.pageArg))) navHistory.push([prev, S.pageArg]);
  if (navHistory.length > 50) navHistory.shift();
  PAGES[prev]?.leave?.();
  S.page = page; S.pageArg = arg;
  bus.emit("page", { home: "Home", library: arg?.scope === "folder" ? "Folder" : "Clips", capture: "Capture setup", exports: "Exports", storage: "Storage",
    performance: "Performance", settings: "Settings", trash: "Recently deleted", editor: "Editor" }[page] || "");
  $$("[data-page]").forEach((el) => (el.hidden = el.dataset.page !== page));
  const navKey = page === "library" ? Object.keys(LIB_SCOPES).find((k) => LIB_SCOPES[k] === (arg?.scope || "all")) || "library" : page;
  $$(".rail [data-nav]").forEach((b) => b.classList.toggle("on", b.dataset.nav === navKey && !b.classList.contains("logo")));
  closeLayer();
  PAGES[page]?.render(arg);
}
function back() { const last = navHistory.pop(); if (last) go(last[0], last[1], { noHistory: true }); }
$$(".rail [data-nav]").forEach((b) => b.addEventListener("click", () => go(b.dataset.nav)));
addEventListener("mouseup", (e) => { if (e.button === 3) back(); });

/* ------------------------------------------------------------------ recording pill */
function recLabel(st) {
  if (!st) return ["", "-"];
  if (st.session) return ["session live", fmtDur(st.session.elapsed)];
  const live = st.recording && st.sources.some((s) => s.state === "recording");
  if (!live) return ["", st.recording ? "..." : "Starting"];
  if (st.filling) return ["live filling", fmtDur(st.filling.left)];  // a clip recording its remaining seconds
  return ["live", fmtDur(st.clip_seconds || 30)];  // the clip the key saves, not how long Waver has been running
}
function renderPill() {
  const st = S.status;
  const [cls, text] = recLabel(st);
  const pill = $("#rec-pill");
  pill.className = "rec-pill " + cls + (pill.classList.contains("flash") ? " flash" : "");
  $("#rec-pill-text").textContent = text;
  const len = Math.max(st?.clip_seconds || 30, 1);
  const buf = clipBuffered(st);
  const fill = st?.filling ? 1 - st.filling.left / Math.max(1, st.filling.seconds) : buf / len;
  $("#rec-pill-meter").style.width = `${Math.min(100, Math.max(0, fill) * 100)}%`;
  // just a dot: faint while the clip length is still filling up, bright once a full clip is ready to save
  pill.classList.toggle("ready", cls === "live" && !st?.filling && buf >= len - 0.5);
  pill.dataset.tip = st?.session ? `Recording ${st.session.game} (${st.session.markers} bookmarks)`
    : st?.filling ? `Saving a ${fmtLen(st.filling.seconds)} clip: ${fmtDur(st.filling.left)} left to record`
    : st?.recording ? `${buf >= len - 0.5 ? "Ready" : `Filling up (${fmtDur(buf)} of ${fmtLen(len)})`}. ${clipTip(st, buf)}. Click for more.` : "Capture is getting ready";
  const running = st?.exports_running || 0;
  $("#exports-badge").hidden = !running; $("#exports-badge").textContent = running;
}
/* Seconds a clip pressed now would hold from before the key: the least-buffered live source, capped at the clip length. */
function clipBuffered(st) {
  const live = (st?.sources || []).filter((s) => s.state === "recording");
  return live.length ? Math.min(st.clip_seconds || 30, ...live.map((s) => s.buffered || 0)) : 0;
}
function clipTip(st, buf) {
  const len = st.clip_seconds || 30;
  if (buf >= len - 0.5) return `Clip key saves the last ${fmtLen(len)}`;
  return st.clip_fill ? `Clip key saves ${fmtLen(len)}`
    : `Clip key saves what's recorded, up to ${fmtLen(len)} (${fmtDur(buf)} so far)`;
}
function savingToast(data) {
  if (data.fill > 0.5) {
    const len = fmtLen(data.seconds + (data.post_roll || 0));
    const t = toast(`Saving a ${len} clip`, `${fmtDur(data.wait)} to go`, { kind: "info", ms: data.wait * 1000 + 600,
      actions: [{ label: "Save now", run: () => api("save_now").catch(errorToast) }] });
    const end = Date.now() + data.wait * 1000;
    const tick = () => {
      const left = Math.max(0, (end - Date.now()) / 1000);
      if (t.sub) t.sub.textContent = `${fmtDur(left)} to go`;
      if (left > 0 && t.el.isConnected) setTimeout(tick, 500);
    };
    tick();
  } else if (data.post_roll) toast(`Saving in ${data.post_roll}s`, `Keeping the next ${data.post_roll} seconds too.`, { kind: "info", ms: data.post_roll * 1000 });
}
/* Update: one toast that follows the download and install, so pressing Update never looks like nothing happened. */
let updToast = null;
function startUpdate() {
  if (S.updating) return;
  api("apply_update").then((r) => { if (r === "busy") toast("Already updating", "Waver is downloading the update.", { kind: "info" }); }).catch(errorToast);
}
function updateProgress(d) {
  S.updating = d.stage === "download" || d.stage === "install";
  const pct = d.total ? Math.floor((d.done / d.total) * 100) : 0;
  const text = d.stage === "download" ? (d.total ? `Downloading ${pct}% of ${fmtBytes(d.total)}` : "Starting the download")
    : d.stage === "install" ? "Installing. Waver reopens by itself." : "";
  if (S.updating) {
    if (!updToast || !updToast.el.isConnected) updToast = toast("Updating Waver", text, { kind: "info", ms: 600000 });
    updToast.sub.textContent = text;
  } else if (updToast) { updToast.dismiss(); updToast = null; }
  document.querySelectorAll("[data-update-btn]").forEach((b) => { b.disabled = S.updating; b.textContent = S.updating ? (d.stage === "install" ? "Installing..." : `Downloading ${pct}%`) : b.dataset.label; });
}
function flashPill() { const p = $("#rec-pill"); p.classList.remove("flash"); void p.offsetWidth; p.classList.add("flash"); setTimeout(() => p.classList.remove("flash"), 800); }
function captureMenu(x, y) {
  const st = S.status || {}, hk = S.state?.settings.hotkeys || {};
  openMenu(x, y, [
    { label: `Save last ${fmtLen(st.clip_seconds || 30)}`, icon: "film", k: prettyKey(hk.clip), run: () => api("clip_now").catch(errorToast), disabled: !st.recording },
    { label: `Save last ${fmtLen(st.clip_long_seconds || 120)}`, icon: "film", k: prettyKey(hk.clip_long), run: () => api("clip_now", { kind: "clip_long" }).catch(errorToast), disabled: !st.recording },
    { label: "Screenshot", icon: "shot", k: prettyKey(hk.screenshot), run: () => api("screenshot").catch(errorToast) },
    "-",
    st.session ? { label: "Stop recording", icon: "stop", k: prettyKey(hk.record), run: () => api("record", { on: false }) }
      : { label: "Start recording", icon: "record", k: prettyKey(hk.record), run: () => api("record", { on: true }) },
    { label: "Add bookmark", icon: "bookmark", k: prettyKey(hk.bookmark), run: () => api("bookmark"), disabled: !st.session },
    "-",
    { label: "Capture setup", icon: "capture", run: () => go("capture") },
  ]);
}
$("#rec-pill").addEventListener("click", (e) => { const r = e.currentTarget.getBoundingClientRect(); captureMenu(r.right + 8, r.bottom - 330); });

/* ------------------------------------------------------------------ notifications */
function renderBell() { const n = S.notes.filter((x) => !x.seen).length; $("#bell-badge").hidden = !n; $("#bell-badge").textContent = n; }
$("#bell").addEventListener("click", (e) => {
  const r = e.currentTarget.getBoundingClientRect();
  S.notes.forEach((x) => (x.seen = true)); renderBell();
  const items = S.notes.slice().reverse().slice(0, 12);
  const box = openMenu(r.right + 8, r.top - 200, items.length ? items.map((x) => ({ label: x.text && x.kind === "clip" ? `${x.title}, ${x.text}` : x.title, run: () => { if (x.id) openEditor(x.id); }, icon: x.kind === "error" ? "info" : x.kind === "clip" ? "film" : "bell" })) : [{ label: "No notifications", header: true }]);
  box.style.width = "340px";
  if (items.length) box.append(h("div", { class: "sep" }), h("button", { onclick: () => { S.notes = []; api("dismiss_notifications"); renderBell(); closeLayer(); } }, ic("x"), "Clear all"));
});

/* ------------------------------------------------------------------ command palette */
function commands() {
  const st = S.status || {};
  const c = [
    ["Save clip", "film", () => api("clip_now"), "capture clip save replay"],
    ["Save long clip", "film", () => api("clip_now", { kind: "clip_long" }), "capture long"],
    ["Take screenshot", "shot", () => api("screenshot"), "screenshot capture image"],
    [st.session ? "Stop recording" : "Start recording", "record", () => api("record", { on: !st.session }), "record session manual"],
    ["Add bookmark", "bookmark", () => api("bookmark"), "marker bookmark"],
    ["Import videos", "upload", () => api("import_dialog").then(loadLibrary), "import add files"],
    ["Open clips folder", "folder", () => api("show_in_folder"), "explorer folder"],
    ["Export diagnostics", "info", () => api("diagnostics").then((p) => toast("Diagnostics saved", p)), "logs help bug"],
    ["Check for updates", "refresh", () => api("check_update").then((u) => toast(u.available ? `Waver ${u.latest || ""} is available` : "You're up to date", "")), "update"],
    ["Test my recording", "record", () => recordingDoctor(), "recording doctor test check capture broken black audio"],
    ["Check Waver's health", "shield", () => showHealth(), "health repair missing ffmpeg diagnostics"],
    ["Use recommended settings for this PC", "zap", () => api("smart_setup", { apply: true }).then(() => { loadState(); toast("Recommended settings applied"); }).catch(errorToast), "auto smart setup optimise quality"],
  ].map(([t, i, run, kw]) => ({ group: "Actions", title: t, icon: i, run, kw }));
  const pages = [["Home", "home"], ["Clips", "library"], ["Recordings", "recordings"], ["Screenshots", "screenshots"], ["Favorites", "favorites"],
    ["Recently deleted", "trash"], ["Exports", "exports"], ["Capture setup", "capture"], ["Storage", "storage"], ["Performance", "performance"], ["Settings", "settings"]]
    .map(([t, p]) => ({ group: "Go to", title: t, icon: NAV_ICONS[p] || "grid", run: () => go(p), kw: "open page" }));
  const settings = (window.SETTINGS_INDEX || []).map((s) => ({ group: "Settings", title: s.label, sub: s.section, icon: "gear", run: () => go("settings", { focus: s.id }), kw: s.section }));
  const themes = Object.entries(THEME_INFO).map(([k, [name]]) => ({ group: "Themes", title: `Theme: ${name}`, icon: "palette", run: () => saveSettings({ ui: { theme: k } }), kw: "appearance colour color" }));
  const folders = S.lib.folders.map((f) => ({ group: "Folders", title: f.name, sub: `${f.count} items`, icon: "folder", run: () => go("library", { scope: "folder", folder: f.id }), kw: "folder" }));
  const clips = S.lib.items.slice(0, 400).map((e) => ({ group: "Clips", title: e.title, sub: `${e.game} · ${ago(e.created)}`, thumb: `${BASE}thumb/${e.id}.jpg`,
    run: () => (e.kind === "screenshot" ? viewScreenshot(e) : openEditor(e.id)), kw: `${e.game} ${e.kind} ${e.source} ${e.notes || ""} ${dayLabel(e.created)}`, entry: e }));
  return [...c, ...pages, ...folders, ...clips, ...settings, ...themes];
}
function smartFilter(q, items) {
  // understands bits like "longer than 30s", "today", "favorite", "1440p"
  const m = q.match(/(longer|shorter) than (\d+)\s*(s|sec|m|min)?/);
  let rest = q;
  const preds = [];
  if (m) { const secs = +m[2] * (m[3] && m[3].startsWith("m") ? 60 : 1); preds.push((e) => (m[1] === "longer" ? e.duration > secs : e.duration < secs)); rest = rest.replace(m[0], ""); }
  if (/\bfavou?rites?\b/.test(rest)) { preds.push((e) => e.favorite); rest = rest.replace(/\bfavou?rites?\b/, ""); }
  const res = rest.match(/\b(\d{3,4})p\b/); if (res) { preds.push((e) => e.height === +res[1]); rest = rest.replace(res[0], ""); }
  return [rest.trim(), (it) => !it.entry || preds.every((p) => p(it.entry)), preds.length > 0];
}
function openPalette(initial = "") {
  closeLayer();
  let active = 0, results = [];
  const all = commands();
  const input = h("input", { type: "text", placeholder: "Search clips, games, commands and settings", value: initial, "aria-label": "Command palette" });
  const list = h("div", { class: "results", role: "listbox" });
  const render = () => {
    const raw = input.value.toLowerCase().trim();
    const [q, pred, smart] = smartFilter(raw, all);
    const words = q.split(/\s+/).filter(Boolean);
    results = all.filter((it) => (smart ? it.entry : true) && pred(it) && words.every((w) => `${it.title} ${it.sub || ""} ${it.kw || ""}`.toLowerCase().includes(w)));
    if (!raw) results = all.filter((it) => it.group !== "Clips" || all.indexOf(it) < all.findIndex((x) => x.group === "Clips") + 6).filter((it) => it.group !== "Settings" && it.group !== "Themes");
    results = results.slice(0, 60);
    active = Math.min(active, Math.max(0, results.length - 1));
    let group = null;
    put(list, results.length ? results.map((it, i) => {
      const head = it.group !== group ? h("div", { class: "group" }, (group = it.group)) : null;
      return [head, h("button", { class: "item" + (i === active ? " active" : ""), role: "option", onmouseenter: () => { active = i; mark(); }, onclick: () => { closeLayer(); it.run(); } },
        h("span", { class: "ic" }, it.thumb ? h("img", { src: it.thumb, alt: "", onerror: (e) => e.target.remove() }) : ic(it.icon)),
        h("span", { class: "t" }, h("b", {}, it.title), it.sub ? h("span", {}, it.sub) : null))];
    }) : h("div", { class: "group" }, "Nothing found"));
  };
  const mark = () => $$(".item", list).forEach((b, i) => b.classList.toggle("active", i === active));
  input.addEventListener("input", () => { active = 0; render(); });
  input.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown") { active = Math.min(active + 1, results.length - 1); mark(); $$(".item", list)[active]?.scrollIntoView({ block: "nearest" }); e.preventDefault(); }
    else if (e.key === "ArrowUp") { active = Math.max(active - 1, 0); mark(); $$(".item", list)[active]?.scrollIntoView({ block: "nearest" }); e.preventDefault(); }
    else if (e.key === "Enter" && results[active]) { closeLayer(); results[active].run(); }
    else if (e.key === "Escape") closeLayer();
  });
  const pal = h("div", { class: "palette", onmousedown: (e) => { if (e.target === pal) closeLayer(); } },
    h("div", { class: "box" }, h("div", { class: "q" }, ic("search"), input, h("kbd", {}, "Esc")), list,
      h("div", { class: "foot" }, h("span", {}, "↑↓ move"), h("span", {}, "Enter open"), h("span", {}, 'Try "longer than 30s" or "favorites"'))));
  $("#layer").append(pal);
  render();
  setTimeout(() => input.focus(), 0);
}

/* ------------------------------------------------------------------ global shortcuts */
addEventListener("keydown", (e) => {
  const typing = e.target.closest("input, textarea, select");
  const k = e.key.toLowerCase(), ctrl = e.ctrlKey || e.metaKey;
  if (ctrl && k === "k") { e.preventDefault(); openPalette(); return; }
  if (e.key === "Escape" && $("#layer").children.length) { closeLayer(); return; }
  if (typing || $("#layer").children.length) return;
  if (e.key === "Escape" && typeof selectablePage === "function" && selectablePage() && LV.sel.size) { LV.sel.clear(); syncSel(); return; }
  if (ctrl && k === "a" && typeof selectablePage === "function" && selectablePage()) { e.preventDefault(); visibleItems().forEach((x) => LV.sel.add(x.id)); syncSel(); return; }
  if (e.altKey && e.key === "ArrowLeft") { e.preventDefault(); back(); return; }
  if (ctrl && /^[1-8]$/.test(k)) { e.preventDefault(); go(["home", "library", "recordings", "screenshots", "favorites", "exports", "capture", "settings"][+k - 1]); return; }
  if (S.page === "editor") return;  // the editor has its own keys
  if (k === "/") { e.preventDefault(); const s = $(".lib-bar input[type=search]"); if (s) s.focus(); else openPalette(); }
});

/* ------------------------------------------------------------------ settings helper */
async function saveSettings(patch, quiet) {
  try {
    S.state = await api("save_settings", { patch });
    applyTheme(S.state.settings.ui);
    bus.emit("state", S.state);
    return true;
  } catch (e) { if (!quiet) errorToast(e); bus.emit("state", S.state); return false; }
}

/* ------------------------------------------------------------------ loading + events */
async function loadState() {
  S.state = await api("state");
  S.status = S.state.status;
  S.notes = (S.state.notifications || []).map((n) => ({ ...n, seen: true }));
  applyTheme(S.state.settings.ui);
  renderPill(); renderBell();
  bus.emit("state", S.state);
}
async function loadLibrary(fresh) {
  S.lib = await api("library");
  if (Ed.active && Ed.a && typeof renderScreens === "function") renderScreens();   // the editor's screen switcher needs the library
  S.fresh = new Set(fresh || []);
  bus.emit("library", S.lib);
}
/* Live audio meters: levels arrive about 30 times a second while a meter is on screen; the bars rise at once and
   fall smoothly, drawn on a dBFS scale (-60 dBFS empty, 0 dBFS full). Nothing runs when no meter is visible. */
const Meters = { target: {}, shown: {}, at: 0, raf: 0, last: 0, beat: 0 };
const meterPos = (v) => (v > 0 ? clamp((20 * Math.log10(v) + 60) / 60, 0, 1) : 0);
function meterTick(now) {
  Meters.raf = 0;
  const els = document.querySelectorAll("[data-meter]");
  if (!els.length || document.hidden) { Meters.last = 0; return; }
  const dt = Meters.last ? Math.min(0.1, (now - Meters.last) / 1000) : 0;
  Meters.last = now;
  const fresh = now - Meters.at < 400;
  for (const el of els) {
    const id = el.dataset.meter, tgt = fresh ? meterPos(Meters.target[id] || 0) : 0;
    let v = Meters.shown[id] || 0;
    v = tgt > v ? v + (tgt - v) * Math.min(1, dt * 35) : Math.max(tgt, v - dt * 0.8);
    Meters.shown[id] = v;
    el.style.width = `${(v * 100).toFixed(1)}%`;
  }
  if (Meters.onFrame) Meters.onFrame(now);
  if (now - Meters.beat > 2000) { Meters.beat = now; api("meters").catch(() => {}); }
  Meters.raf = requestAnimationFrame(meterTick);
}
function startMeters() { if (!Meters.raf && !document.hidden) Meters.raf = requestAnimationFrame(meterTick); }
document.addEventListener("visibilitychange", startMeters);
function connect() {
  const es = new EventSource(BASE + "events");
  es.onmessage = (e) => {
    const { event, data } = JSON.parse(e.data);
    if (event === "levels") { Object.assign(Meters.target, data); Meters.at = performance.now(); startMeters(); }
    else if (event === "status") { S.status = data; renderPill(); bus.emit("status", data); startMeters(); }
    else if (event === "state") loadState();
    else if (event === "library") loadLibrary();
    else if (event === "saving") { if (!(data.fill > 0.5)) $("#rec-pill-text").textContent = "Saving"; savingToast(data); }
    else if (event === "clip_saved") onClipSaved(data);
    else if (event === "screenshot") { loadLibrary(data.entries.map((x) => x.id)); toast("Screenshot saved", data.entries[0]?.title, { thumb: `${BASE}thumb/${data.entries[0]?.id}.jpg?t=${Date.now()}`, actions: [{ label: "Copy", run: () => api("copy_files", { ids: data.entries.map((x) => x.id) }).then(() => toast("Copied", "Paste it anywhere with Ctrl+V")) }] }); }
    else if (event === "bookmark") toast("Bookmark added", `${data.count} in this recording`, { kind: "info", ms: 2500 });
    else if (event === "recording_saving") toast(`Finishing your ${data.game} recording`, "It'll be in Recordings in a moment.", { kind: "info" });
    else if (event === "recording_saved") { loadLibrary(data.entries.map((x) => x.id)); toast("Recording saved", `${data.entries.length} video${data.entries.length > 1 ? "s" : ""} in Recordings`, { thumb: `${BASE}thumb/${data.entries[0].id}.jpg?t=${Date.now()}`, actions: [{ label: "Open", primary: true, run: () => openEditor(data.entries[0].id) }] }); }
    else if (event === "export") bus.emit("export", data);
    else if (event === "window") bus.emit("window", data);
    else if (event === "update") { S.state.update = data; if (data.ready || !S.state.app.installed) toast(`Waver ${data.latest || ""} is ready`, "", { kind: "info", ms: 12000, actions: [{ label: "Restart to update", primary: true, run: () => startUpdate().catch(errorToast) }] }); }
    else if (event === "update_progress") updateProgress(data);
    else if (event === "notify") { S.notes.push({ ...data, seen: false }); renderBell(); toast(data.title, data.text, { kind: data.kind === "error" ? "error" : "info" }); }
    else if (event === "health") { const now = Date.now(); if (!S.lastHealth || now - S.lastHealth > 15000) { S.lastHealth = now; toast("Recording problem", data.text, { kind: "error", ms: 8000 }); } }
  };
}
function onClipSaved({ entries, game, failed }) {
  if (entries[0]) S.notes.push({ kind: "clip", title: `Clip saved from ${game || "your game"}`, text: fmt(entries[0].duration || 0, 0), id: entries[0].id, seen: true });
  flashPill();
  bus.emit("flash");
  loadLibrary(entries.map((x) => x.id));
  const first = entries[0];
  setTimeout(() => toast(`Saved ${fmtLen(Math.round(first.duration || 0))} from ${game}`, entries.length > 1 ? `${entries.length} videos, one per source` : first.title, {
    thumb: `${BASE}thumb/${first.id}.jpg?t=${Date.now()}`,
    actions: [{ label: "Edit", primary: true, run: () => openEditor(first.id) }, { label: "Copy", run: () => api("copy_files", { ids: [first.id] }).then(() => toast("Copied", "Paste it into Discord with Ctrl+V")).catch(errorToast) }],
  }), 350);
}

/* ------------------------------------------------------------------ onboarding */
const PRESETS = [
  ["balanced", "Balanced", "1080p, 60 FPS, high quality. Great for most PCs.", { resolution: "1080", fps: 60, quality: "high" }],
  ["quality", "High quality", "Native resolution, 60 FPS, very sharp. Uses more disk.", { resolution: "native", fps: 60, quality: "ultra" }],
  ["fps", "Maximum FPS", "Smooth 120 FPS at 1080p for fast games.", { resolution: "1080", fps: 120, quality: "high" }],
  ["competitive", "Competitive", "1080p at 144 FPS with lighter files.", { resolution: "1080", fps: 144, quality: "medium" }],
  ["creator", "Content creation", "Native, 60 FPS, ultra quality and 5-minute long clips.", { resolution: "native", fps: 60, quality: "ultra", clip_long_seconds: 300 }],
  ["low", "Low-end PC", "720p at 30 FPS, easy on older hardware.", { resolution: "720", fps: 30, quality: "medium" }],
];
function onboarding() {
  const s = S.state.settings;
  const draft = { test: true, preset: "auto", clip_seconds: s.clip_seconds, audio_game: s.audio_game, audio_discord: s.audio_discord, audio_mic: s.audio_mic, theme: s.ui.theme, hotkey: s.hotkeys.clip };
  let step = 0;
  const box = modal(null, null, h("div"), null, { cls: "onb", sticky: true });
  const rec = () => S.state.settings.smart_setup?.recommended;
  const presets = () => [["auto", "Auto: recommended for this PC", rec() ? smartLabel(rec().settings) : "Checking your PC...", rec()?.settings || {}], ...PRESETS];
  bus.on("state", () => { if (box.isConnected && step === 1) render(); });
  const steps = [
    () => [h("img", { src: "ui/img/wave.png", alt: "", style: { width: "120px", display: "block", filter: "drop-shadow(0 0 18px rgba(130,191,240,.3))" } }), h("h2", {}, "Make every moment matter."),
      h("p", {}, "Waver keeps the last moments of your game ready to save, so you never miss a play. No account, no uploads and no ads. Everything stays on this PC."),
      h("p", { class: "hint" }, "This takes about a minute. You can change everything later in Settings.")],
    () => [h("h2", {}, "How should clips look?"),
      h("p", {}, rec() ? rec().reasons.join(" ") : "Waver is checking this PC's graphics card and testing its encoders..."),
      S.state.settings.smart_setup?.hardware ? h("p", { class: "hint" }, hwLine(S.state.settings.smart_setup.hardware)) : null,
      h("div", { class: "presets" }, presets().map(([id, t, d]) => h("button", { class: "preset" + (draft.preset === id ? " on" : "") + (id === "auto" ? " auto" : ""), onclick: () => { draft.preset = id; render(); } }, h("b", {}, t), h("span", {}, d))))],
    () => [h("h2", {}, "Your clip key"), h("p", {}, "Press it in any game to save what just happened."),
      h("div", { class: "set-row", style: { gridTemplateColumns: "160px 1fr" } }, h("div", { class: "lbl" }, "Save clip"), h("div", { class: "ctl" }, keybindButton(draft.hotkey, (v) => { draft.hotkey = v; render(); }))),
      h("div", { class: "set-row", style: { gridTemplateColumns: "160px 1fr" } }, h("div", { class: "lbl" }, "Clip length"),
        h("div", { class: "ctl" }, h("div", { class: "seg" }, [15, 30, 60, 120].map((v) => h("button", { class: draft.clip_seconds === v ? "on" : "", onclick: () => { draft.clip_seconds = v; render(); } }, fmtLen(v))))))],
    () => [h("h2", {}, "Sound"), h("p", {}, "Each source is saved on its own track, so you can turn Discord down or mute your mic later."),
      h("div", { class: "rows" }, [["audio_game", "Game & PC", "Everything you hear except Discord", "var(--t-game)"], ["audio_discord", "Discord", "Voice chat, on its own track", "var(--t-discord)"], ["audio_mic", "Microphone", "Your voice", "var(--t-mic)"]]
        .map(([k, n, d, c]) => h("div", { class: "ritem", style: { "--c": c } }, h("span", { class: "stripe" }), h("div", {}, h("div", { class: "name" }, n), h("div", { class: "desc" }, d)),
          h("label", { class: "switch" }, h("input", { type: "checkbox", checked: draft[k], onchange: (e) => (draft[k] = e.target.checked) }), h("span")))))],
    () => [h("h2", {}, "You're ready."), h("p", {}, `Start a game and press ${prettyKey(draft.hotkey)}. Your clip shows up in the library a second later, ready to trim, edit and share.`),
      h("div", { class: "rows" }, h("div", { class: "ritem" }, h("span", { class: "stripe", style: { background: "var(--accent)" } }), h("div", {}, h("div", { class: "name" }, "Clips folder"), h("div", { class: "desc mono" }, s.clips_dir)), h("span"))),
      h("label", { class: "check-line" }, h("input", { type: "checkbox", checked: draft.test, onchange: (e) => (draft.test = e.target.checked) }), "Test my recording now (about 10 seconds)")],
  ];
  const finish = async () => {
    const preset = (presets().find((p) => p[0] === draft.preset) || PRESETS[0])[3];
    await saveSettings({ ...preset, clip_seconds: draft.clip_seconds, audio_game: draft.audio_game, audio_discord: draft.audio_discord, audio_mic: draft.audio_mic,
      hotkeys: { clip: draft.hotkey }, ui: { onboarded: true } });
    closeLayer();
    toast("All set", `Press ${prettyKey(draft.hotkey)} in a game to save a clip.`);
    if (draft.test) setTimeout(recordingDoctor, 1200);
  };
  const render = () => {
    put(box, h("div", { class: "steps" }, steps.map((_, i) => h("i", { class: i <= step ? "on" : "" }))),
      h("div", { class: "pane" }, steps[step]()),
      h("div", { class: "foot" }, step === 0 ? h("button", { class: "btn ghost", onclick: () => saveSettings({ ui: { onboarded: true } }).then(closeLayer) }, "Skip setup")
        : h("button", { class: "btn ghost", onclick: () => { step--; render(); } }, "Back"),
        h("button", { class: "btn primary", onclick: () => (step === steps.length - 1 ? finish() : (step++, render())) }, step === 0 ? "Get started" : step === steps.length - 1 ? "Start clipping" : "Continue")));
  };
  render();
}

/* reusable keybind recorder */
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
function keybindButton(value, onSet, onError) {
  const kb = h("button", { class: "keybind", "data-tip": "Click, then press the keys you want" }, prettyKey(value));
  kb.addEventListener("click", () => {
    kb.classList.add("listening"); kb.textContent = "Press your keys...";
    const stop = () => { removeEventListener("keydown", onKey, true); kb.classList.remove("listening"); kb.textContent = prettyKey(value); };
    const onKey = (e) => {
      e.preventDefault(); e.stopPropagation();
      if (e.key === "Escape") return stop();
      if (e.key === "Backspace" && !e.ctrlKey && !e.altKey && !e.shiftKey) { stop(); return onSet(""); }
      if (["Control", "Shift", "Alt", "Meta"].includes(e.key)) return;
      const key = keyFromEvent(e);
      if (!key) { stop(); return onError?.("That key can't be used. Try an F key or a combo like Ctrl + Shift + C."); }
      const mods = [e.ctrlKey && "ctrl", e.altKey && "alt", e.shiftKey && "shift"].filter(Boolean);
      if (!mods.length && /^([A-Z0-9]|space|tab|backquote|minus|equal|comma|period|slash|semicolon|quote)$/.test(key)) { stop(); return onError?.("On its own, that key would stop working while you type. Add Ctrl, Alt or Shift."); }
      removeEventListener("keydown", onKey, true);
      value = [...mods, key].join("+");
      kb.classList.remove("listening"); kb.textContent = prettyKey(value);
      onSet(value);
    };
    addEventListener("keydown", onKey, true);
  });
  return kb;
}

/* ------------------------------------------------------------------ Waver title bar (Labs) */
function enableTitlebar(ws) {
  document.body.classList.add("frameless");
  $("#titlebar").hidden = false;
  $("#resize-edges").hidden = false;
  const maxIcon = (m) => ($("#tb-max").innerHTML = m ? '<svg viewBox="0 0 24 24"><rect x="5.5" y="8.5" width="10" height="10" rx="2"/><path d="M9 5.5h7.5a2 2 0 0 1 2 2V15"/></svg>' : '<svg viewBox="0 0 24 24"><rect x="6.5" y="6.5" width="11" height="11" rx="2"/></svg>');
  const apply = (w) => { document.body.classList.toggle("maxed", !!w.maximized); maxIcon(w.maximized); $("#tb-max").dataset.tip = w.maximized ? "Restore" : "Maximise"; $("#tb-max").setAttribute("aria-label", $("#tb-max").dataset.tip); };
  apply(ws);
  bus.on("window", apply);
  $("#tb-min").onclick = () => api("win_minimize");
  $("#tb-max").onclick = () => api("win_maximize");
  $("#tb-full").onclick = () => api("win_fullscreen");
  $("#tb-close").onclick = () => api("win_close");
  $("#tb-drag").addEventListener("dblclick", () => api("win_maximize"));
  $$("#resize-edges i").forEach((el) => el.addEventListener("mousedown", (e) => { if (e.button === 0) { e.preventDefault(); api("win_resize", { edge: el.dataset.edge }); } }));
  addEventListener("keydown", (e) => { if (e.key === "F11") { e.preventDefault(); api("win_fullscreen"); } });
  bus.on("page", (p) => ($("#tb-page").textContent = p));
}

/* ------------------------------------------------------------------ boot */
(async function init() {
  const started = Date.now();
  try { await loadState(); } catch (e) { errorToast(e); }
  await loadLibrary().catch(errorToast);
  connect();
  go("home", null, { noHistory: true });
  api("win_state").then((ws) => ws.custom && enableTitlebar(ws)).catch(() => {});
  setTimeout(() => { $("#splash").classList.add("out"); setTimeout(() => $("#splash").remove(), 400); }, Math.max(0, 900 - (Date.now() - started)));
  if (S.state && !S.state.settings.ui.onboarded) setTimeout(onboarding, 1000);
  setInterval(() => { if (S.page === "library" || S.page === "home") $$(".card .ago, .row-link .ago").forEach((el) => (el.textContent = ago(el.dataset.t))); }, 60000);
})();
