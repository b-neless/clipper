/* What Waver captures.
   Clips: every monitor by default (settings.clip_every_screen), so a clip always has each screen to pick in the editor;
   click a monitor off on Home or in Capture setup to clip only some.
   Recordings: pressing Record opens a picker like OBS's: your monitors down the side, and for the one you're looking at,
   the whole screen plus each app open on it, all as live pictures. Pick as many as you want - each gets its number in the
   order you picked it, and each is saved as its own video. The picks are remembered for the Record hotkey, which can't
   show a picker over a game. */
function clipScreens() {
  const st = S.state || {}, s = st.settings || {};
  return s.clip_every_screen ? (st.screens || []).map((x) => x.index) : (s.screens || []);
}
function toggleClipScreen(i) {
  const s = S.state.settings, all = (S.state.screens || []).map((x) => x.index), cur = clipScreens();
  const next = cur.includes(i) ? cur.filter((x) => x !== i) : [...cur, i].sort((a, b) => a - b);
  if (!next.length && !s.windows.length) return toast("Keep at least one screen or window", "Waver needs something to record.", { kind: "error" });
  saveSettings({ clip_every_screen: all.length > 0 && all.every((x) => next.includes(x)), screens: next });
}

const RP = { data: null, picks: [], screen: 0, timer: 0, opening: false };
const pickKey = (p) => (p.kind === "screen" ? `screen-${p.index}` : `window-${(p.exe || "").toLowerCase()}`);
const pickName = (p) => p.kind === "screen" ? (RP.data?.screens.find((s) => s.index === p.index)?.label || `Screen ${p.index + 1}`)
  : (RP.data?.windows.find((w) => w.exe.toLowerCase() === p.exe.toLowerCase())?.title || p.title || p.exe);
