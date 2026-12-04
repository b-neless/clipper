"use strict";
/* Colour in the preview: the video (and any transition or animation being drawn) shown through the same 3D lookup
   table the export applies with FFmpeg's lut3d (app/colour.py builds it for both). */

const COL = { cat: null, canvas: null, G: null, key: "", identity: true, busy: false, again: false };
const COL_SLIDERS = [["temp", "Temperature"], ["tint", "Tint"], ["saturation", "Saturation"], ["exposure", "Exposure"], ["contrast", "Contrast"],
  ["highlights", "Highlights"], ["shadows", "Shadows"], ["whites", "Whites"], ["blacks", "Blacks"], ["fade", "Fade"]];

COL.load = async () => { if (!COL.cat) { try { COL.cat = await api("colour_catalogue"); } catch { COL.cat = { looks: [] }; } } return COL.cat; };
/* Today's colour settings from anything a project stored (older ones had a preset and three multipliers; colour.py's
   normalise() maps them the same way). */
function colFromAny(c) {
  c = c || {};
  const out = { look: "none", intensity: 1 };
  for (const [k] of COL_SLIDERS) out[k] = 0;
  if ("look" in c) return { ...out, ...c };
  out.look = c.preset && c.preset !== "none" ? c.preset : "none";
  out.exposure = (c.brightness || 0) * 2; out.contrast = (c.contrast ?? 1) - 1; out.saturation = (c.saturation ?? 1) - 1;
  return out;
}
function colSettings() { if (!Ed.exp.color || !("look" in Ed.exp.color)) Ed.exp.color = colFromAny(Ed.exp.color); return Ed.exp.color; }
const colIdentity = (c) => (c.look === "none" || !(c.intensity > 0.001)) && COL_SLIDERS.every(([k]) => Math.abs(c[k] || 0) < 1e-4);

const COL_FS = `#version 300 es
precision highp float; precision highp sampler3D;
uniform sampler2D src; uniform sampler3D lut; uniform vec4 crop; uniform float n;
in vec2 vuv; out vec4 o;
void main() { vec3 c = texture(src, crop.xy + vuv * crop.zw).rgb; o = vec4(texture(lut, c * (n - 1.0) / n + 0.5 / n).rgb, 1.0); }`;
function colGL() {
  if (COL.G) return COL.G;
  COL.canvas = h("canvas", { class: "gl-layer col-layer", "aria-hidden": "true" });
  COL.canvas.hidden = true;
  (AN.canvas || TR.canvas || video).after(COL.canvas);
  const gl = COL.canvas.getContext("webgl2", { premultipliedAlpha: false, preserveDrawingBuffer: true, antialias: false });
  if (!gl) return (COL.G = false);
  const mk = (type, src) => { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); return s; };
  const p = gl.createProgram(); gl.attachShader(p, mk(gl.VERTEX_SHADER, TR_VS)); gl.attachShader(p, mk(gl.FRAGMENT_SHADER, COL_FS)); gl.linkProgram(p);
  const buf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, buf); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
  const tex2 = gl.createTexture(), tex3 = gl.createTexture();
  gl.bindTexture(gl.TEXTURE_2D, tex2);
  for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
  gl.bindTexture(gl.TEXTURE_3D, tex3);
  for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_R, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_3D, k, v);
  COL.G = { gl, p, buf, tex2, tex3, n: 33, pos: gl.getAttribLocation(p, "pos"), L: (k) => gl.getUniformLocation(p, k) };
  return COL.G;
}
/* Fetch the table for the current settings (latest wins) and redraw. */
COL.refresh = async () => {
  if (!Ed.exp) return;
  const c = colSettings(), key = JSON.stringify(c);
  COL.identity = colIdentity(c);
  if (COL.identity) { COL.key = key; COL.draw(); return; }
  if (key === COL.key) return COL.draw();
  if (COL.busy) { COL.again = true; return; }
  COL.busy = true;
  try {
    const r = await api("colour_lut", { colour: c });
    const G = colGL();
    if (G) {
      const bytes = Uint8Array.from(atob(r.data), (ch) => ch.charCodeAt(0));
      G.gl.bindTexture(G.gl.TEXTURE_3D, G.tex3);
      G.gl.pixelStorei(G.gl.UNPACK_ALIGNMENT, 1);
      G.gl.texImage3D(G.gl.TEXTURE_3D, 0, G.gl.RGB8, r.n, r.n, r.n, 0, G.gl.RGB, G.gl.UNSIGNED_BYTE, bytes);
      G.n = r.n;
    }
    COL.key = key;
  } catch { /* keep the last table */ }
  COL.busy = false;
  if (COL.again) { COL.again = false; return COL.refresh(); }
  COL.draw();
};
/* Draw what's on screen (video, or the transition/animation canvas over it) through the table. */
COL.draw = () => {
  // keep showing the last table while a new one is fetched, so dragging a slider doesn't flicker
  if (COL.identity || !COL.key || !Ed.active || !video.videoWidth) { if (COL.canvas) COL.canvas.hidden = true; return; }
  const G = colGL();
  if (!G) return;
  const gl = G.gl, fit = fitMode();
  const vw = video.clientWidth || 1, vh = video.clientHeight || 1;
  const box = fit ? { x: 0, y: 0, w: $("#ed-box").clientWidth, h: $("#ed-box").clientHeight } : { x: video.offsetLeft, y: video.offsetTop, w: vw, h: vh };
  const scale = Math.min((devicePixelRatio || 1) * Math.max(1, Ed.pz || 1), fit ? 2 : video.videoWidth / vw);
  const W = Math.max(2, Math.round(box.w * scale)), H = Math.max(2, Math.round(box.h * scale));
  const c = COL.canvas;
  if (c.width !== W) c.width = W;
  if (c.height !== H) c.height = H;
  const over = FX.shown && FX.canvas && !FX.canvas.hidden ? FX.canvas : AN.shown && AN.canvas && !AN.canvas.hidden ? AN.canvas : TR.canvas && !TR.canvas.hidden ? TR.canvas : null;
  // a mirrored part: the video's CSS flip; transition and animation canvases already carry the flip
  Object.assign(c.style, { left: box.x + "px", top: box.y + "px", width: box.w + "px", height: box.h + "px", opacity: video.style.opacity, transform: over ? "" : video.style.transform });
  gl.useProgram(G.p);
  gl.bindBuffer(gl.ARRAY_BUFFER, G.buf); gl.enableVertexAttribArray(G.pos); gl.vertexAttribPointer(G.pos, 2, gl.FLOAT, false, 0, 0);
  gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_3D, G.tex3);
  gl.uniform1i(G.L("src"), 0); gl.uniform1i(G.L("lut"), 1); gl.uniform1f(G.L("n"), G.n); gl.uniform4f(G.L("crop"), 0, 0, 1, 1);
  const pass = (src, vx, vy, w_, h_) => {
    gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, G.tex2);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, src);
    gl.viewport(vx, H - vy - h_, w_, h_);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
  };
  pass(fit ? trCompose(1, video, W, H) : video, 0, 0, W, H);
  if (over) { const r = frameRect(), k = W / box.w; pass(over, Math.round(r.x * k), Math.round(r.y * k), Math.round(r.w * k), Math.round(r.h * k)); }
  c.hidden = false;
};

