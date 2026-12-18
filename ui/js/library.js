"use strict";
/* Waver library: clips, recordings, screenshots, favourites, folders and Recently Deleted. */

const LV = { scope: "all", folder: null, search: "", game: "all", kind: "all", page: 1, sel: new Set(), collapsed: new Set(), lastClick: null };
const SORTS = { newest: ["Newest first", (a, b) => b.created.localeCompare(a.created)], oldest: ["Oldest first", (a, b) => a.created.localeCompare(b.created)],
  longest: ["Longest", (a, b) => (b.duration || 0) - (a.duration || 0)], largest: ["Largest files", (a, b) => (b.size || 0) - (a.size || 0)],
  name: ["Name A–Z", (a, b) => a.title.localeCompare(b.title)], game: ["Game", (a, b) => a.game.localeCompare(b.game) || b.created.localeCompare(a.created)] };
const KIND_ICON = { clip: "film", recording: "video", edit: "scissors", screenshot: "image" };
const ui = () => S.state?.settings.ui || {};

function scopeItems() {
  const items = S.lib.items;
  if (LV.scope === "recordings") return items.filter((e) => e.kind === "recording");
  if (LV.scope === "screenshots") return items.filter((e) => e.kind === "screenshot");
  if (LV.scope === "favorites") return items.filter((e) => e.favorite);
  if (LV.scope === "folder") return items.filter((e) => (e.folders || []).includes(LV.folder));
  return items.filter((e) => e.kind !== "screenshot");
}
/* One save of several screens (a "group") is ONE card: the screen you were looking at when you saved (entry.primary).
   The editor's "Showing" switcher has the others. Older groups have no primary: the window capture, else Screen 1. */
const groupRank = (e) => (e.primary ? 0 : e.source && !/^Screen \d+$/.test(e.source) ? 1 : 2);
function oneCardPerSave(list) {   // keeps list order; a group's card is its lead, or whichever of it survived the filters
  const lead = new Map();
  for (const e of list) if (e.group) { const k = `${e.kind}:${e.group}`, cur = lead.get(k); if (!cur || groupRank(e) < groupRank(cur) || (groupRank(e) === groupRank(cur) && (e.source || "").localeCompare(cur.source || "", undefined, { numeric: true }) < 0)) lead.set(k, e); }
  return list.filter((e) => !e.group || lead.get(`${e.kind}:${e.group}`) === e);
}
const groupIds = (ids) => {   // a card stands for its whole save: deleting it deletes every screen of it
  const groups = new Set(S.lib.items.filter((e) => ids.includes(e.id) && e.group).map((e) => e.group));
  return [...new Set([...ids, ...S.lib.items.filter((e) => e.group && groups.has(e.group)).map((e) => e.id)])];
};
function visibleItems() {
  let list = scopeItems();
  if (LV.scope === "all" && LV.kind !== "all") list = list.filter((e) => e.kind === LV.kind);
  if (LV.game !== "all") list = list.filter((e) => e.game === LV.game);
  if (LV.search) {  // plain words plus the same smart bits as the palette: "longer than 30s", "favorites", "1080p"
    const [rest, pred] = smartFilter(LV.search.toLowerCase(), []);
    const words = rest.split(/\s+/).filter(Boolean);
    list = list.filter((e) => pred({ entry: e }) && words.every((w) => `${e.title} ${e.game} ${e.source} ${e.notes || ""} ${e.kind}`.toLowerCase().includes(w)));
  }
  return oneCardPerSave(list.slice().sort((SORTS[ui().sort] || SORTS.newest)[1]));
}

PAGES.library = {
  render(arg) {
    if (arg) {
      const changed = arg.scope !== LV.scope || arg.folder !== LV.folder;
      Object.assign(LV, { scope: arg.scope || "all", folder: arg.folder || null });
      if (changed) { LV.page = 1; LV.sel.clear(); LV.kind = "all"; LV.game = "all"; }
    }
    renderLibrary();
  },
  leave() { LV.sel.clear(); $(".selbar")?.remove(); },
};
bus.on("library", () => { if (S.page === "library") renderLibrary(); if (S.page === "trash") PAGES.trash.render(); });
bus.on("state", () => { if (S.page === "library") renderLibrary(); });

