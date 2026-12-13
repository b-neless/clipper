"use strict";
/* Waver pages: Home, Capture, Exports, Storage, Performance, Settings. */

const isPage = (p) => S.page === p;
const pageEl = (p) => $(`[data-page="${p}"]`);
const sw = (checked, onchange, opts = {}) => h("label", { class: "switch", style: opts.c ? { "--c": opts.c } : null, "data-tip": opts.tip },
  h("input", { type: "checkbox", checked, disabled: opts.disabled, "aria-label": opts.label || "Toggle", onchange: (e) => onchange(e.target.checked) }), h("span"));
const segc = (options, current, onpick) => h("div", { class: "seg", role: "group" }, options.map(([v, l, small]) =>
  h("button", { class: String(current) === String(v) ? "on" : "", "aria-pressed": String(current) === String(v), onclick: () => onpick(v) }, l, small ? h("small", {}, small) : null)));
function liveSources() {
  return (S.status?.sources || []).map((s) => {
    const cls = s.state === "recording" ? "recording" : s.state === "waiting" ? "waiting" : s.state === "error" ? "error" : "";
    const txt = s.state === "recording" ? "Recording" : s.state === "waiting" ? "Waiting for it" : s.state === "error" ? "Problem" : "";
    return [s, cls, txt];
  });
}

/* ================================================================ HOME */
PAGES.home = { render: renderHome, status: homeStatus, leave() { LV.sel.clear(); $(".selbar")?.remove(); try { localStorage.setItem(HOME_SEEN, String(Date.now())); } catch { /* storage off */ } } };
const homeCount = () => (ui().home_recent || 12);
bus.on("status", () => isPage("home") && homeStatus());
bus.on("library", () => isPage("home") && renderHome());
bus.on("state", () => isPage("home") && homeStatus());
bus.on("flash", () => { const w = $("#home-wave"); if (w) { w.classList.add("flash"); setTimeout(() => w.classList.remove("flash"), 500); } });

/* Home, laid out like Medal's: a slim status bar, then labelled rows of clips you scroll sideways. Medal's own rows are a
   social feed (friends, trending, top 10s); Waver has no accounts, so every row here is built from YOUR library only -
   nothing is invented: newest clips (with how many are new since you last looked), your clipping streak, your games,
   favourites, a row per recent game, and full recordings. */
const HOME_SEEN = "waver.homeSeen";
const dayKeyOf = (d) => `${d.getFullYear()}-${d.getMonth() + 1}-${d.getDate()}`;
function clipStreak(items) {   // days in a row (ending today, or yesterday if nothing yet today) with at least one clip
  const days = new Set(items.map((e) => dayKeyOf(new Date(e.created))));
  const d = new Date(); if (!days.has(dayKeyOf(d))) d.setDate(d.getDate() - 1);
  let n = 0; while (days.has(dayKeyOf(d))) { n++; d.setDate(d.getDate() - 1); }
  const week = [];
  for (let i = 6; i >= 0; i--) { const x = new Date(); x.setDate(x.getDate() - i); week.push({ on: days.has(dayKeyOf(x)), label: x.toLocaleDateString(undefined, { weekday: "narrow" }), today: i === 0 }); }
  const since = Date.now() - 7 * 864e5;
  return { n, week, thisWeek: items.filter((e) => new Date(e.created).getTime() >= since).length };
}
function homeRow(title, items, opts = {}) {   // a Medal-style row: title, optional link, arrows, cards you scroll sideways
  if (!items.length) return null;
  const track = h("div", { class: "hrow" + (opts.tiles ? " tiles" : " home-grid") + (LV.sel.size ? " selecting" : "") }, opts.tiles ? items : items.map(card));
  const scroll = (dir) => track.scrollBy({ left: dir * track.clientWidth * 0.9, behavior: "smooth" });
  requestAnimationFrame(() => rowArrows(track));
  return h("section", { class: "home-row" },
    h("div", { class: "row-head" }, h("h2", {}, title, opts.badge ? h("span", { class: "count new" }, opts.badge) : null),
      h("div", { class: "row-tools" },
        opts.more ? h("button", { class: "btn ghost small", onclick: opts.more }, "See all") : null,
        h("button", { class: "icon-btn", "aria-label": `Scroll ${title} left`, onclick: () => scroll(-1), html: icon("left") }),
        h("button", { class: "icon-btn", "aria-label": `Scroll ${title} right`, onclick: () => scroll(1), html: icon("right") }))),
    track);
}
/* Like Medal, a row's arrows only show when there's more to scroll to. */
function rowArrows(track) {
  const tools = track.previousElementSibling?.querySelectorAll(".row-tools .icon-btn"); if (!tools) return;
  const more = track.scrollWidth > track.clientWidth + 2;
  tools.forEach((b) => (b.hidden = !more));
}
addEventListener("resize", () => isPage("home") && $$(".hrow").forEach(rowArrows));
function openGame(game) { go("library"); Object.assign(LV, { kind: "all", game, page: 1 }); renderLibrary(); }   // set after going: opening the library resets its filters
async function renderHome() {
  const page = pageEl("home");
  const items = S.lib.items, vids = items.filter((e) => e.kind !== "screenshot");
  const clips = vids.filter((e) => e.kind !== "recording");
  const recent = vids.slice(0, Math.max(12, homeCount()));
  LV.grid = recent;
  const hk = S.state?.settings.hotkeys || {};
  let seen = 0; try { seen = +localStorage.getItem(HOME_SEEN) || 0; } catch { /* storage off */ }
  const fresh = seen ? vids.filter((e) => new Date(e.created).getTime() > seen).length : 0;
  const games = [...vids.reduce((m, e) => { if (e.game) { const g = m.get(e.game) || { name: e.game, n: 0, last: e }; g.n++; if (e.created > g.last.created) g.last = e; m.set(e.game, g); } return m; }, new Map()).values()]
    .sort((a, b) => b.last.created.localeCompare(a.last.created));
  const st = clipStreak(clips);
  const gameTile = (g) => h("button", { class: "game-tile", onclick: () => openGame(g.name), "data-tip": `See your ${g.name} clips` },
    h("img", { src: `${BASE}thumb/${g.last.id}.jpg`, alt: "", loading: "lazy" }),
    h("span", { class: "gt-name" }, g.name), h("span", { class: "gt-n" }, `${g.n} clip${g.n === 1 ? "" : "s"}`));
  const streakCard = h("div", { class: "streak-card" },
    h("div", { class: "sc-top" }, h("span", { class: "sc-n" }, st.n), h("span", { class: "sc-l" }, st.n === 1 ? "day streak" : "day streak", h("small", {}, st.n ? "Days in a row you've clipped" : "Clip something today to start one"))),
    h("div", { class: "sc-week" }, st.week.map((d) => h("span", { class: "sc-day" + (d.on ? " on" : "") + (d.today ? " today" : "") }, h("i"), d.label))),
    h("div", { class: "sc-foot" }, `${st.thisWeek} clip${st.thisWeek === 1 ? "" : "s"} this week`));
  put(page,
    h("div", { class: "home medal" },
      h("header", { class: "home-bar" }, h("div", { class: "status", id: "home-status" }), h("div", { class: "acts", id: "home-acts" })),
      vids.length ? [
        homeRow("Catch up", recent, { badge: fresh ? `${fresh} new` : null, more: () => go("library") }),
        h("section", { class: "home-pair" }, streakCard, h("div", { class: "home-continue", id: "home-projects" })),
        homeRow("Your games", games.map(gameTile), { tiles: true }),
        homeRow("Favourites", vids.filter((e) => e.favorite), { more: () => go("library", { scope: "favorites" }) }),
        games.slice(0, 3).map((g) => homeRow(g.name, vids.filter((e) => e.game === g.name).slice(0, 16), { more: () => openGame(g.name) })),
        homeRow("Recordings", vids.filter((e) => e.kind === "recording").slice(0, 16), { more: () => go("library", { scope: "recordings" }) }),
      ] : h("div", { class: "empty", style: { margin: "40px 0 0" } }, h("h2", {}, "Your clips land here"), h("p", {}, `Press ${prettyKey(hk.clip)} after something good happens.`))));
  homeStatus();
  const projects = await api("projects").catch(() => []);
  if (isPage("home") && $("#home-projects")) put($("#home-projects"), h("h3", {}, "Continue editing"),
    projects.length ? projects.slice(0, 3).map((p) => h("button", { class: "row-link", onclick: () => openEditor(p.clip.id) }, h("img", { src: `${BASE}thumb/${p.clip.id}.jpg`, alt: "" }),
      h("span", { class: "t" }, h("b", {}, p.clip.title), h("span", { class: "ago", "data-t": new Date(p.saved * 1000).toISOString() }, `Edited ${ago(new Date(p.saved * 1000).toISOString())}`))))
      : h("p", { class: "hint" }, "Open a clip in the editor and it shows up here."));
}
function homeStatus() {
  if (!$("#home-status")) return;
  const st = S.status || {}, s = S.state || {};
  const srcs = st.sources || [];
  const live = st.recording && srcs.some((x) => x.state === "recording");
  const broken = srcs.filter((x) => x.state === "error");
  const len = st.clip_seconds || 30, hk = s.settings?.hotkeys || {};
  let dot = "", text, action = null;
  if (!s.ffmpeg?.found && s.booted) { dot = "bad"; text = "Waver needs a repair"; action = h("button", { class: "btn small", onclick: () => go("settings") }, "Repair"); }
  else if (broken.length) { dot = "bad"; text = `${broken[0].label} isn't recording`; action = h("button", { class: "btn small", onclick: () => go("capture") }, "Fix"); }
  else if (st.session) { dot = "live"; text = `Recording ${st.session.game}, ${fmtDur(st.session.elapsed)}`; }
  else if (st.filling) { dot = "live"; text = `Saving ${fmtLen(st.filling.seconds)}, ${fmtDur(st.filling.left)} to go`; }
  else if (live) { dot = "live"; text = `${prettyKey(hk.clip) || "F8"} saves the last ${fmtLen(len)}`; }
  else if (!s.booted) { text = "Starting up"; }
  else { const waiting = srcs.find((x) => x.state === "waiting"); text = waiting ? (waiting.detail || "Waiting for the window") : "Getting capture ready"; }
  const game = st.game?.name;
  put($("#home-status"), h("span", { class: "dot " + dot }), h("span", { class: "st-text" }, text),
    h("span", { class: "game" + (game ? "" : " none") }, ic("gamepad"), game || "Waiting for game"), action);
  const acts = $("#home-acts");
  const key = `${live}${!!st.session}${st.recording}${!!st.filling}${len}${hk.clip}`;
  if (acts.dataset.k === key) return;
  acts.dataset.k = key;
  const on = st.recording || live;
  put(acts,
    st.filling ? h("button", { class: "btn primary", onclick: () => api("save_now") }, "Save now")
      : h("button", { class: "btn primary", disabled: !s.ffmpeg?.found, onclick: () => api("clip_now"), "data-tip": `Save the last ${fmtLen(len)}` }, ic("film"), "Save clip", h("kbd", {}, prettyKey(hk.clip) || "F8")),
    st.session ? h("button", { class: "btn rec", onclick: () => api("record", { on: false }) }, ic("stop"), "Stop")
      : h("button", { class: "btn", disabled: !on, onclick: () => api("record", { on: true }) }, ic("record"), "Record"),
    h("button", { class: "btn", disabled: !on, onclick: () => api("screenshot") }, ic("shot"), "Screenshot"));
}

