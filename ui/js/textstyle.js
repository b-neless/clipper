"use strict";
/* Text styles (CapCut's "Text effects"): outline colour and width, a second outer outline, a drop shadow, a glow and a
   two-colour gradient fill. app/textrender.py draws the same for the export. Widths are fractions of the font size.
   text.style = { outline, ow, o2, ow2, shadow, sd, sb, glow, gs, fill2 } (all optional). */

const TS_DEFAULTS = { outline: "#000000", ow: 1 / 14, o2: "", ow2: 0.06, shadow: "", sd: 0.08, sb: 0.12, glow: "", gs: 0.25, fill2: "" };
const tsOf = (x) => ({ ...TS_DEFAULTS, ...(x.style || {}) });
const tsRgba = (hex, a) => { const n = parseInt(hex.slice(1), 16); return `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${a})`; };

/* CSS for the text's div: the outline as -webkit-text-stroke, the outer outline as a copy of the text underneath with a
   wider stroke (see style.css), and the glow and shadow as drop-shadow filters (glow twice, then the shadow, in the
   export's order). */
function tsCss(x, size) {
  const s = tsOf(x), w = s.ow > 0 ? Math.max(2, size * s.ow) : 0, out = {};
  out.webkitTextStroke = w ? `${w}px ${tsRgba(s.outline, 0.85)}` : "0px transparent";
  // the second outline is the text again underneath (div::before, or each letter's ::before), drawn with a wider stroke
  out["--o2w"] = s.o2 ? `${(w + 2 * size * s.ow2).toFixed(2)}px` : "0px";
  out["--o2c"] = s.o2 || "transparent";
  out.filter = tsFilter(x, size);
  if (s.fill2) Object.assign(out, { "--g1": x.color || "#ffffff", "--g2": s.fill2 });
  return out;
}
function tsFilter(x, size) {
  const s = tsOf(x), f = [];
  if (s.glow) f.push(`drop-shadow(0 0 ${(s.gs * size).toFixed(2)}px ${s.glow})`, `drop-shadow(0 0 ${(s.gs * size).toFixed(2)}px ${s.glow})`);
  if (s.shadow) f.push(`drop-shadow(${(s.sd * size * 0.6).toFixed(2)}px ${(s.sd * size * 0.8).toFixed(2)}px ${(s.sb * size).toFixed(2)}px ${s.shadow})`);
  return f.join(" ");
}

/* Ready-made styles: Waver's own designs in the kinds CapCut's Text effects come in. */
const TS_PRESETS = [
  ["Plain", "#ffffff", {}], ["No outline", "#ffffff", { ow: 0 }], ["Bold outline", "#ffffff", { ow: 0.16 }],
  ["Pop", "#ffffff", { ow: 0.12, o2: "#ff2d95", ow2: 0.07 }], ["Comic", "#ffe600", { ow: 0.14, o2: "#ffffff", ow2: 0.05, shadow: "#000000", sd: 0.1, sb: 0 }],
  ["Neon pink", "#ffffff", { ow: 0.04, outline: "#ff3dbb", glow: "#ff3dbb", gs: 0.35 }], ["Neon blue", "#e8fbff", { ow: 0.04, outline: "#2ad4ff", glow: "#2ad4ff", gs: 0.35 }],
  ["Sunset", "#ffd23f", { ow: 0.08, fill2: "#ff4f8b" }], ["Gold", "#fff2a8", { ow: 0.06, outline: "#5a3a08", fill2: "#c8891a", shadow: "#000000", sd: 0.06, sb: 0.08 }],
  ["Ice", "#ffffff", { ow: 0.06, outline: "#0b3a5a", fill2: "#7fd3ff", glow: "#7fd3ff", gs: 0.2 }], ["Fire", "#fff07a", { ow: 0.07, outline: "#3a0a00", fill2: "#ff3b1a", glow: "#ff6a00", gs: 0.25 }],
  ["Soft shadow", "#ffffff", { ow: 0, shadow: "#000000", sd: 0.06, sb: 0.25 }], ["Hard shadow", "#ffffff", { ow: 0.06, shadow: "#ff2d95", sd: 0.14, sb: 0 }],
  ["Sticker", "#111111", { ow: 0, o2: "#ffffff", ow2: 0.12, shadow: "#000000", sd: 0.05, sb: 0.15 }], ["Retro", "#ff7a1a", { ow: 0.08, outline: "#3a1a5a", fill2: "#ffd23f", o2: "#22d3ee", ow2: 0.06 }],
  ["Mint", "#b8ffd9", { ow: 0.08, outline: "#0f5132", shadow: "#0f5132", sd: 0.1, sb: 0 }],
];
const tsSame = (x, p) => (x.color || "#ffffff") === p[1] && JSON.stringify(x.style || {}) === JSON.stringify(p[2]);