function renderLibrary() {
  const page = $('[data-page="library"]');
  const all = scopeItems();
  const list = visibleItems();
  const size = ui().page_size || 48;
  const pages = Math.max(1, Math.ceil(list.length / size));
  LV.page = clamp(LV.page, 1, pages);
  const shown = list.slice((LV.page - 1) * size, LV.page * size);
  const games = {};
  all.forEach((e) => (games[e.game] = (games[e.game] || 0) + 1));
  const titles = { all: "Clips", recordings: "Recordings", screenshots: "Screenshots", favorites: "Favorites" };
  const folder = LV.scope === "folder" ? S.lib.folders.find((f) => f.id === LV.folder) : null;

  // ---- toolbar (Insights-style)
  const allOnPage = shown.length && shown.every((e) => LV.sel.has(e.id));
  const someOnPage = shown.some((e) => LV.sel.has(e.id));
  const search = h("input", { type: "search", placeholder: "Search clips", value: LV.search, "aria-label": "Search clips", "data-tip": "Press / to search. Try \"longer than 30s\", \"favorites\" or \"1080p\"",
    oninput: (e) => { LV.search = e.target.value; LV.page = 1; renderGridOnly(); } });
  const bar = h("div", { class: "lib-bar" },
    h("div", { class: "select-all" },
      h("button", { onclick: () => { allOnPage ? shown.forEach((e) => LV.sel.delete(e.id)) : shown.forEach((e) => LV.sel.add(e.id)); renderLibrary(); } },
        h("span", { class: "check" + (allOnPage ? " on" : someOnPage ? " some" : ""), html: icon(allOnPage ? "check" : "minus") }), "Select All"),
      h("button", { "aria-label": "Selection options", onclick: (e) => menuAt(e.currentTarget, [
        { label: `Select all ${list.length} matching`, icon: "check", run: () => { list.forEach((x) => LV.sel.add(x.id)); renderLibrary(); } },
        { label: "Select favorites", icon: "star", run: () => { list.filter((x) => x.favorite).forEach((x) => LV.sel.add(x.id)); renderLibrary(); } },
        { label: "Select none", icon: "x", run: () => { LV.sel.clear(); renderLibrary(); } }]) }, ic("down"))),
    h("div", { class: "search" }, ic("search"), search, LV.search ? h("button", { class: "icon-btn clear", "aria-label": "Clear search", onclick: () => { LV.search = ""; renderLibrary(); } }, ic("x")) : null),
    h("button", { class: "dd", onclick: (e) => menuAt(e.currentTarget, [
      { label: `All Games (${all.length})`, active: LV.game === "all", run: () => { LV.game = "all"; LV.page = 1; renderLibrary(); } }, "-",
      ...Object.entries(games).sort((a, b) => b[1] - a[1]).map(([g, n]) => ({ label: `${g} (${n})`, icon: "gamepad", active: LV.game === g, run: () => { LV.game = g; LV.page = 1; renderLibrary(); } }))]) },
      LV.game === "all" ? `All Games (${all.length})` : `${LV.game} (${games[LV.game] || 0})`, ic("sort")),
    h("button", { class: "dd", "data-tip": "Sort", onclick: (e) => menuAt(e.currentTarget, Object.entries(SORTS).map(([k, [label]]) => ({ label, active: (ui().sort || "newest") === k, run: () => saveSettings({ ui: { sort: k } }) }))) },
      (SORTS[ui().sort] || SORTS.newest)[0], ic("down")),
    LV.scope === "all" ? h("div", { class: "kinds" }, [["all", "All"], ["clip", "Clips"], ["recording", "Recordings"], ["edit", "Edits"]].map(([k, l]) =>
      h("button", { class: LV.kind === k ? "on" : "", onclick: () => { LV.kind = k; LV.page = 1; renderLibrary(); } }, l, h("b", {}, k === "all" ? all.length : all.filter((e) => e.kind === k).length)))) : null,
    h("div", { class: "right" },
      h("button", { class: "icon-btn" + (ui().library_view === "list" ? "" : " on"), "data-tip": "Grid", onclick: () => saveSettings({ ui: { library_view: "grid" } }) }, ic("grid")),
      h("button", { class: "icon-btn" + (ui().library_view === "list" ? " on" : ""), "data-tip": "List", onclick: () => saveSettings({ ui: { library_view: "list" } }) }, ic("list")),
      h("button", { class: "icon-btn", "data-tip": "Card size", onclick: (e) => menuAt(e.currentTarget, [["s", "Small"], ["m", "Medium"], ["l", "Large"]].map(([k, l]) => ({ label: l, active: ui().card_size === k, run: () => saveSettings({ ui: { card_size: k } }) }))) }, ic("layers")),
      h("button", { class: "btn", onclick: () => api("import_dialog").then((r) => { if (r.length) { toast(`Imported ${r.length} file${r.length > 1 ? "s" : ""}`); loadLibrary(r.map((x) => x.id)); } }).catch(errorToast) }, ic("upload"), "Import"),
      LV.scope === "screenshots" ? h("button", { class: "btn primary", onclick: () => api("screenshot").catch(errorToast) }, ic("shot"), "Screenshot")
        : h("button", { class: "btn primary", disabled: !S.status?.recording, onclick: () => api("clip_now").catch(errorToast) }, ic("film"), "Save clip")));

  // ---- folders
  const folderZone = LV.scope === "folder" ? null : h("div", {},
    h("button", { class: "link", onclick: createFolder }, ic("folderPlus"), "Create Folder"),
    S.lib.folders.length ? h("div", { class: "folders" }, S.lib.folders.map(folderTile)) : null);
  const heading = folder ? h("div", { class: "page-title" }, h("div", { class: "crumb" }, h("button", { onclick: () => go("library") }, "Clips"), ic("right"), h("span", { style: { color: "var(--text)" } }, folder.name)),
    h("div", { class: "right" }, h("button", { class: "btn ghost", onclick: () => renameFolder(folder) }, ic("edit"), "Rename"), h("button", { class: "btn ghost", onclick: () => deleteFolder(folder) }, ic("trash"), "Delete folder")))
    : LV.scope !== "all" ? h("div", { class: "page-title" }, h("h1", {}, titles[LV.scope]), h("span", { class: "sub" }, `${all.length} item${all.length === 1 ? "" : "s"}`)) : null;

  put(page, heading, bar, folderZone, h("div", { id: "lib-content" }));
  renderGridOnly();
}