/* The strip under the clip key: how loud your audio has been over the clip length, right edge = now.
   It fills in from the moment Home is open (Waver doesn't keep a level history in the background). */
const HomeWave = { bins: [], at: 0, step: 0.25 };
function homeWaveResize() {
  const c = $("#home-wave canvas");
  if (!c) return;
  const r = c.getBoundingClientRect(), dpr = devicePixelRatio || 1;
  c.width = Math.round(r.width * dpr); c.height = Math.round(r.height * dpr);
  drawHomeWave();
}
addEventListener("resize", () => isPage("home") && homeWaveResize());
Meters.onFrame = (now) => {
  const c = $("#home-wave canvas");
  if (!c) return;
  const len = S.status?.clip_seconds || 30, n = Math.min(160, Math.max(90, Math.round(len / HomeWave.step)));
  const fresh = now - Meters.at < 400;
  const v = fresh ? Math.max(0, ...Object.values(Meters.target).map(meterPos)) : 0;
  const binMs = (len / n) * 1000;
  if (HomeWave.bins.length !== n) { HomeWave.bins = new Array(n).fill(null); HomeWave.at = now; }
  while (now - HomeWave.at >= binMs) { HomeWave.bins.shift(); HomeWave.bins.push(null); HomeWave.at += binMs; }
  const last = HomeWave.bins.length - 1;
  HomeWave.bins[last] = Math.max(HomeWave.bins[last] ?? 0, v);
  drawHomeWave();
};
function drawHomeWave() {
  const c = $("#home-wave canvas");
  if (!c || !c.width) return;
  const g = c.getContext("2d"), W = c.width, H = c.height, bins = HomeWave.bins, n = bins.length || 1;
  const cs = getComputedStyle(c);
  g.clearRect(0, 0, W, H);
  const bw = W / n, mid = H / 2;
  for (let i = 0; i < n; i++) {
    const v = bins[i];
    const hgt = v == null ? 2 : Math.max(2, v * (H - 6));
    g.fillStyle = v == null ? cs.getPropertyValue("--wave-empty") : cs.getPropertyValue("--wave-on");
    g.fillRect(i * bw + bw * 0.18, mid - hgt / 2, Math.max(1, bw * 0.64), hgt);
  }
}