// Every window on a monitor gets a tile (two Chrome windows are two tiles). Waver records one window per program, so
// picking a second window of the same program swaps it in for the first.
function rpWindows(screen) { return (RP.data?.windows || []).filter((w) => (w.screen ?? 0) === screen); }
const rpAt = (p) => RP.picks.findIndex((x) => pickKey(x) === pickKey(p) && (p.kind === "screen" || x.title === p.title));
function rpToggle(p) {
  const at = rpAt(p), same = RP.picks.findIndex((x) => pickKey(x) === pickKey(p));
  if (at >= 0) RP.picks.splice(at, 1); else if (same >= 0) RP.picks[same] = p; else RP.picks.push(p);
  renderRecordPicker();
}
function renderRecordPicker() {
  const body = $("#rp"); if (!body || !RP.data) return;
  const t = Date.now();
  const tile = (p, title, src, sub) => {
    const at = rpAt(p);
    return h("button", { class: "rp-tile" + (at >= 0 ? " on" : ""), "aria-pressed": String(at >= 0), "data-pick": pickKey(p), onclick: () => rpToggle(p) },
      h("div", { class: "pv" }, src ? h("img", { src: `${src}?t=${t}`, alt: "", "data-live": src, onerror: (e) => e.target.replaceWith(h("span", { class: "letter" }, (title || "?").slice(0, 1).toUpperCase())) })
        : h("span", { class: "letter" }, (title || "?").slice(0, 1).toUpperCase()),
        at >= 0 ? h("span", { class: "rp-n" }, at + 1) : null),
      h("b", {}, title), sub ? h("span", {}, sub) : null);
  };
  const sc = RP.data.screens.find((x) => x.index === RP.screen) || RP.data.screens[0];
  const apps = sc ? rpWindows(sc.index) : [];
  put(body,
    RP.data.screens.length > 1 ? h("div", { class: "rp-screens", role: "tablist", "aria-label": "Monitors" }, RP.data.screens.map((x) => {
      const n = RP.picks.filter((p) => p.kind === "screen" ? p.index === x.index : rpWindows(x.index).some((w) => w.exe.toLowerCase() === p.exe.toLowerCase())).length;
      return h("button", { class: "rp-scr" + (x.index === sc?.index ? " on" : ""), role: "tab", "aria-selected": String(x.index === sc?.index), onclick: () => { RP.screen = x.index; renderRecordPicker(); } },
        h("img", { src: `${BASE}live/screen/${x.index}.jpg?t=${t}`, alt: "", "data-live": `${BASE}live/screen/${x.index}.jpg` }),
        h("b", {}, x.label), h("span", {}, n ? `${n} picked` : `${rpWindows(x.index).length} app${rpWindows(x.index).length === 1 ? "" : "s"}`));
    })) : null,
    h("div", { class: "rp-main" },
      sc ? h("div", { class: "rp-grid" },
        tile({ kind: "screen", index: sc.index }, `Whole ${sc.label}`, `${BASE}live/screen/${sc.index}.jpg`, sc.width ? `${sc.width}×${sc.height}` : null),
        apps.map((w) => tile({ kind: "window", exe: w.exe, title: w.title }, w.title, w.minimized ? null : `${BASE}live/window/${w.hwnd}.jpg`, w.minimized ? `${w.exe} · minimized` : w.exe)))
        : h("div", {}, h("p", { class: "hint" }, "Waver couldn't find your monitors. You can still record an app:"),
          h("div", { class: "rp-grid" }, (RP.data.windows || []).map((w) => tile({ kind: "window", exe: w.exe, title: w.title }, w.title, null, w.exe)))),
      !apps.length && sc ? h("p", { class: "hint" }, `No apps open on ${sc.label}.`) : null),
    h("div", { class: "rp-sum" }, RP.picks.length ? [h("span", { class: "lbl" }, "Recording"), RP.picks.map((p, i) => h("span", { class: "rp-chip" }, h("i", {}, i + 1), pickName(p)))]
      : h("span", { class: "hint" }, "Pick at least one thing to record.")));
  const go = $("#rp-go");
  if (go) { go.disabled = !RP.picks.length; go.lastChild.textContent = RP.picks.length > 1 ? `Record ${RP.picks.length} things` : "Start recording"; }
}
async function openRecordPicker() {
  if (RP.opening) return;   // already on its way: a second click shouldn't open a second picker
  RP.opening = true;
  const wait = setTimeout(() => toast("Looking for your screens and apps...", null, { kind: "info", ms: 2500 }), 400);
  let data;
  try { data = await api("record_sources"); }
  catch (e) { return errorToast(e); }   // never start recording something the player didn't pick
  finally { clearTimeout(wait); RP.opening = false; }
  RP.data = data;
  const have = (p) => p.kind === "screen" ? data.screens.some((s) => s.index === p.index) : !!p.exe && data.windows.some((w) => w.exe.toLowerCase() === p.exe.toLowerCase());
  RP.picks = (data.picks || []).filter(have);
  if (!RP.picks.length && data.screens.length) RP.picks = [{ kind: "screen", index: (data.screens.find((s) => s.primary) || data.screens[0]).index }];
  // open on the monitor you were just using (where the app you switched from is), not always the primary one
  RP.screen = data.screens.some((s) => s.index === data.focus_screen) ? data.focus_screen
    : RP.picks[0]?.kind === "screen" ? RP.picks[0].index : (data.screens.find((s) => s.primary) || data.screens[0])?.index ?? 0;
  const body = h("div", { class: "rp", id: "rp" });
  const stop = () => { clearInterval(RP.timer); RP.timer = 0; };
  modal("What do you want to record?", "Pick a whole screen, an app, or several. Each one is saved as its own video. Click again to unpick.", body, [
    h("button", { class: "btn ghost", onclick: () => { stop(); closeLayer(); } }, "Cancel"),
    h("button", { class: "btn rec", id: "rp-go", onclick: () => { const picks = RP.picks.slice(); stop(); closeLayer(); api("record", { on: true, picks }).catch(errorToast); } }, ic("record"), h("span", {}, "Start recording"))]);
  body.closest(".modal")?.classList.add("rp-modal");
  renderRecordPicker();
  stop();
  RP.timer = setInterval(() => {   // live pictures, like OBS
    if (!document.body.contains(body)) return stop();
    const t = Date.now();
    $$("#rp img[data-live]").forEach((im) => { im.src = `${im.dataset.live}?t=${t}`; });
  }, 2000);
}