function renderGridOnly() {
  const host = $("#lib-content");
  if (!host) return;
  const list = visibleItems();
  const size = ui().page_size || 48;
  const pages = Math.max(1, Math.ceil(list.length / size));
  LV.page = clamp(LV.page, 1, pages);
  const shown = list.slice((LV.page - 1) * size, LV.page * size);
  LV.grid = shown;
  if (!list.length) { put(host, emptyState()); renderSelbar(); return; }
  const groups = [];
  const byDate = ui().group_by_date !== false && ["newest", "oldest", undefined].includes(ui().sort);
  if (byDate) {
    for (const e of shown) { const k = dayKey(e.created); if (!groups.length || groups[groups.length - 1].key !== k) groups.push({ key: k, label: dayLabel(e.created), items: [] }); groups[groups.length - 1].items.push(e); }
  } else groups.push({ key: "all", label: null, items: shown });
  const view = ui().library_view === "list" ? " list" : "";
  put(host, groups.map((g) => {
    const allSel = g.items.every((e) => LV.sel.has(e.id)), some = g.items.some((e) => LV.sel.has(e.id));
    const closed = LV.collapsed.has(g.key);
    return [g.label ? h("div", { class: "group-head" + (closed ? " closed" : "") },
      h("span", { class: "gh" }, h("button", { class: "check" + (allSel ? " on" : some ? " some" : ""), "aria-label": `Select ${g.label}`, html: icon(allSel ? "check" : "minus"),
        onclick: () => { g.items.forEach((e) => (allSel ? LV.sel.delete(e.id) : LV.sel.add(e.id))); renderGridOnly(); } }),
        g.label, h("button", { class: "chev", "aria-label": closed ? "Expand" : "Collapse", onclick: () => { closed ? LV.collapsed.delete(g.key) : LV.collapsed.add(g.key); renderGridOnly(); } }, ic("up"))),
      h("span", { class: "meta" }, `${g.items.length} item${g.items.length > 1 ? "s" : ""} · ${fmtBytes(g.items.reduce((s, e) => s + (e.size || 0), 0))}`)) : null,
    closed ? null : h("div", { class: "grid" + view + (LV.sel.size ? " selecting" : "") }, g.items.map(card))];
  }), pages > 1 ? pager(pages) : null);
  renderSelbar();
}