/* ================================================================ CAPTURE */
PAGES.capture = { render: renderCapture };
bus.on("status", () => isPage("capture") && captureLive());
bus.on("state", () => isPage("capture") && renderCapture());
let captureTimer;
function renderCapture() {
  const st = S.state, s = st.settings, page = pageEl("capture");
  const notes = [];
  if (st.platform !== "windows") notes.push(h("div", { class: "note info" }, h("span", {}, h("b", {}, "Preview mode. "), "This isn't Windows, so Waver records test pictures and tones instead of your screen.")));
  if (!st.ffmpeg.found) notes.push(h("div", { class: "note" }, h("span", {}, h("b", {}, "Waver's video engine is missing. "), st.app.installed ? "Repair Waver to put it back. Your clips and settings stay." : "This developer copy needs ffmpeg on PATH."), st.app.installed ? h("button", { class: "btn", onclick: () => api("repair").catch(errorToast) }, "Repair Waver") : null));
  else if (!st.ffmpeg.windows) notes.push(h("div", { class: "note" }, h("span", {}, h("b", {}, "Recording single windows isn't available in this copy's video engine. "), "Screens work. ", st.app.installed ? "Repair Waver to restore it." : "Use FFmpeg 8.1 or newer."), st.app.installed ? h("button", { class: "btn", onclick: () => api("repair").catch(errorToast) }, "Repair Waver") : null));
  if (!st.per_app_audio) notes.push(h("div", { class: "note" }, h("span", {}, "Separate Discord audio needs Windows 10 version 2004 or newer.")));
  const screens = st.screens.length ? st.screens : s.screens.map((i) => ({ index: i, label: `Screen ${i + 1}` }));
  const track = (id, name, desc, key, extra, i) => {
    const on = key ? s[key] : true;
    return h("div", { class: "ritem" + (on ? "" : " off"), style: { "--c": trackColor(name, i) } }, h("span", { class: "stripe" }),
      h("div", {}, h("div", { class: "name" }, name), h("div", { class: "desc" }, desc)),
      h("div", { class: "controls" }, extra, h("div", { class: "meter", "data-tip": "Live level" }, h("b", { "data-meter": id })), key ? sw(on, (v) => saveSettings({ [key]: v }), { c: trackColor(name, i), label: name }) : null));
  };
  const micSel = h("select", { "aria-label": "Microphone", onchange: (e) => saveSettings({ mic_device: e.target.value }) }, h("option", { value: "" }, "Windows default mic"), s.mic_device ? h("option", { value: s.mic_device }, s.mic_device) : null);
  micSel.value = s.mic_device;
  api("microphones").then((m) => { put(micSel, h("option", { value: "" }, "Windows default mic"), m.map((x) => h("option", { value: x }, x))); micSel.value = s.mic_device; }).catch(() => {});
  const doc = S.doctor;
  const ready = h("div", { class: "readiness" + (doc ? (doc.ok ? " good" : " bad") : "") },
    h("div", { class: "rd-text" }, h("b", {}, doc ? doc.title : "Is recording working?"),
      h("span", {}, doc ? `Tested ${ago(new Date(doc.checked_at * 1000).toISOString())}. ${doc.steps.filter((x) => x.status === "fail").length} problems, ${doc.steps.filter((x) => x.status === "warn").length} things to check.` : "Record a few real seconds from every source and check the picture and each audio track.")),
    h("button", { class: "btn primary", onclick: recordingDoctor }, ic("record"), doc ? "Test again" : "Test my recording"));
  put(page,
    h("div", { class: "page-title" }, h("h1", {}, "Capture setup"), h("span", { class: "sub" }, "What Waver records, and how")),
    ready,
    notes,
    h("div", { class: "section" }, h("header", {}, h("h2", {}, "Monitors"),
      screens.length > 1 && screens.some((sc) => !s.screens.includes(sc.index)) ? h("button", { class: "btn ghost", onclick: () => saveSettings({ screens: screens.map((sc) => sc.index) }) }, "Record all") : null,
      h("button", { class: "btn ghost", onclick: async () => { await api("screens", { refresh: true }); loadState(); } }, ic("refresh"), "Refresh")),
      h("p", { class: "hint" }, screens.length > 1 ? "Pick the monitors to capture. Each one is saved as its own video, and every clip grabs the last few minutes of each." : "Each monitor is saved as its own video. Add more monitors to pick between them."),
      h("div", { class: "screens" }, screens.map((sc) => {
        const on = s.screens.includes(sc.index);
        return h("button", { class: "screen" + (on ? " on" : ""), "data-screen": sc.index, "aria-pressed": on, onclick: () => {
            const next = on ? s.screens.filter((i) => i !== sc.index) : [...s.screens, sc.index];
            if (!next.length && !s.windows.length) return toast("Keep at least one monitor or window", "Waver needs something to record.", { kind: "error" });
            saveSettings({ screens: next });
          } },
          h("div", { class: "shot" }, h("img", { src: `${BASE}live/screen/${sc.index}.jpg?t=${Date.now()}`, alt: "" }), sc.primary ? h("span", { class: "tag" }, "Primary") : null),
          h("div", { class: "row" }, h("span", { class: "check" + (on ? " on" : ""), html: icon("check") }), h("b", {}, sc.label), sc.width ? h("span", { class: "res" }, `${sc.width}×${sc.height}`) : null,
            h("span", { class: "rec-state", "data-state": `screen-${sc.index}` })));
      }))),
    h("div", { class: "section" }, h("header", {}, h("h2", {}, "App windows"), h("button", { class: "btn", disabled: !st.ffmpeg.windows, onclick: addWindow }, ic("plus"), "Add a window")),
      h("p", { class: "hint" }, "Records just that window, even with other windows on top. If the app closes, Waver waits and picks it up again."),
      h("div", { class: "rows" }, s.windows.length ? s.windows.map((w) => {
        const id = "window-" + w.exe.replace(/[^\w\- .]+/g, " ").replace(/\s+/g, " ").trim().replace(/[ .]+$/, "");
        return h("div", { class: "ritem", style: { "--c": "var(--raised)" } }, h("span", { class: "stripe" }), h("div", {}, h("div", { class: "name" }, w.title || w.exe), h("div", { class: "desc" }, w.exe)),
          h("div", { class: "controls" }, h("span", { class: "rec-state", "data-state": id }),
            h("button", { class: "icon-btn", "data-tip": "Stop recording this window", onclick: () => { const next = s.windows.filter((x) => x.exe !== w.exe); if (!next.length && !s.screens.length) return toast("Keep at least one screen or window", null, { kind: "error" }); saveSettings({ windows: next }); } }, ic("x"))));
      }) : h("p", { class: "hint" }, "No windows yet. Add one to record a single game or app."))),
    h("div", { class: "section" }, h("header", {}, h("h2", {}, "Audio tracks"), h("button", { class: "btn", disabled: !st.per_app_audio, onclick: addAppTrack }, ic("plus"), "Add an app")),
      h("p", { class: "hint" }, "Every track is saved separately inside the same video, so later you can turn Discord down, mute your mic for a moment, or drop a track."),
      h("div", { class: "rows" },
        track("game", "Game & PC", st.per_app_audio ? "Everything you hear except Discord" : "Everything you hear", "audio_game"),
        st.per_app_audio ? track("discord", "Discord", "Voice chat and sounds from Discord", "audio_discord") : null,
        track("mic", "Mic", "Your microphone", "audio_mic", micSel),
        s.audio_apps.map((a, i) => track("app:" + a.exe, a.name, `Only sound from ${a.exe}`, null, h("button", { class: "icon-btn", "data-tip": "Remove track", onclick: () => saveSettings({ audio_apps: s.audio_apps.filter((x) => x.exe !== a.exe) }) }, ic("x")), i)))),
    h("div", { class: "section" }, h("header", {}, h("h2", {}, "Recording")),
      h("p", { class: "hint" }, "Capture runs the whole time Waver is open, so the clip key always grabs the last few minutes. Full recordings are the longer videos you start and stop yourself."),
      h("div", { class: "set-row" }, h("div", { class: "lbl" }, "Full recordings", h("small", {}, "Record whole sessions automatically when a game starts, or only when you press the record key")),
        h("div", { class: "ctl" }, segc([["manual", "When I press record"], ["sessions", "Every game session"]], s.record_mode, (v) => saveSettings({ record_mode: v })))),
      h("div", { class: "set-row" }, h("div", { class: "lbl" }, "Start with the lead-up", h("small", {}, "A full recording begins with the seconds already captured before you pressed record")),
        h("div", { class: "ctl" }, sw(s.record_include_buffer, (v) => saveSettings({ record_include_buffer: v }), { label: "Include the lead-up" })))));
  captureLive();
  clearInterval(captureTimer);
  captureTimer = setInterval(() => { if (!isPage("capture")) return clearInterval(captureTimer); $$(".screen .shot img").forEach((img) => { img.src = `${BASE}live/screen/${img.closest("[data-screen]").dataset.screen}.jpg?t=${Date.now()}`; }); }, 4000);
}
function captureLive() {
  startMeters();
  const map = Object.fromEntries(liveSources().map(([x, cls, txt]) => [x.id, [cls, txt]]));
  $$("[data-state]").forEach((el) => { const [cls, txt] = map[el.dataset.state] || ["", ""]; el.className = "rec-state " + cls; el.textContent = txt; });
}
async function addWindow() {
  const list = h("div", {}, h("p", { class: "hint" }, "Looking for open windows..."));
  modal("Add a window", "Pick the game or app to record. Only that window is recorded.", list, [h("button", { class: "btn ghost", onclick: closeLayer }, "Cancel")]);
  try {
    const wins = await api("windows"), s = S.state.settings;
    const have = new Set(s.windows.map((w) => w.exe.toLowerCase()));
    put(list, wins.filter((w) => !have.has(w.exe.toLowerCase())).map((w) => h("button", { class: "pick", onclick: () => { closeLayer(); saveSettings({ windows: [...s.windows, { exe: w.exe, title: w.title }] }); } },
      h("div", { class: "pv" }, w.minimized ? "Minimized" : h("img", { src: `${BASE}live/window/${w.hwnd}.jpg`, alt: "", onerror: (e) => e.target.replaceWith(w.exe.slice(0, 1).toUpperCase()) })),
      h("div", {}, h("b", {}, w.title), h("span", {}, `${w.exe}, ${w.width}×${w.height}`)))) || h("p", { class: "hint" }, "No other windows are open."));
  } catch (e) { put(list, h("p", {}, String(e.message))); }
}
async function addAppTrack() {
  const list = h("div", {}, h("p", { class: "hint" }, "Looking for running apps..."));
  modal("Add an app as its own track", "Its sound gets a separate track (it stays in Game & PC too).", list, [h("button", { class: "btn ghost", onclick: closeLayer }, "Cancel")]);
  try {
    const apps = await api("running_apps"), s = S.state.settings;
    const have = new Set(s.audio_apps.map((a) => a.exe.toLowerCase()));
    put(list, apps.filter((a) => !have.has(a.exe.toLowerCase())).map((a) => h("button", { class: "pick simple", onclick: () => { closeLayer(); saveSettings({ audio_apps: [...s.audio_apps, a] }); } }, h("div", {}, h("b", {}, a.name), h("span", {}, a.exe)))));
  } catch (e) { put(list, h("p", {}, String(e.message))); }
}