/* The Look panel: looks, how strong, and the adjustment sliders. */
function renderColourPanel(field) {
  if (!COL.cat) { COL.load().then(() => { if (Ed.tab === "look") renderInspector(); }); return [h("div", { class: "hint" }, "Loading looks…")]; }
  const c = colSettings();
  const set = (fn) => { edit(() => fn(c)); COL.refresh(); renderInspector(); };
  const parts = [h("b", {}, "Looks"), h("div", { class: "ta-grid" }, COL.cat.looks.map((l) => h("button", { class: "pick simple ta-pick" + (c.look === l.id ? " on" : ""), "data-look": l.id, onclick: () => set((x) => { x.look = l.id; if (!(x.intensity > 0)) x.intensity = 1; }) }, l.name)))];
  const slider = (key, label, min, max, fmt) => {
    let before; const v = h("span", {}, fmt(c[key] || 0));
    return field(h("span", {}, label, " ", v), h("input", { type: "range", min, max, step: 0.01, value: c[key] || 0, "aria-label": label,
      onpointerdown: () => (before = Ed.snapshot()), oninput: (e) => { c[key] = +e.target.value; v.textContent = fmt(c[key]); COL.refresh(); },
      ondblclick: () => { edit(() => (c[key] = key === "intensity" ? 1 : 0)); COL.refresh(); renderInspector(); }, onchange: () => edit(null, { before }) }));
  };
  if (c.look !== "none") parts.push(slider("intensity", "Strength", 0, 1, (x) => `${Math.round(x * 100)}%`));
  parts.push(h("b", {}, "Adjust"));
  for (const [k, l] of COL_SLIDERS) parts.push(slider(k, l, k === "fade" ? 0 : -1, 1, (x) => (x > 0 && k !== "fade" ? "+" : "") + Math.round(x * 100)));
  parts.push(h("button", { class: "btn ghost", onclick: () => set((x) => { x.look = "none"; x.intensity = 1; for (const [k] of COL_SLIDERS) x[k] = 0; }) }, "Reset colour"),
    h("div", { class: "hint" }, "Double-click a slider to reset it. The preview shows the video through the same colour table the export uses."));
  return parts;
}