function pager(pages) {
  const btn = (p, label = p) => h("button", { class: p === LV.page ? "on" : "", onclick: () => { LV.page = p; renderGridOnly(); $('[data-page="library"]').scrollTop = 0; } }, label);
  const nums = [];
  for (let p = 1; p <= pages; p++) if (p === 1 || p === pages || Math.abs(p - LV.page) <= 2) nums.push(p); else if (nums[nums.length - 1] !== "…") nums.push("…");
  return h("div", { class: "pager" }, h("button", { disabled: LV.page === 1, "aria-label": "Previous page", onclick: () => { LV.page--; renderGridOnly(); } }, ic("left")),
    nums.map((p) => (p === "…" ? h("button", { disabled: true }, "…") : btn(p))),
    h("button", { disabled: LV.page === pages, "aria-label": "Next page", onclick: () => { LV.page++; renderGridOnly(); } }, ic("right")));
}

function emptyState() {
  const hk = prettyKey(S.state?.settings.hotkeys.clip);
  const wave = h("div", { class: "wave", html: $(".rail .logo").innerHTML });
  if (LV.search || LV.game !== "all" || LV.kind !== "all") return h("div", { class: "empty" }, h("h2", {}, "No matches"), h("p", {}, "Try a different search, or show all games."),
    h("button", { class: "btn", onclick: () => { Object.assign(LV, { search: "", game: "all", kind: "all" }); renderLibrary(); } }, "Clear filters"));
  const copy = {
    all: ["No clips yet", `Start a game and press ${hk} right after something good happens. It lands here a second later.`],
    recordings: ["No recordings yet", `Press ${prettyKey(S.state?.settings.hotkeys.record)} to record a whole match, or turn on automatic session recording in Settings.`],
    screenshots: ["No screenshots yet", `Press ${prettyKey(S.state?.settings.hotkeys.screenshot)} in game to take one.`],
    favorites: ["No favorites yet", "Star a clip to keep it here. Favorites are never removed by automatic cleanup."],
    folder: ["This folder is empty", "Drag clips onto the folder, or select some and choose Add to folder."],
  }[LV.scope];
  return h("div", { class: "empty" }, wave, h("h2", {}, copy[0]), h("p", {}, copy[1]),
    LV.scope === "all" ? h("button", { class: "btn", onclick: () => api("import_dialog").then((r) => r.length && loadLibrary(r.map((x) => x.id))) }, ic("upload"), "Import existing videos") : null);
}