/* ================================================================ EXPORTS */
PAGES.exports = { render: renderExports };
bus.on("export", (job) => {
  if (job.state === "done" && job.entry) { loadLibrary([job.entry.id]); if (!isPage("editor")) toast(`Exported ${job.title}`, fmtBytes(job.size), { thumb: `${BASE}thumb/${job.entry.id}.jpg?t=${Date.now()}`, actions: [{ label: "Copy", run: () => api("copy_files", { ids: [job.entry.id] }).then(() => toast("Copied", "Paste it into Discord with Ctrl+V")) }, { label: "Play", primary: true, run: () => api("open_clip", { id: job.entry.id }) }] }); }
  else if (job.state === "done" && !isPage("editor")) toast(`Exported ${job.title}`, fmtBytes(job.size), { actions: [{ label: "Show", run: () => api("show_in_folder", { path: job.path }) }] });
  else if (job.state === "error" && !isPage("editor")) toast(`Export failed: ${job.title}`, job.error, { kind: "error" });
  if (isPage("exports")) renderExports();
});
async function renderExports() {
  const data = await api("exports").catch(() => ({ jobs: [], history: [] }));
  if (!isPage("exports")) return;
  const active = data.jobs.filter((j) => ["queued", "running"].includes(j.state));
  const recent = data.jobs.filter((j) => !["queued", "running"].includes(j.state));
  const title = h("div", { class: "page-title" }, h("h1", {}, "Exports"), h("span", { class: "sub" }, "One at a time, so your game keeps its frame rate"));
  if (!data.jobs.length && !data.history.length) return put(pageEl("exports"), title, h("div", { class: "empty" }, h("h2", {}, "No exports yet"),
    h("p", {}, "Open a clip and press Export, or select clips in the library and pick Export for Discord or Combine."), h("button", { class: "btn primary", onclick: () => go("library") }, ic("film"), "Go to clips")));
  put(pageEl("exports"), title,
    h("div", { class: "section" }, h("header", {}, h("h2", {}, active.length ? `In progress (${active.length})` : "Nothing exporting")),
      active.length ? h("div", { class: "jobs" }, active.map((j) => h("div", { class: "job" }, h("div", {}, h("b", {}, j.title), h("div", { class: "hint" }, j.state === "queued" ? "Waiting its turn" : `${Math.round(j.progress * 100)}%${j.eta != null ? `, about ${fmtDur(j.eta)} left` : ""}`)),
        h("button", { class: "btn small", onclick: () => api("export_cancel", { job_id: j.id }) }, "Cancel"), h("div", { class: "progress" }, h("b", { style: { width: `${j.progress * 100}%` } })))))
        : h("p", { class: "hint" }, "Exports from the editor, Discord copies and combined clips show up here.")),
    recent.length ? h("div", { class: "section" }, h("header", {}, h("h2", {}, "This session")), h("div", { class: "jobs" }, recent.map((j) => h("div", { class: "job" },
      h("div", {}, h("b", {}, j.title), h("div", { class: "hint", style: j.state === "error" ? { color: "#ff8a99" } : null }, j.state === "done" ? `Done, ${fmtBytes(j.size)}` : j.state === "cancelled" ? "Cancelled" : j.error)),
      j.state === "done" ? h("div", { style: { display: "flex", gap: "6px" } }, h("button", { class: "btn small", onclick: () => api("show_in_folder", { path: j.path }) }, "Show"), h("button", { class: "btn small primary", onclick: () => api("open_clip", { path: j.path }) }, "Play")) : h("span"))))) : null,
    data.history.length ? h("div", { class: "section" }, h("header", {}, h("h2", {}, "History")), h("table", { class: "list" }, h("tr", {}, h("th", {}, "Name"), h("th", {}, "Finished"), h("th", {}, "Size"), h("th", {})),
      data.history.map((x) => h("tr", {}, h("td", {}, x.title), h("td", { class: "muted" }, ago(x.finished)), h("td", { class: "num" }, fmtBytes(x.size)),
        h("td", { style: { textAlign: "right" } }, h("button", { class: "btn small ghost", onclick: () => api("show_in_folder", { path: x.path }).catch(errorToast) }, "Show")))))) : null);
}

/* ================================================================ STORAGE */
PAGES.storage = { render: renderStorage };
async function renderStorage() {
  const st = await api("storage").catch(() => null);
  if (!st || !isPage("storage")) return;
  const s = S.state.settings, c = s.cleanup;
  const used = st.disk_total - st.disk_free;
  const kinds = [["clip", "Clips", "var(--accent)"], ["recording", "Recordings", "var(--accent-2)"], ["edit", "Edits", "var(--t-mic)"], ["screenshot", "Screenshots", "var(--t-app)"]];
  const pct = (b) => `${(b / st.disk_total) * 100}%`;
  const maxGame = Math.max(1, ...st.by_game.map((g) => g.bytes));
  const maxGb = h("input", { type: "number", min: 1, value: c.max_gb, style: { width: "90px" }, "aria-label": "Maximum size in GB", onchange: (e) => saveSettings({ cleanup: { max_gb: +e.target.value || 100 } }) });
  const maxAge = h("input", { type: "number", min: 0, value: c.max_age_days, style: { width: "90px" }, "aria-label": "Maximum age in days", onchange: (e) => saveSettings({ cleanup: { max_age_days: +e.target.value || 0 } }) });
  put(pageEl("storage"), h("div", { class: "page-title" }, h("h1", {}, "Storage"), h("span", { class: "sub mono" }, st.root),
    h("div", { class: "right" }, h("button", { class: "btn", onclick: () => api("show_in_folder") }, ic("folder"), "Open folder"))),
    h("div", { class: "section panel" }, h("h3", {}, `${fmtBytes(st.disk_free)} free of ${fmtBytes(st.disk_total)}`),
      h("div", { class: "disk" }, kinds.map(([k, , col]) => h("i", { style: { width: pct(st.by_kind[k] || 0), background: col } })), h("i", { style: { width: pct(Math.max(0, used - st.total)), background: "color-mix(in srgb, var(--faint) 45%, transparent)" } })),
      h("div", { class: "legend" }, kinds.map(([k, l, col]) => h("span", { style: { "--c": col } }, `${l} ${fmtBytes(st.by_kind[k] || 0)}`)), h("span", { style: { "--c": "color-mix(in srgb, var(--faint) 45%, transparent)" } }, `Other files ${fmtBytes(Math.max(0, used - st.total))}`))),
    h("div", { class: "section panel" }, h("h3", {}, "By game"), h("div", { class: "bars" }, st.by_game.slice(0, 12).map((g) => h("div", { class: "barrow" }, h("span", {}, `${g.game} (${g.count})`), h("div", { class: "track" }, h("i", { style: { width: `${(g.bytes / maxGame) * 100}%` } })), h("span", { class: "v" }, fmtBytes(g.bytes)))))),
    h("div", { class: "section panel" }, h("h3", {}, "Automatic cleanup"),
      h("p", { class: "hint" }, "Off unless you turn it on. Favorites, clips in folders and edits are never touched, and anything removed goes to Recently Deleted first."),
      h("div", { class: "set-row" }, h("div", { class: "lbl" }, "Clean up automatically"), h("div", { class: "ctl" }, sw(c.enabled, (v) => saveSettings({ cleanup: { enabled: v } }), { label: "Automatic cleanup" }))),
      h("div", { class: "set-row" }, h("div", { class: "lbl" }, "Keep the library under", h("small", {}, "Oldest unprotected clips go first")), h("div", { class: "ctl" }, maxGb, h("span", { class: "hint" }, "GB"))),
      h("div", { class: "set-row" }, h("div", { class: "lbl" }, "Remove clips older than", h("small", {}, "0 means never")), h("div", { class: "ctl" }, maxAge, h("span", { class: "hint" }, "days"))),
      h("div", { style: { marginTop: "12px" } }, h("button", { class: "btn", onclick: () => previewCleanup(+maxGb.value, +maxAge.value) }, "Preview what would be removed"))),
    h("div", { class: "section panel" }, h("h3", {}, "Other storage"), h("div", { class: "bars" },
      h("div", { class: "barrow" }, h("span", {}, "Recently deleted"), h("span", { class: "hint" }, `Kept ${s.trash_days} days`), h("span", { class: "v" }, fmtBytes(st.trash))),
      h("div", { class: "barrow" }, h("span", {}, "Thumbnails and editor cache"), h("button", { class: "btn small", style: { justifySelf: "start" }, onclick: () => api("clear_cache").then(() => { toast("Cache cleared"); renderStorage(); }) }, "Clear"), h("span", { class: "v" }, fmtBytes(st.cache))),
      h("div", { class: "barrow" }, h("span", {}, "Capture buffer (temporary)"), h("span", { class: "hint" }, "Rolls over automatically"), h("span", { class: "v" }, fmtBytes(st.buffer))))));
}
async function previewCleanup(gb, days) {
  const plan = await api("cleanup_plan", { max_gb: gb, max_age_days: days }).catch(errorToast);
  if (!plan) return;
  modal("Cleanup preview", plan.items.length ? `${plan.items.length} items, ${fmtBytes(plan.bytes)}. They'd move to Recently Deleted, so you can still restore them.` : "Nothing would be removed with these rules.",
    plan.items.length ? h("table", { class: "list" }, plan.items.slice(0, 200).map((i) => h("tr", {}, h("td", {}, i.title), h("td", { class: "muted" }, i.game), h("td", { class: "muted" }, i.reason), h("td", { class: "num" }, fmtBytes(i.size))))) : null,
    [h("button", { class: "btn ghost", onclick: closeLayer }, "Close"), plan.items.length ? h("button", { class: "btn danger", onclick: async () => { await api("cleanup_apply", { ids: plan.items.map((i) => i.id) }); closeLayer(); loadLibrary(); renderStorage(); toast(`Moved ${plan.items.length} items to Recently Deleted`); } }, `Remove ${plan.items.length} items now`) : null], { wide: true });
}

