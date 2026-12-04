"use strict";
/* The frame shape (aspect ratio) menu under the preview, like CapCut's: Original, Custom, landscape, portrait and
   square ratios with a little rectangle for each, then whether the picture fills the frame (cropped, drag to choose
   what's kept) or fits inside it over a blurred or coloured background. Recently used shapes come first. */

const RATIO_GROUPS = [["16:9", "4:3", "2.35:1", "2:1", "1.85:1"], ["9:16", "3:4", "5.8in", "1:1"], ["4:5", "5:4", "3:2", "2:3", "21:9", "32:9", "2.39:1", "2.40:1"]];
const ratioStore = (key, fallback) => { try { return JSON.parse(localStorage.getItem(key) || "null") ?? fallback; } catch { return fallback; } };
const ratioSave = (key, v) => { try { localStorage.setItem(key, JSON.stringify(v)); } catch { /* private mode */ } };

function ratioLabel() {
  const e = Ed.exp || {};
  if (e.aspect === "custom") return frameShape() ? `${e.custom_w}×${e.custom_h}` : "Custom";
  return ASPECTS[e.aspect]?.[0] || "Original";
}
function ratioIcon(shape) {
  const [w, h_] = shape || [Ed.a?.width || 16, Ed.a?.height || 9];
  const s = Math.min(16 / w, 12 / h_);
  return h("i", { class: "ratio-ic", "aria-hidden": "true", style: { width: Math.max(4, Math.round(w * s)) + "px", height: Math.max(4, Math.round(h_ * s)) + "px" } });
}
function setFrame(patch) {
  edit(() => Object.assign(Ed.exp, patch));
  if (patch.aspect && patch.aspect !== "original") {
    const key = patch.aspect === "custom" ? `custom:${Ed.exp.custom_w}x${Ed.exp.custom_h}` : patch.aspect;
    ratioSave("waver.ratioRecent", [key, ...ratioStore("waver.ratioRecent", []).filter((k) => k !== key)].slice(0, 3));
  }
  fitVideo(); clampPan(); applyPreviewZoom(); TR.invalidate();
  if (Ed.tab === "export") renderInspector();
  updateRatioButton();
}
function updateRatioButton() {
  const icon = $("#tp-ratio-icon");
  if (!icon) return;
  put(icon, ratioIcon(frameShape()));
  $("#tp-ratio-label").textContent = ratioLabel();
}

function openRatioMenu(anchor) {
  closeRatioMenu();
  const e = Ed.exp, cur = e.aspect;
  const item = (key, label, shape, extra) => h("button", { class: "rm-item" + (key === cur && (!extra || extra.on) ? " on" : ""), role: "menuitemradio",
    "aria-checked": key === cur ? "true" : "false", onclick: () => { setFrame({ aspect: key, ...(extra?.patch || {}) }); closeRatioMenu(); } },
  h("span", { class: "rm-check", html: key === cur && (!extra || extra.on) ? icon("check") : "" }), h("span", { class: "rm-label" }, label), ratioIcon(shape));
  const recents = ratioStore("waver.ratioRecent", []).filter((k) => k !== cur && (k.startsWith("custom:") || ASPECTS[k]));
  const recentItems = recents.map((k) => {
    if (!k.startsWith("custom:")) return item(k, ASPECTS[k][0], ASPECTS[k][1]);
    const [w, h_] = k.slice(7).split("x").map(Number);
    return item("custom", `${w}×${h_}`, [w, h_], { patch: { custom_w: w, custom_h: h_ }, on: false });
  });
  const cw = h("input", { type: "number", min: 16, max: 7680, step: 2, value: e.custom_w || 1080, "aria-label": "Custom width" });
  const ch = h("input", { type: "number", min: 16, max: 7680, step: 2, value: e.custom_h || 1920, "aria-label": "Custom height" });
  const useCustom = () => {
    const w = Math.round(+cw.value / 2) * 2, h_ = Math.round(+ch.value / 2) * 2;
    if (!(w >= 16 && h_ >= 16 && w <= 7680 && h_ <= 7680)) return toast("Pick a size between 16 and 7680 pixels", null, { kind: "error" });
    setFrame({ aspect: "custom", custom_w: w, custom_h: h_ });
    closeRatioMenu();
  };
  const fit = fitMode() || (e.fit === "fit");
  const menu = h("div", { class: "ratio-menu", id: "ratio-menu", role: "menu", onkeydown: (ev) => { if (ev.key === "Escape") closeRatioMenu(); } },
    recentItems.length ? [h("div", { class: "rm-head" }, "Recent"), recentItems, h("hr")] : null,
    item("original", "Original", null),
    h("div", { class: "rm-custom" + (cur === "custom" ? " on" : "") }, h("span", { class: "rm-check", html: cur === "custom" ? icon("check") : "" }), h("span", { class: "rm-label" }, "Custom"),
      cw, h("span", { class: "rm-x" }, "×"), ch, h("button", { class: "btn small", onclick: useCustom }, "Use")),
    RATIO_GROUPS.map((g, i) => [h("hr"), i === 2 ? [h("div", { class: "rm-head" }, "More"), h("div", { class: "rm-grid" }, g.map((k) => item(k, ASPECTS[k][0], ASPECTS[k][1])))]
      : g.map((k) => item(k, ASPECTS[k][0], ASPECTS[k][1]))]),
    h("hr"),
    h("div", { class: "rm-foot" },
      h("div", { class: "seg" }, [["fill", "Fill frame"], ["fit", "Fit inside"]].map(([v, l]) => h("button", { class: (e.fit || "fill") === v ? "on" : "", onclick: () => { setFrame({ fit: v }); openRatioMenu(anchor); } }, l))),
      fit ? h("div", { class: "rm-bg" }, h("span", {}, "Background"),
        h("div", { class: "seg" }, [["blur", "Blur"], ["color", "Colour"]].map(([v, l]) => h("button", { class: (e.bg || "blur") === v ? "on" : "", onclick: () => { setFrame({ bg: v }); openRatioMenu(anchor); } }, l))),
        e.bg === "color" ? h("input", { type: "color", value: e.bg_color || "#000000", "aria-label": "Background colour", onchange: (ev) => setFrame({ bg_color: ev.target.value }) }) : null) : null,
      !frameShape() ? h("div", { class: "hint" }, "Pick a shape first; Original keeps the clip's own.") : null));
  document.body.append(menu);
  const r = anchor.getBoundingClientRect(), mr = menu.getBoundingClientRect();
  menu.style.left = Math.max(8, Math.min(innerWidth - mr.width - 8, r.right - mr.width)) + "px";
  const above = r.top - mr.height - 6, below = r.bottom + 6;
  menu.style.top = Math.max(8, above > 8 ? above : Math.min(below, innerHeight - mr.height - 8)) + "px";
  setTimeout(() => addEventListener("mousedown", ratioOutside), 0);
  menu.querySelector(".rm-item.on, .rm-item")?.focus();
}
function ratioOutside(ev) { if (!ev.target.closest("#ratio-menu, #tp-ratio, .ratio-btn")) closeRatioMenu(); }
function closeRatioMenu() { $("#ratio-menu")?.remove(); removeEventListener("mousedown", ratioOutside); }
$("#tp-ratio").onclick = (ev) => ($("#ratio-menu") ? closeRatioMenu() : openRatioMenu(ev.currentTarget));