/* ------------------------------------------------------------------ cards */
function card(e) {
  const isShot = e.kind === "screenshot";
  const img = h("img", { src: `${BASE}thumb/${e.id}.jpg`, loading: "lazy", alt: "" });
  img.onerror = () => { const r = +(img.dataset.r || 0); if (r < 5) { img.dataset.r = r + 1; setTimeout(() => (img.src = `${BASE}thumb/${e.id}.jpg?r=${Date.now()}`), 1000 * 2 ** r); } };
  const vid = isShot ? null : h("video", { loop: true, preload: "none", playsinline: true });
  if (vid) vid.muted = true;
  let timer;
  const sel = LV.sel.has(e.id);
  const tracks = (e.tracks || []).filter((t) => t !== "Mixed audio");
  const el = h("article", { class: "card" + (sel ? " sel" : "") + (S.fresh?.has(e.id) ? " fresh" : ""), tabindex: "0", draggable: "true", "aria-label": e.title, "data-id": e.id,
      onclick: (ev) => {
        if (ev.target.closest("button")) return;
        if (selectablePage() && (LV.sel.size || ev.ctrlKey || ev.metaKey || ev.shiftKey)) return toggleSel(e, ev);
        isShot ? viewScreenshot(e) : openEditor(e.id);
      },
      onkeydown: (ev) => { if (ev.key === "Enter") (isShot ? viewScreenshot(e) : openEditor(e.id)); if (ev.key === " ") { ev.preventDefault(); toggleSel(e, ev); } if (ev.key === "Delete") deleteItems([e.id]); },
      oncontextmenu: (ev) => { ev.preventDefault(); clipMenu(e, ev.clientX, ev.clientY); },
      ondragstart: (ev) => { const ids = LV.sel.has(e.id) ? [...LV.sel] : [e.id]; ev.dataTransfer.setData("text/waver-ids", JSON.stringify(ids)); ev.dataTransfer.effectAllowed = "copy"; },
      onmouseenter: () => { if (!vid) return; timer = setTimeout(() => { vid.src = `${BASE}media/${e.id}`; vid.play().then(() => vid.classList.add("playing")).catch(() => {}); }, 400); },
      onmouseleave: () => { if (!vid) return; clearTimeout(timer); vid.pause(); vid.classList.remove("playing"); vid.removeAttribute("src"); vid.load(); } },
    h("div", { class: "thumb" }, img, vid,
      h("button", { class: "check ck" + (sel ? " on" : ""), "aria-label": sel ? "Deselect" : "Select", html: icon("check"), onclick: (ev) => { ev.stopPropagation(); toggleSel(e, ev); } }),
      e.kind === "edit" ? h("span", { class: "tag edit" }, "Edit") : (e.group || isShot) && e.source ? h("span", { class: "tag", "data-tip": e.group ? "The screen you were looking at. Open it to switch to the others." : null },
        e.source, e.group ? ` +${S.lib.items.filter((x) => x.group === e.group && x.kind === e.kind && x.id !== e.id).length}` : "") : null,
      isShot ? h("span", { class: "badge" }, ic("image"), e.width ? `${e.width}×${e.height}` : "PNG")
        : h("span", { class: "badge" }, ic(KIND_ICON[e.kind] || "film"), fmtDur(e.duration))),
    h("div", { class: "info" },
      h("div", { class: "row1" }, h("div", { class: "title", title: e.title }, e.title),
        h("button", { class: "icon-btn star" + (e.favorite ? " on" : ""), "aria-label": e.favorite ? "Unfavorite" : "Favorite", "data-tip": e.favorite ? "Unfavorite" : "Favorite",
          html: icon(e.favorite ? "starFill" : "star"), onclick: () => api("favorite", { ids: [e.id], value: !e.favorite }).then(() => loadLibrary()) }),
        h("button", { class: "icon-btn", "aria-label": "More", html: icon("more"), onclick: (ev) => { const r = ev.currentTarget.getBoundingClientRect(); clipMenu(e, r.left - 170, r.bottom + 2); } })),
      h("div", { class: "row2" }, h("span", { class: "ago", "data-t": e.created }, ago(e.created)), h("span", {}, e.game),
        h("span", { class: "icons" },
          tracks.length > 1 ? h("span", { class: "track-dots", "data-tip": tracks.join(", ") }, tracks.map((t, i) => h("i", { style: { "--c": trackColor(t, i) } }))) : null,
          (e.markers || []).length ? h("span", { "data-tip": `${e.markers.length} bookmark${e.markers.length > 1 ? "s" : ""}`, html: icon("bookmark") }) : null,
          e.edits ? h("span", { "data-tip": `${e.edits} edit${e.edits > 1 ? "s" : ""} made from this`, html: icon("scissors") }) : null,
          (e.folders || []).length ? h("span", { "data-tip": "In a folder", html: icon("folder") }) : null))));
  return el;
}

const selectablePage = () => S.page === "library" || S.page === "home";
function toggleSel(e, ev) {
  const list = (LV.grid && LV.grid.length ? LV.grid : visibleItems());  // the clips currently on screen (home shows only a few)
  if (ev?.shiftKey && LV.lastClick && list.some((x) => x.id === LV.lastClick)) {
    const a = list.findIndex((x) => x.id === LV.lastClick), b = list.findIndex((x) => x.id === e.id);
    if (a >= 0 && b >= 0) list.slice(Math.min(a, b), Math.max(a, b) + 1).forEach((x) => LV.sel.add(x.id));
  } else LV.sel.has(e.id) ? LV.sel.delete(e.id) : LV.sel.add(e.id);
  LV.lastClick = e.id;
  syncSel();
}

/* Repaint selection in place on whatever grid is showing (home or library) without rebuilding it. */
function syncSel() {
  const selecting = LV.sel.size > 0;
  $$(".card[data-id]").forEach((el) => {
    const on = LV.sel.has(el.dataset.id);
    el.classList.toggle("sel", on);
    el.querySelector(".ck")?.classList.toggle("on", on);
  });
  $$(".grid, .hrow").forEach((g) => g.classList.toggle("selecting", selecting));
  renderSelbar();
}