/* ================================================================ PERFORMANCE */
PAGES.performance = { render: renderPerf, leave() { clearInterval(perfTimer); } };
let perfTimer, perfHist = {};
function spark(values, max) {
  const w = 240, hgt = 40, pts = values.map((v, i) => `${(i / Math.max(1, values.length - 1)) * w},${hgt - (v / (max || 1)) * (hgt - 4) - 2}`).join(" ");
  return h("svg", { class: "spark", viewBox: `0 0 ${w} ${hgt}`, preserveAspectRatio: "none", html: `<polyline points="${pts}" fill="none" stroke="var(--accent)" stroke-width="1.6"/>` });
}
async function renderPerf() {
  clearInterval(perfTimer);
  const tick = async () => {
    if (!isPage("performance")) return clearInterval(perfTimer);
    const p = await api("performance").catch(() => null);
    if (!p) return;
    const metric = (lab, val, unit, extra) => h("div", { class: "metric" }, h("div", { class: "lab" }, lab), h("div", { class: "val" }, val, unit ? h("small", {}, unit) : null), extra);
    put(pageEl("performance"), h("div", { class: "page-title" }, h("h1", {}, "Performance"), h("span", { class: "sub" }, "Live numbers from the recorder and this PC")),
      p.sources.length ? p.sources.map((s) => {
        const hist = (perfHist[s.label] = [...(perfHist[s.label] || []), s.fps || 0].slice(-60));
        return h("div", { class: "section" }, h("header", {}, h("h2", {}, s.label), h("span", { class: "rec-state " + (s.state === "recording" ? "recording" : "waiting") }, s.state)),
          h("div", { class: "cards3" },
            metric("Recording FPS", s.fps ? s.fps.toFixed(0) : "-", `/ ${s.fps_target || "-"}`, spark(hist, Math.max(s.fps_target || 60, ...hist))),
            metric("Encoder speed", s.speed ? `${s.speed.toFixed(2)}×` : "-", null, h("div", { class: "hint" }, "1.00× means it keeps up in real time")),
            metric("Dropped frames", s.drop ?? 0, null, h("div", { class: "hint" }, `${s.dup ?? 0} repeated (normal when the screen is still)`)),
            metric("Bitrate", s.kbps ? (s.kbps / 1000).toFixed(1) : "-", `/ ${s.bitrate_target || "-"} Mbps`, h("div", { class: "hint" }, `${s.encoder || ""} ${s.codec ? s.codec.toUpperCase() : ""}${s.preset ? `, ${s.preset} preset` : ""}${s.resize === "gpu" ? ", resized on the graphics card" : s.resize === "cpu" ? ", resized on the processor" : ""}`))),
          (s.warnings || []).map((w) => h("div", { class: "note", style: { marginTop: "10px" } }, h("span", {}, w))));
      }) : h("div", { class: "note info" }, h("span", {}, "Capture is still attaching to a screen or window. Live numbers appear once it does.")),
      h("div", { class: "section" }, h("header", {}, h("h2", {}, "This PC")),
        p.available ? h("div", { class: "cards3" }, metric("Waver CPU", p.app_cpu.toFixed(1), "%", h("div", { class: "hint" }, `${p.processes} processes, including FFmpeg`)),
          metric("Waver memory", fmtBytes(p.app_ram)), metric("Total CPU", p.system_cpu.toFixed(0), "%"), metric("Total memory", p.system_ram.toFixed(0), "%"),
          p.disk.total ? metric("Free disk", fmtBytes(p.disk.free), null, h("div", { class: "hint" }, `of ${fmtBytes(p.disk.total)}`)) : null)
          : h("p", { class: "hint" }, "CPU and memory numbers need the psutil package, which Waver installs on its next start.")));
  };
  await tick();
  perfTimer = setInterval(tick, 1000);
}

/* ================================================================ SETTINGS */
PAGES.settings = { render: renderSettings };
bus.on("state", () => isPage("settings") && !document.activeElement?.closest?.(".settings-wrap input[type=number], .settings-wrap input[type=text]") && renderSettings(S.pageArg));
const SECTIONS = [["general", "General", "gear"], ["clips", "Clips & recording", "film"], ["hotkeys", "Hotkeys", "key"], ["video", "Video", "video"], ["audio", "Audio", "volume"],
  ["games", "Games", "gamepad"], ["appearance", "Appearance", "palette"], ["sounds", "Sounds", "music"], ["overlay", "Notifications", "bell"], ["storage", "Storage", "disk"],
  ["sharing", "Auto-share", "discord"], ["updates", "Updates", "refresh"], ["about", "About & help", "info"]];