function renderTextStylePanel(field, x) {
  const s = tsOf(x);
  const redraw = () => { $("#ed-text-layer").dataset.k = ""; renderTextLayer(video.currentTime); };
  const set = (fn, again = true) => { edit(() => { x.style = { ...(x.style || {}) }; fn(x.style); for (const k of Object.keys(x.style)) if (x.style[k] === TS_DEFAULTS[k]) delete x.style[k]; if (!Object.keys(x.style).length) delete x.style; }); redraw(); if (again) renderInspector(); };
  const colour = (key, label) => h("input", { type: "color", value: s[key] || "#ffffff", "aria-label": label, onchange: (e) => set((st) => (st[key] = e.target.value)) });
  const range = (key, label, min, max, step) => { let before; return h("input", { type: "range", min, max, step, value: s[key], "aria-label": label,
    onpointerdown: () => (before = Ed.snapshot()), oninput: (e) => { x.style = { ...(x.style || {}), [key]: +e.target.value }; redraw(); }, onchange: () => edit(null, { before }) }); };
  const toggle = (key, label, on) => h("label", { class: "switch", "aria-label": label }, h("input", { type: "checkbox", checked: !!s[key], onchange: (e) => set((st) => (st[key] = e.target.checked ? on : "")) }), h("span"));
  const tile = (p) => h("button", { class: "ta-pick ts-pick" + (tsSame(x, p) ? " on" : ""), "data-style": p[0], onclick: () => { edit(() => { x.color = p[1]; x.style = { ...p[2] }; if (!Object.keys(x.style).length) delete x.style; }); redraw(); renderInspector(); } },
    h("span", { class: "ts-aa" + (p[2].fill2 ? " grad" : "") + (p[2].o2 ? " o2" : ""), "data-t": "Aa", style: { color: p[1], ...tsCss({ color: p[1], style: p[2] }, 22) } }, h("span", {}, "Aa")), h("small", {}, p[0]));
  // direct text props (not part of style): line spacing, letter spacing (tracking) and the bubble
  const prop = (key, min, max, step, dflt) => { let before; return h("input", { type: "range", min, max, step, value: x[key] ?? dflt, "aria-label": key,
    onpointerdown: () => (before = Ed.snapshot()), oninput: (e) => { x[key] = +e.target.value; redraw(); }, onchange: () => { if ((x[key] ?? dflt) === dflt) delete x[key]; edit(null, { before }); } }); };
  const bub = x.bubble, setBub = (fn) => { edit(() => { if (!x.bubble) x.bubble = { color: "#000000", opacity: 0.55, radius: 0.2, pad: 0.3 }; else x.bubble = { ...x.bubble }; fn(x.bubble); }); redraw(); renderInspector(); };
  const bubRange = (key, label, min, max, step) => { let before; return h("input", { type: "range", min, max, step, value: bub?.[key], "aria-label": label,
    onpointerdown: () => (before = Ed.snapshot()), oninput: (e) => { x.bubble = { ...x.bubble, [key]: +e.target.value }; redraw(); }, onchange: () => edit(null, { before }) }); };
  const mine = ui().text_presets || [];
  const myTile = (pr) => h("button", { class: "ta-pick ts-pick", "data-style": pr.name, oncontextmenu: (ev) => { ev.preventDefault(); menuAt(ev.currentTarget, [{ label: "Delete preset", icon: "trash", danger: true, run: () => deleteTextPreset(pr.name) }]); },
    onclick: () => { edit(() => applyTextPreset(x, pr)); redraw(); renderInspector(); } },
    h("span", { class: "ts-aa" + (pr.style?.fill2 ? " grad" : "") + (pr.style?.o2 ? " o2" : ""), "data-t": "Aa", style: { color: pr.color || "#fff", ...tsCss({ color: pr.color, style: pr.style }, 22) } }, h("span", {}, "Aa")), h("small", {}, pr.name));
  return [h("b", {}, "Style"), h("div", { class: "ta-grid ts-grid" }, TS_PRESETS.map(tile)),
    h("button", { class: "btn small ghost", onclick: () => saveTextPreset(x) }, ic("sparkle"), "Save this style as a preset"),
    mine.length ? [h("b", {}, "My styles"), h("div", { class: "ta-grid ts-grid" }, mine.map(myTile))] : null,
    field("Line spacing", prop("lh", 0.8, 2.5, 0.05, 1.12)),
    field("Letter spacing", prop("tracking", -0.05, 0.6, 0.01, 0)),
    field("Bubble", h("div", { class: "num-row" }, h("label", { class: "switch", "aria-label": "Bubble" }, h("input", { type: "checkbox", checked: !!bub, onchange: (e) => { edit(() => { if (e.target.checked) x.bubble = { color: "#000000", opacity: 0.55, radius: 0.2, pad: 0.3 }; else delete x.bubble; }); redraw(); renderInspector(); } }), h("span")),
      bub ? h("input", { type: "color", value: bub.color || "#000000", "aria-label": "Bubble colour", onchange: (e) => setBub((b) => (b.color = e.target.value)) }) : null)),
    bub ? field("Bubble opacity", bubRange("opacity", "Bubble opacity", 0, 1, 0.05)) : null,
    bub ? field("Bubble roundness", bubRange("radius", "Bubble roundness", 0, 1, 0.05)) : null,
    bub ? field("Bubble padding", bubRange("pad", "Bubble padding", 0, 1.2, 0.05)) : null,
    field("Outline", h("div", { class: "num-row" }, colour("outline", "Outline colour"), range("ow", "Outline width", 0, 0.25, 0.005))),
    field("Second outline", h("div", { class: "num-row" }, toggle("o2", "Second outline", "#ffffff"), s.o2 ? colour("o2", "Second outline colour") : null, s.o2 ? range("ow2", "Second outline width", 0.01, 0.25, 0.005) : null)),
    field("Shadow", h("div", { class: "num-row" }, toggle("shadow", "Shadow", "#000000"), s.shadow ? colour("shadow", "Shadow colour") : null, s.shadow ? range("sd", "Shadow distance", 0, 0.4, 0.01) : null, s.shadow ? range("sb", "Shadow softness", 0, 0.6, 0.01) : null)),
    field("Glow", h("div", { class: "num-row" }, toggle("glow", "Glow", "#ff3dbb"), s.glow ? colour("glow", "Glow colour") : null, s.glow ? range("gs", "Glow size", 0.05, 0.8, 0.01) : null)),
    field("Gradient", h("div", { class: "num-row" }, toggle("fill2", "Gradient", "#ff4f8b"), s.fill2 ? colour("fill2", "Gradient bottom colour") : null))];
}

/* Text style presets: the look (colour, outline/shadow/glow/gradient, size, font, bubble, spacing and animation). */
const TEXT_PRESET_KEYS = ["color", "style", "size", "font", "case", "background", "bubble", "tracking", "lh", "anim"];
function applyTextPreset(x, pr) {
  for (const k of TEXT_PRESET_KEYS) { if (pr[k] === undefined) delete x[k]; else x[k] = JSON.parse(JSON.stringify(pr[k])); }
}
async function saveTextPreset(x) {
  const name = (await promptBox("Save text style", "", "Save", "Saves the colour, outline, shadow, glow, gradient, size, font, bubble, spacing and animation."))?.trim();
  if (!name) return;
  const pr = { name };
  for (const k of TEXT_PRESET_KEYS) if (x[k] !== undefined) pr[k] = JSON.parse(JSON.stringify(x[k]));
  const list = (ui().text_presets || []).filter((p) => p.name !== name).concat([pr]);
  if (await saveSettings({ ui: { text_presets: list } })) { toast(`Saved style ${name}`); renderInspector(); }
}
async function deleteTextPreset(name) {
  await saveSettings({ ui: { text_presets: (ui().text_presets || []).filter((p) => p.name !== name) } });
  renderInspector();
}