function renderSelbar() {
  $(".selbar")?.remove();
  if (!LV.sel.size || !selectablePage()) return;
  const ids = [...LV.sel];
  const items = S.lib.items.filter((e) => LV.sel.has(e.id));
  const videos = items.filter((e) => e.kind !== "screenshot");
  const allFav = items.every((e) => e.favorite);
  document.body.append(h("div", { class: "selbar", role: "toolbar", "aria-label": "Selected items" },
    h("span", { class: "n" }, `${ids.length} selected`),
    h("button", { class: "btn ghost", onclick: () => api("favorite", { ids, value: !allFav }).then(() => loadLibrary()) }, ic(allFav ? "star" : "starFill"), allFav ? "Unfavorite" : "Favorite"),
    h("button", { class: "btn ghost", onclick: (e) => folderMenu(e.currentTarget, ids) }, ic("folder"), "Add to folder"),
    videos.length >= 2 ? h("button", { class: "btn ghost", "data-tip": "Joins them oldest → newest", onclick: () => combineClips(videos) }, ic("combine"), "Combine") : null,
    videos.length ? h("button", { class: "btn ghost", onclick: () => batchExport(videos) }, ic("discord"), "Export for Discord") : null,
    h("button", { class: "btn ghost", onclick: () => api("copy_files", { ids }).then((n) => toast(`Copied ${n} file${n > 1 ? "s" : ""}`, "Paste them anywhere with Ctrl+V")).catch(errorToast) }, ic("copy"), "Copy"),
    h("button", { class: "btn ghost", onclick: () => deleteItems(ids) }, ic("trash"), "Delete"),
    LV.scope === "folder" ? h("button", { class: "btn ghost", onclick: () => api("folder_add", { ids, folder: LV.folder, add: false }).then(() => { LV.sel.clear(); loadLibrary(); }) }, "Remove from folder") : null,
    h("button", { class: "icon-btn", "aria-label": "Clear selection", onclick: () => { LV.sel.clear(); syncSel(); } }, ic("x"))));
}