let setErr = {}, setSearch = "";
function renderSettings(arg) {
  const st = S.state, s = st.settings, c = st.choices, page = pageEl("settings");
  const idx = [];
  const row = (sec, id, label, hint, ...ctl) => { idx.push({ id, label, section: SECTIONS.find((x) => x[0] === sec)[1] }); return h("div", { class: "set-row", id: `set-${id}`, "data-label": `${label} ${hint || ""}`.toLowerCase() }, h("div", { class: "lbl" }, label, hint ? h("small", {}, hint) : null), h("div", { class: "ctl" }, ctl, setErr[id] ? h("div", { class: "err" }, setErr[id]) : null)); };
  const group = (sec, ...rows) => h("div", { class: "set-group", id: `sec-${sec}` }, h("h2", {}, SECTIONS.find((x) => x[0] === sec)[1]), rows);
  const encs = st.ffmpeg.encoders?.[s.codec] || [];
  const u = st.update || {};
  const hkRows = Object.entries(c.hotkey_actions).map(([k, label]) => row("hotkeys", `hk-${k}`, label, k === "clip" ? "Works while you're in a game" : k === "bookmark" ? "Only while recording" : null,
    keybindButton(s.hotkeys[k], (v) => { setErr[`hk-${k}`] = ""; saveSettings({ hotkeys: { [k]: v } }, true).then((ok) => { if (!ok) setErr[`hk-${k}`] = "That key is taken by another app. Pick another one."; renderSettings(); }); }, (msg) => { setErr[`hk-${k}`] = msg; renderSettings(); }),
    s.hotkeys[k] ? h("button", { class: "btn ghost small", onclick: () => saveSettings({ hotkeys: { [k]: "" } }) }, "Clear") : null,
    st.hotkey_errors?.[k] ? h("div", { class: "err" }, st.hotkey_errors[k]) : null));
  const accents = ["", "#818cf8", "#67e8f9", "#34d399", "#fbbf24", "#fb7185", "#c084fc", "#f97316", "#e5e5e5"];
  const soundRows = Object.entries({ clip: "Clip saved", screenshot: "Screenshot", bookmark: "Bookmark", record: "Recording started / stopped", export: "Export finished", error: "Something went wrong" })
    .map(([k, l]) => row("sounds", `snd-${k}`, l, null, sw(s.sounds.events[k], (v) => saveSettings({ sounds: { events: { [k]: v } } }), { label: l }),
      h("button", { class: "btn small ghost", onclick: () => playSound(k === "record" ? "record_start" : k) }, ic("play"), "Preview"),
      h("button", { class: "btn small ghost", "data-tip": "Use your own WAV file", onclick: () => api("sound_import", { event: k === "record" ? "record_start" : k }).then((ok) => ok && toast("Custom sound set")) }, "Custom...")));
  const sections = [
    group("general",
      row("general", "start_with_windows", "Open Waver when Windows starts", "Opens quietly in the tray", sw(s.start_with_windows, (v) => saveSettings({ start_with_windows: v }), { disabled: st.platform !== "windows" })),
      row("general", "close_to_tray", "Keep recording when the window is closed", "Waver stays in the system tray. Right-click the tray icon to quit.", sw(s.close_to_tray, (v) => saveSettings({ close_to_tray: v }))),
      row("general", "onboarding", "Setup wizard", "Run the first-time setup again", h("button", { class: "btn", onclick: onboarding }, "Run setup"))),
    group("clips",
      row("clips", "clip_seconds", "Clip length", "How far back the clip key goes", segc(c.clip_lengths.filter((v) => v <= 300).map((v) => [v, fmtLen(v)]), s.clip_seconds, (v) => saveSettings({ clip_seconds: v })),
        h("input", { type: "number", min: 5, max: 1800, value: s.clip_seconds, style: { width: "80px" }, "aria-label": "Custom clip length", onchange: (e) => saveSettings({ clip_seconds: +e.target.value }) }), h("span", { class: "hint" }, "seconds")),
      row("clips", "clip_long_seconds", "Long clip length", "For the long clip key", segc([[60, "1m"], [120, "2m"], [180, "3m"], [300, "5m"], [600, "10m"]], s.clip_long_seconds, (v) => saveSettings({ clip_long_seconds: v }))),
      row("clips", "clip_fill", "Always save the full length", "", sw(s.clip_fill, (v) => saveSettings({ clip_fill: v }), { label: "Always save the full length" })),
      row("clips", "post_roll", "Keep recording after the key", "Adds the next few seconds to the clip, for when you press it early", segc([[0, "Off"], [3, "3s"], [5, "5s"], [10, "10s"]], s.post_roll, (v) => saveSettings({ post_roll: v }))),
      row("clips", "record_mode", "Full recordings", "Record whole game sessions automatically, or only with the record key", segc([["manual", "When I press record"], ["sessions", "Every game session"]], s.record_mode, (v) => saveSettings({ record_mode: v }))),
      row("clips", "screenshot_format", "Screenshot format", null, segc([["png", "PNG (lossless)"], ["jpg", "JPG (smaller)"]], s.screenshot_format, (v) => saveSettings({ screenshot_format: v })))),
    group("hotkeys", ...hkRows, h("p", { class: "hint", style: { marginTop: "10px" } }, "Backspace clears a key while recording it. Keys that another app already uses (NVIDIA overlay, Discord, OBS) can't be registered, and Waver tells you straight away.")),
    group("video", smartSetupRow(row, s),
      row("video", "quality", "Quality", "Higher looks sharper and makes bigger files", segc(Object.entries(c.quality).map(([k, v]) => [k, k[0].toUpperCase() + k.slice(1), `${v} Mbps`]), s.quality, (v) => saveSettings({ quality: v, bitrate: 0 })),
        h("input", { type: "number", min: 0, max: 200, value: s.bitrate || "", placeholder: "Custom", style: { width: "90px" }, "aria-label": "Custom bitrate in Mbps", onchange: (e) => saveSettings({ bitrate: +e.target.value || 0 }) }), h("span", { class: "hint" }, "Mbps")),
      row("video", "fps", "Frame rate", null, segc(c.fps.map((f) => [f, `${f}`]), s.fps, (v) => saveSettings({ fps: v }))),
      row("video", "resolution", "Resolution", "Lower saves space. Native keeps your screen's size.", segc(c.resolutions.map((r) => [r, r === "native" ? "Native" : `${r}p`]), s.resolution, (v) => saveSettings({ resolution: v }))),
      row("video", "codec", "Video format", "H.264 plays everywhere. HEVC and AV1 make smaller files on newer GPUs.", segc([["h264", "H.264"], ["hevc", "HEVC"], ["av1", "AV1"]], s.codec, (v) => saveSettings({ codec: v })),
        s.codec !== "h264" && !encs.length ? h("div", { class: "err" }, "No encoder on this PC can record this format; Waver falls back to the CPU.") : null),
      row("video", "encoder", "Encoder", "Your graphics card does the work so games don't slow down",
        (() => { const sel = h("select", { "aria-label": "Encoder", onchange: (e) => saveSettings({ encoder: e.target.value }) }, h("option", { value: "auto" }, `Automatic (${encs[0]?.label || "CPU"})`), encs.map((e) => h("option", { value: e.id }, e.label))); sel.value = s.encoder; return sel; })())),
    group("audio", row("audio", "audio", "Audio tracks and microphone", "Choose which sounds are recorded, each on its own track", h("button", { class: "btn", onclick: () => go("capture") }, "Open capture setup"))),
    group("games",
      row("games", "current_game", "Playing now", "Waver names clips after the game automatically", h("span", { class: "pill" + (S.status?.game ? " live" : "") }, h("span", { class: "dot" }), S.status?.game?.name || "No game detected")),
      row("games", "custom_games", "Your games", "Add a program Waver doesn't recognise as a game", ...s.games.map((g) => h("span", { class: "pill" }, g.name, h("button", { class: "icon-btn", style: { width: "20px", height: "20px" }, "aria-label": `Remove ${g.name}`, onclick: () => saveSettings({ games: s.games.filter((x) => x.exe !== g.exe) }) }, ic("x")))),
        h("button", { class: "btn small", onclick: pickGame }, ic("plus"), "Add game")),
      row("games", "ignored", "Never treat as a game", "Programs Waver should ignore when naming clips", ...s.ignored_exes.map((x) => h("span", { class: "pill" }, x, h("button", { class: "icon-btn", style: { width: "20px", height: "20px" }, "aria-label": `Remove ${x}`, onclick: () => saveSettings({ ignored_exes: s.ignored_exes.filter((y) => y !== x) }) }, ic("x")))),
        h("button", { class: "btn small", onclick: async () => { const exe = await promptBox("Ignore a program", "", "Ignore", "Type its program name, for example obs64.exe"); if (exe) saveSettings({ ignored_exes: [...s.ignored_exes, exe.trim()] }); } }, ic("plus"), "Add"))),
    group("appearance",
      row("appearance", "theme", "Theme", null, h("div", { class: "themes" }, Object.entries(THEME_INFO).map(([k, [name, swc]]) => h("button", { class: "theme-card" + (s.ui.theme === k ? " on" : ""), onclick: () => saveSettings({ ui: { theme: k } }) },
        h("div", { class: "sw" }, swc.map((col) => h("i", { style: { background: col } }))), h("b", {}, name))))),
      row("appearance", "accent", "Accent colour", "Pick your own, or keep the theme's", h("div", { class: "swatches" }, accents.map((a) => h("button", { class: (s.ui.accent || "") === a ? "on" : "", style: { "--c": a || "linear-gradient(135deg,#818cf8,#67e8f9)" }, "aria-label": a || "Theme default", "data-tip": a || "Theme default", onclick: () => saveSettings({ ui: { accent: a } }) }))),
        h("input", { type: "color", value: s.ui.accent || "#818cf8", "aria-label": "Custom accent colour", onchange: (e) => saveSettings({ ui: { accent: e.target.value } }) })),
      row("appearance", "density", "Density", null, segc([["compact", "Compact"], ["comfortable", "Comfortable"], ["spacious", "Spacious"]], s.ui.density, (v) => saveSettings({ ui: { density: v } }))),
      row("appearance", "card_size", "Thumbnail size", null, segc([["s", "Small"], ["m", "Medium"], ["l", "Large"]], s.ui.card_size, (v) => saveSettings({ ui: { card_size: v } }))),
      row("appearance", "radius", "Corner roundness", null, h("input", { type: "range", min: 0, max: 16, value: s.ui.radius, style: { width: "220px" }, "aria-label": "Corner roundness", oninput: (e) => document.documentElement.style.setProperty("--r", `${e.target.value}px`), onchange: (e) => saveSettings({ ui: { radius: +e.target.value } }) }), h("span", { class: "hint num" }, `${s.ui.radius}px`)),
      row("appearance", "font_scale", "Text size", null, h("input", { type: "range", min: 85, max: 130, step: 5, value: s.ui.font_scale, style: { width: "220px" }, "aria-label": "Text size", onchange: (e) => saveSettings({ ui: { font_scale: +e.target.value } }) }), h("span", { class: "hint num" }, `${s.ui.font_scale}%`)),
      row("appearance", "motion", "Animations", "Reduced keeps only quick, small movements", segc([["full", "Full"], ["reduced", "Reduced"], ["off", "Off"]], s.ui.motion, (v) => saveSettings({ ui: { motion: v } }))),
      row("appearance", "group_by_date", "Group the library by day", null, sw(s.ui.group_by_date !== false, (v) => saveSettings({ ui: { group_by_date: v } }))),
      row("appearance", "custom_titlebar", "Waver title bar (Labs)", "Replaces the Windows title bar with Waver's own window buttons. Experimental: if dragging or resizing misbehaves, turn it off. Applies after a restart.", sw(s.custom_titlebar, (v) => saveSettings({ custom_titlebar: v }).then(() => toast("Restart Waver to apply", null, { kind: "info", actions: [{ label: "Restart", primary: true, run: () => api("restart") }] })))),
      row("appearance", "page_size", "Clips per page", null, segc([[24, "24"], [48, "48"], [96, "96"], [200, "200"]], s.ui.page_size, (v) => saveSettings({ ui: { page_size: v } })))),
    group("sounds",
      row("sounds", "sounds_on", "Interface sounds", "Short, original sounds made for Waver", sw(s.sounds.enabled, (v) => saveSettings({ sounds: { enabled: v } }))),
      row("sounds", "pack", "Sound pack", null, segc(c.sound_packs.map((p) => [p, p[0].toUpperCase() + p.slice(1)]), s.sounds.pack, (v) => { saveSettings({ sounds: { pack: v } }); playSound("clip", v); })),
      row("sounds", "clip_sound", "Clip sound", null, clipSoundPicker(s, c)),
      row("sounds", "volume", "Volume", null, h("input", { type: "range", min: 0, max: 1, step: 0.05, value: s.sounds.volume, style: { width: "220px" }, "aria-label": "Sound volume", onchange: (e) => saveSettings({ sounds: { volume: +e.target.value } }) })),
      ...soundRows),
    group("overlay",
      row("overlay", "pulse", "Clip notification", "A small card in the corner when a clip is saved. It never takes focus from the game, has no taskbar button, isn't in Alt+Tab and is left out of recordings where Windows allows. Games in exclusive full screen get the sound only.", sw(s.pulse.enabled, (v) => saveSettings({ pulse: { enabled: v } }))),
      s.pulse.enabled ? [
        row("overlay", "pulse_style", "Style", null, segc([["card", "Card"], ["minimal", "Minimal"], ["sound", "Sound only"]], s.pulse.style, (v) => saveSettings({ pulse: { style: v } }))),
        s.pulse.style !== "sound" ? [
          row("overlay", "pulse_duration", "Show for", null, segc([[1.5, "1.5 s"], [2.5, "2.5 s"], [4, "4 s"], [6, "6 s"]], s.pulse.duration, (v) => saveSettings({ pulse: { duration: v } }))),
          row("overlay", "pulse_pos", "Position", null, segc([["top-left", "Top left"], ["top-right", "Top right"], ["bottom-left", "Bottom left"], ["bottom-right", "Bottom right"]], s.pulse.position, (v) => saveSettings({ pulse: { position: v } }))),
          row("overlay", "pulse_monitor", "Screen", "Where the game is follows the game to whichever screen it's on", (() => { const n = Math.max(1, (st.screens || []).length);
            const sel = h("select", { "aria-label": "Screen for the clip notification", onchange: (e) => saveSettings({ pulse: { monitor: e.target.value } }) }, h("option", { value: "game" }, "Where the game is"), h("option", { value: "primary" }, "Main screen"),
              Array.from({ length: n }, (_, i) => h("option", { value: String(i + 1) }, `Screen ${i + 1}`))); sel.value = s.pulse.monitor; return sel; })()),
          row("overlay", "pulse_size", "Size", null, segc([["small", "Small"], ["normal", "Normal"], ["large", "Large"]], s.pulse.size, (v) => saveSettings({ pulse: { size: v } }))),
          row("overlay", "pulse_anim", "Animation", null, segc([["slide", "Slide"], ["fade", "Fade"], ["none", "None"]], s.pulse.animation, (v) => saveSettings({ pulse: { animation: v } }))),
          row("overlay", "pulse_saving", "Show while saving", "A card with a timer while the seconds after the key are recorded", sw(s.pulse.show_saving, (v) => saveSettings({ pulse: { show_saving: v } }))),
          row("overlay", "pulse_dur", "Show the clip's length", null, sw(s.pulse.show_duration, (v) => saveSettings({ pulse: { show_duration: v } }))),
          row("overlay", "pulse_thumb", "Show a thumbnail", null, sw(s.pulse.show_thumb, (v) => saveSettings({ pulse: { show_thumb: v } }))),
          row("overlay", "pulse_space", "Warn when space is low", "Under 5 GB free on the clips drive", sw(s.pulse.storage_warning, (v) => saveSettings({ pulse: { storage_warning: v } }))),
          row("overlay", "pulse_streamer", "Streamer mode", "No game name or thumbnail on the card", sw(s.pulse.streamer, (v) => saveSettings({ pulse: { streamer: v } }))),
          row("overlay", "pulse_fs", "Hide over full-screen apps", "Also skip the card when any app is full screen, not only exclusive full-screen games", sw(s.pulse.suppress_fullscreen, (v) => saveSettings({ pulse: { suppress_fullscreen: v } }))),
        ] : null,
        row("overlay", "pulse_sound", "Clip sound", "Volume and sound are under Sounds", sw(s.sounds.enabled && s.sounds.events?.clip !== false, (v) => saveSettings({ sounds: v ? { enabled: true, events: { clip: true } } : { events: { clip: false } } }))),
      ] : null),
    group("storage",
      row("storage", "clips_dir", "Clips folder", null, h("span", { class: "path", "data-tip": s.clips_dir }, s.clips_dir),
        h("button", { class: "btn", onclick: async () => { const p = await api("pick_folder").catch(errorToast); if (p) saveSettings({ clips_dir: p }); } }, "Change"), h("button", { class: "btn ghost", onclick: () => api("show_in_folder") }, "Open")),
      row("storage", "trash_days", "Keep deleted clips for", null, segc([[7, "7 days"], [30, "30 days"], [90, "90 days"]], s.trash_days, (v) => saveSettings({ trash_days: v }))),
      row("storage", "discord_limit_mb", "Discord upload limit", "Export for Discord keeps files under this size. Change it if Discord's limit changes or you have Nitro.",
        segc([[10, "10 MB"], [25, "25 MB"], [50, "50 MB"], [500, "500 MB"]], s.discord_limit_mb, (v) => saveSettings({ discord_limit_mb: v }))),
      row("storage", "cleanup", "Automatic cleanup", s.cleanup.enabled ? `On: keep under ${s.cleanup.max_gb} GB` : "Off", h("button", { class: "btn", onclick: () => go("storage") }, "Open storage"))),
    group("sharing",
      row("sharing", "auto_share", "Auto-share to Discord",
        "Every so often, send the last few minutes to a Discord channel, with no key press. The clip is uploaded then deleted, so it doesn't use space here. Whatever is on screen goes to the channel, so keep the webhook private.",
        sw(s.auto_share.enabled, (v) => saveSettings({ auto_share: { enabled: v } }))),
      row("sharing", "share_webhook", "Discord webhook URL", "Discord: Server settings -> Integrations -> Webhooks -> New webhook -> Copy URL. Kept only on this PC.",
        h("input", { type: "text", value: s.auto_share.webhook, placeholder: "https://discord.com/api/webhooks/...", spellcheck: false, autocomplete: "off", style: { width: "min(440px, 100%)" }, "aria-label": "Discord webhook URL", onchange: (e) => saveSettings({ auto_share: { webhook: e.target.value.trim() } }) }),
        h("button", { class: "btn", disabled: !s.auto_share.webhook, onclick: (e) => { e.target.disabled = true; api("share_test").then(() => toast("Sent a test message to Discord")).catch(errorToast).finally(() => { e.target.disabled = false; }); } }, "Test"),
        h("button", { class: "btn ghost", disabled: !s.auto_share.webhook, onclick: () => api("share_now").then(() => toast("Sending a clip to Discord...")).catch(errorToast) }, "Send a clip now")),
      row("sharing", "share_interval", "Send a clip every", null, segc([[60, "1 min"], [120, "2 min"], [300, "5 min"], [600, "10 min"]], s.auto_share.interval_seconds, (v) => saveSettings({ auto_share: { interval_seconds: v } }))),
      row("sharing", "share_seconds", "Each clip covers the last", null, segc([[30, "30s"], [60, "1m"], [120, "2m"], [180, "3m"], [300, "5m"]], s.auto_share.seconds, (v) => saveSettings({ auto_share: { seconds: v } }))),
      row("sharing", "share_limit", "Keep each upload under", "Discord's limit is 10 MB on a free server, more if it's boosted or you have Nitro. Longer clips look softer to fit.",
        segc([[10, "10 MB"], [25, "25 MB"], [50, "50 MB"], [500, "500 MB"]], s.auto_share.limit_mb || s.discord_limit_mb, (v) => saveSettings({ auto_share: { limit_mb: v } }))),
      row("sharing", "share_gaming", "Only while a game is open", "Pauses auto-share when you're not in a detected game", sw(s.auto_share.only_while_gaming, (v) => saveSettings({ auto_share: { only_while_gaming: v } })))),
    group("updates",
      row("updates", "auto_update", "Update automatically", st.app.installed ? "Waver downloads new versions in the background and installs them when you restart it or next open it. Never during a recording." : `New changes pushed to GitHub (${u.repo}) install the next time Waver opens`, sw(s.auto_update, (v) => saveSettings({ auto_update: v })),
        h("button", { class: "btn", onclick: async (e) => { e.target.disabled = true; e.target.textContent = "Checking..."; S.state.update = await api("check_update").catch(errorToast) || S.state.update; renderSettings(); } }, "Check now"),
        u.available ? (() => { const label = u.ready || !st.app.installed ? "Restart to update" : "Download and update"; return h("button", { class: "btn primary", "data-update-btn": "", "data-label": label, disabled: !!S.updating, onclick: startUpdate }, S.updating ? "Updating..." : label); })() : null,
        h("div", { class: "hint", style: { width: "100%" } }, u.dev ? "This folder is a developer copy (git), so it doesn't update itself. Use git pull." : u.error ? u.error : u.available ? `New version ${u.latest || ""}` : u.latest ? `You're on the newest version (${u.current}).` : "")),
      st.app.installed ? row("updates", "repair", "Repair Waver", "Downloads Waver again and reinstalls it over itself. Your clips, edits and settings stay.", h("button", { class: "btn", onclick: async () => { if (await confirmBox("Repair Waver?", "Waver closes, reinstalls itself and opens again. This takes about a minute.", "Repair")) api("repair").then(() => toast("Repairing", "Waver will close and reopen.")).catch(errorToast); } }, "Repair")) : null),
    group("about",
      row("about", "version", "Waver", st.app.installed ? `Installed build ${st.app.build}${st.app.commit ? ` (${st.app.commit})` : ""}` : "Running from source", h("span", { class: "mono" }, st.app.version)),
      row("about", "ffmpeg", "Video engine", st.app.installed ? "FFmpeg, included with Waver. Nothing to install or set up." : (st.ffmpeg.path || "Not found: put ffmpeg on PATH for this developer copy"), h("span", { class: "mono" }, st.ffmpeg.version || "-")),
      row("about", "health", "Check Waver's health", "Makes sure every part of Waver is present and works, including a short test recording", h("button", { class: "btn", onclick: showHealth }, "Check now")),
      row("about", "diagnostics", "Diagnostics", "Saves logs and settings (no clips) to your Downloads folder for bug reports", h("button", { class: "btn", onclick: () => api("diagnostics").then((p) => toast("Diagnostics saved", p)).catch(errorToast) }, "Export diagnostics")),
      row("about", "shortcuts", "App shortcuts", null, h("div", { class: "hint" }, h("kbd", {}, "Ctrl+K"), " search everything  ", h("kbd", {}, "/"), " search clips  ", h("kbd", {}, "Ctrl+1–8"), " pages  ", h("kbd", {}, "Alt+←"), " back")),
      row("about", "reset", "Reset settings", "Puts every setting back to default. Clips are not touched.", h("button", { class: "btn danger", onclick: async () => { if (await confirmBox("Reset all settings?", "Your clips, folders and edits stay as they are.", "Reset", true)) { await api("reset_settings", { keys: Object.keys(s) }); loadState(); toast("Settings reset"); } } }, "Reset all"))),
  ];
  window.SETTINGS_INDEX = idx;
  const search = h("input", { type: "search", placeholder: "Search settings", value: setSearch, "aria-label": "Search settings", oninput: (e) => { setSearch = e.target.value; filterSettings(); } });
  put(page, h("div", { class: "page-title" }, h("h1", {}, "Settings")),
    h("div", { class: "settings-wrap" },
      h("nav", { class: "settings-nav" }, h("div", { class: "search" }, ic("search"), search),
        SECTIONS.map(([id, label, ico]) => h("button", { "data-sec": id, onclick: () => $(`#sec-${id}`).scrollIntoView({ behavior: "smooth", block: "start" }) }, ic(ico), label))),
      h("div", {}, sections)));
  filterSettings();
  if (arg?.focus) setTimeout(() => { const el = $(`#set-${arg.focus}`); if (el) { el.scrollIntoView({ block: "center" }); el.classList.add("hit"); setTimeout(() => el.classList.remove("hit"), 1500); } }, 50);
}
function filterSettings() {
  const q = setSearch.toLowerCase().trim();
  $$(".set-group").forEach((g) => {
    let any = false;
    $$(".set-row", g).forEach((r) => { const hit = !q || r.dataset.label.includes(q); r.hidden = !hit; any = any || hit; });
    g.hidden = !any;
  });
}
async function pickGame() {
  const apps = await api("running_apps").catch(() => []);
  modal("Add a game", "Pick a running program. Waver will treat it as a game and name clips after it.", h("div", {}, apps.map((a) => h("button", { class: "pick simple", onclick: async () => {
    closeLayer(); const name = await promptBox("Game name", a.name, "Add"); if (name) saveSettings({ games: [...S.state.settings.games, { exe: a.exe, name }] });
  } }, h("div", {}, h("b", {}, a.name), h("span", {}, a.exe))))), [h("button", { class: "btn ghost", onclick: closeLayer }, "Cancel")]);
}

/* ================================================================ Smart Setup, health, Recording Doctor */
function hwLine(hw) {
  if (!hw) return "Not checked yet";
  const gpu = (hw.gpus || []).map((g) => g.name).join(", ") || "No graphics card reported";
  return `${hw.cpu} (${hw.cores} threads), ${hw.ram ? fmtBytes(hw.ram) + " RAM" : "RAM unknown"}, ${gpu}`;
}
function smartLabel(r) {
  const enc = { nvenc: "NVIDIA NVENC", amf: "AMD AMF", qsv: "Intel Quick Sync", x264: "CPU (x264)" }[r.encoder] || r.encoder;
  return `${r.resolution === "native" ? "Native" : r.resolution + "p"}, ${r.fps} FPS, ${r.codec === "h264" ? "H.264" : r.codec.toUpperCase()}, ${enc}, ${r.quality} quality`;
}
/* 50 clip sounds to try: pick from the list, or step through them with the arrows (each one plays). */
function clipSoundPicker(s, c) {
  const list = c.clip_sounds || [];
  const cur = s.sounds.clip_sound || "";
  const pick = (id) => { saveSettings({ sounds: { clip_sound: id } }); if (id) playClipSound(id); else playSound("clip", s.sounds.pack); };
  const ids = ["", ...list.map((x) => x.id)];
  const step = (d) => pick(ids[(ids.indexOf(cur) + d + ids.length) % ids.length]);
  const families = [...new Set(list.map((x) => x.family))];
  const sel = h("select", { "aria-label": "Clip sound", onchange: (e) => pick(e.target.value) },
    h("option", { value: "", selected: !cur }, "Pack sound"),
    ...families.map((f) => h("optgroup", { label: f }, ...list.filter((x) => x.family === f).map((x) =>
      h("option", { value: x.id, selected: x.id === cur }, `${list.indexOf(x) + 1}. ${x.name}`)))));
  return h("div", { style: { display: "flex", gap: "6px", alignItems: "center" } },
    h("button", { class: "icon-btn", "aria-label": "Previous sound", onclick: () => step(-1) }, ic("left")),
    sel,
    h("button", { class: "icon-btn", "aria-label": "Next sound", onclick: () => step(1) }, ic("right")),
    h("button", { class: "btn", onclick: () => (cur ? playClipSound(cur) : playSound("clip", s.sounds.pack)) }, "Play"));
}
function smartSetupRow(row, s) {
  const info = s.smart_setup || {}, rec = info.recommended;
  const same = rec && Object.entries(rec.settings).every(([k, v]) => String(s[k]) === String(v) || (k === "encoder" && s.encoder === "auto"));
  return row("video", "smart_setup", "Recommended for this PC", rec ? `${hwLine(info.hardware)}. ${rec.reasons.join(" ")}` : "Waver checks your PC when it starts.",
    rec ? h("span", { class: "pill" + (same ? " live" : "") }, h("span", { class: "dot" }), same ? "In use" : smartLabel(rec.settings)) : null,
    h("button", { class: "btn" + (same ? "" : " primary"), onclick: async (e) => { e.target.disabled = true; e.target.textContent = "Checking..."; try { await api("smart_setup", { apply: true }); await loadState(); toast("Recommended settings applied", "Capture restarts with them now."); } catch (err) { errorToast(err); } renderSettings(); } }, same ? "Check again" : "Use recommended"),
    info.known_good ? h("button", { class: "btn ghost", "data-tip": `Saved ${ago(new Date(info.known_good_at * 1000).toISOString())} after a successful test`, onclick: () => api("restore_known_good").then(() => { loadState(); toast("Restored your last working setup"); }).catch(errorToast) }, "Restore last working settings") : null);
}
function checklist(steps) {
  const mark = { ok: ["check", "var(--ok)", "OK"], warn: ["info", "var(--warn)", "Check"], fail: ["x", "var(--rec)", "Problem"], info: ["info", "var(--dim)", "Note"] };
  return h("div", { class: "checklist" }, steps.map((x) => { const [ico, col, word] = mark[x.status || (x.ok ? "ok" : "fail")];
    return h("div", { class: "check-row" }, h("span", { class: "ck-ico", style: { color: col }, html: icon(ico), "aria-label": word }),
      h("div", {}, h("b", {}, x.name), x.detail ? h("div", { class: "hint" }, x.detail) : null, x.fix ? h("div", { class: "fix" }, x.fix) : null)); }));
}
async function showHealth() {
  modal("Checking Waver's health", "Looking at every part and making a short test recording...", h("div", { class: "loading", style: { height: "80px" } }, "Checking..."), null, { wide: true, sticky: true });
  try {
    const r = await api("health");
    const bad = r.results.filter((x) => !x.ok).length;
    modal(bad ? `${bad} thing${bad > 1 ? "s" : ""} need${bad > 1 ? "" : "s"} attention` : "Everything is working", bad ? "Repair Waver fixes missing or damaged parts. Your clips and settings stay." : `Waver ${r.version}. Every part is present and a test recording played back correctly.`,
      checklist(r.results), [S.state.app.installed && bad ? h("button", { class: "btn", onclick: () => api("repair").catch(errorToast) }, "Repair Waver") : null, h("button", { class: "btn primary", onclick: closeLayer }, "Done")], { wide: true });
  } catch (e) { closeLayer(); errorToast(e); }
}
async function recordingDoctor() {
  modal("Testing your recording", "Recording a few seconds from every source, then checking the picture and each audio track. Takes about 10 seconds.",
    h("div", { class: "doctor-wait" }, h("img", { src: "ui/img/wave.png", alt: "" }), h("span", {}, "Recording a test...")), null, { wide: true, sticky: true });
  try {
    const r = await api("recording_doctor");
    S.doctor = r;
    modal(r.title, r.ok ? "Clips from this setup will have a picture and every audio track. Waver saved these settings as your last working setup." : "Fix the items marked Problem, then test again.",
      checklist(r.steps), [h("button", { class: "btn", onclick: recordingDoctor }, "Test again"), h("button", { class: "btn primary", onclick: () => { closeLayer(); if (isPage("capture")) renderCapture(); } }, "Done")], { wide: true });
  } catch (e) { closeLayer(); errorToast(e); }
}