/* ------------------------------------------------------------------ actions */
function clipMenu(e, x, y) {
  const isShot = e.kind === "screenshot";
  openMenu(x, y, [
    isShot ? { label: "View", icon: "image", run: () => viewScreenshot(e) } : { label: "Edit", icon: "edit", run: () => openEditor(e.id) },
    { label: "Open in default player", icon: "play", run: () => api("open_clip", { id: e.id }).catch(errorToast) },
    { label: "Copy file", icon: "copy", k: "for Discord", run: () => api("copy_files", { ids: [e.id] }).then(() => toast("Copied", "Paste it anywhere with Ctrl+V")).catch(errorToast) },
    { label: "Copy path", icon: "link", run: () => navigator.clipboard.writeText(`${S.state.settings.clips_dir}/${e.path}`).then(() => toast("Path copied")) },
    { label: "Show in Explorer", icon: "folder", run: () => api("show_in_folder", { id: e.id }).catch(errorToast) },
    "-",
    { label: "Rename", icon: "rename" in I ? "rename" : "edit", run: async () => { const t = await promptBox("Rename", e.title, "Rename"); if (t) api("rename", { id: e.id, title: t }).then(() => loadLibrary()).catch(errorToast); } },
    { label: "Add to folder", icon: "folder", run: () => folderMenu(null, [e.id], x, y) },
    !isShot ? { label: "Export for Discord", icon: "discord", run: () => batchExport([e]) } : null,
    { label: "Details and notes", icon: "info", run: () => clipInfo(e) },
    "-",
    { label: "Delete", icon: "trash", danger: true, k: "Del", run: () => deleteItems([e.id]) },
  ]);
}
function folderMenu(anchor, ids, x, y) {
  const items = [...S.lib.folders.map((f) => ({ label: f.name, icon: "folder", run: () => api("folder_add", { ids, folder: f.id }).then(() => { toast(`Added to ${f.name}`); LV.sel.clear(); loadLibrary(); }) })),
    S.lib.folders.length ? "-" : null, { label: "New folder...", icon: "folderPlus", run: () => createFolder(ids) }];
  anchor ? menuAt(anchor, items) : openMenu(x, y, items);
}
async function createFolder(ids) {
  const name = await promptBox("New folder", "", "Create", "Folders group clips without moving the files.");
  if (!name) return;
  await api("folder_create", { name, ids: Array.isArray(ids) ? ids : null }).catch(errorToast);
  LV.sel.clear(); loadLibrary();
}
async function renameFolder(f) { const n = await promptBox("Rename folder", f.name, "Rename"); if (n) { await api("folder_rename", { id: f.id, name: n }); loadLibrary(); } }
async function deleteFolder(f) {
  if (await confirmBox(`Delete "${f.name}"?`, "Only the folder is removed. The clips stay in your library.", "Delete folder", true)) { await api("folder_delete", { id: f.id }); go("library"); loadLibrary(); }
}
function folderTile(f) {
  return h("div", { class: "folder", tabindex: "0", onclick: (e) => { if (!e.target.closest("button")) go("library", { scope: "folder", folder: f.id }); },
      onkeydown: (e) => { if (e.key === "Enter") go("library", { scope: "folder", folder: f.id }); },
      ondragover: (e) => { e.preventDefault(); e.currentTarget.classList.add("drop"); }, ondragleave: (e) => e.currentTarget.classList.remove("drop"),
      ondrop: (e) => { e.preventDefault(); e.currentTarget.classList.remove("drop"); const ids = JSON.parse(e.dataTransfer.getData("text/waver-ids") || "[]"); if (ids.length) api("folder_add", { ids, folder: f.id }).then(() => { toast(`Added ${ids.length} to ${f.name}`); loadLibrary(); }); } },
    ic("folder"), h("b", {}, f.name), h("span", { class: "n" }, f.count),
    h("button", { class: "icon-btn", "aria-label": "Folder options", onclick: (e) => menuAt(e.currentTarget, [{ label: "Rename", icon: "edit", run: () => renameFolder(f) }, { label: "Delete folder", icon: "trash", danger: true, run: () => deleteFolder(f) }]) }, ic("more")));
}
async function deleteItems(ids) {
  ids = groupIds(ids);
  const n = await api("delete", { ids }).catch(errorToast);
  if (!n) return;
  ids.forEach((i) => LV.sel.delete(i));
  await loadLibrary();
  toast(`Moved ${n} item${n > 1 ? "s" : ""} to Recently Deleted`, `They're kept for ${S.state.settings.trash_days} days.`, { kind: "info", actions: [{ label: "Undo", primary: true, run: () => api("restore", { ids }).then(() => loadLibrary()) }] });
}
async function combineClips(videos) {
  const ordered = videos.slice().sort((a, b) => a.created.localeCompare(b.created));
  const name = await promptBox("Combine into one video", `${ordered[0].game} montage`, "Combine", `${ordered.length} clips, oldest first (${fmtDur(ordered.reduce((s, e) => s + (e.duration || 0), 0))} total). You'll find it in Exports and in your library.`);
  if (!name) return;
  api("export_montage", { ids: ordered.map((e) => e.id), opts: { title: name, resolution: "1080" } }).then(() => { toast("Combining clips", "Watch progress in Exports.", { kind: "info", actions: [{ label: "Open Exports", run: () => go("exports") }] }); LV.sel.clear(); renderGridOnly(); }).catch(errorToast);
}
function batchExport(videos) {
  const mb = S.state.settings.discord_limit_mb;
  api("export_batch", { ids: videos.map((e) => e.id), export: { format: "mp4", resolution: "1080", target_mb: mb, audio: "mix", label: "Discord" } })
    .then(() => toast(`Making ${videos.length} Discord-ready cop${videos.length > 1 ? "ies" : "y"}`, `Each fits under ${mb} MB. Progress is in Exports.`, { kind: "info", actions: [{ label: "Open Exports", run: () => go("exports") }] }))
    .catch(errorToast);
}
function clipInfo(e) {
  const notes = h("textarea", { value: e.notes || "", placeholder: "Notes, who was playing, what happened...", "aria-label": "Notes" });
  const rows = [["Game", e.game], ["Type", e.kind], ["Source", e.source || "-"], ["Recorded", new Date(e.created).toLocaleString()], ["Length", e.duration ? fmtDur(e.duration) : "-"],
    ["Resolution", e.width ? `${e.width} × ${e.height}${e.fps ? ` at ${Math.round(e.fps)} FPS` : ""}` : "-"], ["Codec", e.codec || "-"], ["File size", fmtBytes(e.size)],
    ["Audio tracks", (e.tracks || []).join(", ") || "-"], ["Bookmarks", (e.markers || []).map((m) => fmt(m.t, 0)).join(", ") || "-"], ["File", e.path]];
  modal(e.title, null, h("div", {}, h("table", { class: "list" }, rows.map(([k, v]) => h("tr", {}, h("th", {}, k), h("td", { class: k === "File" ? "mono" : "" }, v)))),
    h("div", { class: "field", style: { marginTop: "14px" } }, h("label", {}, "Notes"), notes)),
    [h("button", { class: "btn ghost", onclick: closeLayer }, "Close"), h("button", { class: "btn primary", onclick: () => api("notes", { id: e.id, text: notes.value }).then(() => { closeLayer(); loadLibrary(); toast("Notes saved"); }) }, "Save notes")], { wide: true });
}
function viewScreenshot(e) {
  modal(null, null, h("div", {}, h("img", { src: `${BASE}media/${e.id}`, alt: e.title, style: { width: "100%", borderRadius: "var(--r)", display: "block", maxHeight: "68vh", objectFit: "contain", background: "#000" } }),
    h("div", { style: { display: "flex", alignItems: "center", gap: "10px", marginTop: "12px" } }, h("b", { style: { flex: 1 } }, e.title), h("span", { class: "muted" }, `${e.width}×${e.height} · ${fmtBytes(e.size)}`))),
    [h("button", { class: "btn ghost", onclick: () => { closeLayer(); deleteItems([e.id]); } }, ic("trash"), "Delete"),
      h("button", { class: "btn", onclick: () => api("show_in_folder", { id: e.id }) }, ic("folder"), "Show in Explorer"),
      h("button", { class: "btn", onclick: () => api("open_clip", { id: e.id }) }, ic("open"), "Open"),
      h("button", { class: "btn primary", onclick: () => api("copy_files", { ids: [e.id] }).then(() => toast("Copied", "Paste it anywhere with Ctrl+V")).catch(errorToast) }, ic("copy"), "Copy")], { wide: true });
}

/* ------------------------------------------------------------------ Recently Deleted */
PAGES.trash = {
  async render() {
    const page = $('[data-page="trash"]');
    const items = await api("deleted").catch(() => []);
    const days = S.state.settings.trash_days;
    const left = (e) => Math.max(0, days - Math.floor((Date.now() - new Date(e.deleted_at)) / 86400000));
    put(page, h("div", { class: "page-title" }, h("h1", {}, "Recently deleted"), h("span", { class: "sub" }, `Kept for ${days} days, then removed for good`),
      h("div", { class: "right" }, items.length ? h("button", { class: "btn", onclick: () => api("restore", { ids: items.map((e) => e.id) }).then(() => { loadLibrary(); PAGES.trash.render(); toast(`Restored ${items.length} items`); }) }, ic("restore"), "Restore all") : null,
        items.length ? h("button", { class: "btn danger", onclick: async () => { if (await confirmBox("Delete everything for good?", `${items.length} items (${fmtBytes(items.reduce((s, e) => s + (e.size || 0), 0))}) go to the Windows Recycle Bin.`, "Delete for good", true)) { await api("empty_trash"); PAGES.trash.render(); } } }, ic("trash"), "Empty") : null)),
      items.length ? h("div", { class: "grid" }, items.map((e) => h("article", { class: "card" },
        h("div", { class: "thumb" }, h("img", { src: `${BASE}thumb/${e.id}.jpg`, alt: "", loading: "lazy" }), h("span", { class: "tag" }, `${left(e)} day${left(e) === 1 ? "" : "s"} left`),
          e.kind !== "screenshot" ? h("span", { class: "badge" }, ic(KIND_ICON[e.kind] || "film"), fmtDur(e.duration)) : null),
        h("div", { class: "info" }, h("div", { class: "row1" }, h("div", { class: "title" }, e.title)),
          h("div", { class: "row2" }, h("button", { class: "btn small", onclick: () => api("restore", { ids: [e.id] }).then(() => { loadLibrary(); PAGES.trash.render(); toast("Restored", e.title); }) }, ic("restore"), "Restore"),
            h("button", { class: "btn small ghost", onclick: async () => { if (await confirmBox("Delete for good?", `"${e.title}" goes to the Windows Recycle Bin.`, "Delete", true)) { await api("purge", { ids: [e.id] }); PAGES.trash.render(); } } }, "Delete"))))))
        : h("div", { class: "empty" }, h("h2", {}, "Nothing here"), h("p", {}, "Deleted clips wait here so a mis-click never loses footage.")));
  },
};

addEventListener("keydown", (e) => {
  if (e.key !== "Escape" || S.page !== "library" || !LV.sel.size || $("#layer").children.length || e.target.closest("input, textarea, select")) return;
  LV.sel.clear(); renderGridOnly();
});
