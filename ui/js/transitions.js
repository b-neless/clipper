"use strict";
/* Transitions in the editor.
   - The catalogue comes from the backend (app/transitions.py): names, parameters and a GLSL shader per transition.
     Export renders the same formulas with numpy, so what the preview shows is what the export makes.
   - A transition lives on the last piece before a cut (piece.tr = { id, dur, params }).
   - It's centred on the cut and uses the footage beyond the cut on both sides, so the edit keeps its length;
     trPlan() works out each one's real length exactly like transitions.plan() does for export.
   - Preview: a WebGL 2 canvas over the frame draws the main video and a second, hidden video through the shader. */

const TR = { cat: null, byId: {}, families: [], eases: [], active: null, ending: null, pre: null, stillState: null, lastStill: null,
  canvas: null, G: null, vB: null, thumbG: null, thumbs: null, previewUntil: null, query: "" };
try { TR.recent = JSON.parse(localStorage.getItem("waver.trRecent") || "[]"); } catch { TR.recent = []; }

TR.load = async () => {
  if (TR.cat) return TR.cat;
  try {
    const c = await api("transitions");
    c.transitions.forEach((t) => (TR.byId[t.id] = t));
    TR.families = c.families; TR.eases = c.eases; TR.cat = c;
  } catch { TR.cat = { transitions: [], families: [], eases: [] }; }
  return TR.cat;
};
TR.defaults = (id) => { const d = { ease: 1 }; for (const p of TR.byId[id]?.params || []) d[p.id] = p.default; return d; };
TR.params = (tr) => ({ ...TR.defaults(tr.id), ...(tr.params || {}) });

function trFps() { const f = String(Ed.exp?.fps ?? "source"); return /^\d+$/.test(f) ? +f : (Ed.a?.fps || 60); }
/* Same rules as transitions.plan(): footage past the cut on both sides, at most half of each part, whole even frames. */
function trPlan() {
  const segs = keptSegs(), fps = trFps(), out = [];
  for (let k = 0; k < segs.length - 1; k++) {
    const tr = segs[k].tr;
    if (!tr || !TR.byId[tr.id]) continue;
    const s0 = segs[k], s1 = segs[k + 1];
    const wanted = tr.dur || TR.byId[tr.id].duration.default;
    const d = Math.min(wanted, (2 * (Ed.D - s0.b)) / s0.speed, (2 * s1.a) / s1.speed, (s0.b - s0.a) / s0.speed - 2 / fps, (s1.b - s1.a) / s1.speed - 2 / fps);
    const frames = Math.floor((d * fps) / 2) * 2;
    if (frames >= 2) out.push({ k, p: s0.p, tr, d: frames / fps, half: frames / fps / 2, wanted, s0, s1 });
    else out.push({ k, p: s0.p, tr, d: 0, half: 0, wanted, s0, s1, none: true });
  }
  return out;
}
const trLive = () => trPlan().filter((x) => !x.none);

/* ---------------------------------------------------------------- WebGL */
const TR_VS = `#version 300 es
in vec2 pos; out vec2 vuv;
void main() { vuv = vec2(pos.x * 0.5 + 0.5, 0.5 - pos.y * 0.5); gl_Position = vec4(pos, 0.0, 1.0); }`;
function glCtx(canvas) {
  const gl = canvas.getContext("webgl2", { premultipliedAlpha: false, preserveDrawingBuffer: true, antialias: false });
  if (!gl) return null;
  const buf = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, buf);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
  const tex = [0, 1].map(() => {
    const t = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, t);
    for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
    return t;
  });
  return { gl, buf, tex, progs: {} };
}
function glProgram(G, id) {
  if (id in G.progs) return G.progs[id];
  const gl = G.gl;
  const mk = (type, src) => { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s)); return s; };
  try {
    const p = gl.createProgram();
    gl.attachShader(p, mk(gl.VERTEX_SHADER, TR_VS));
    gl.attachShader(p, mk(gl.FRAGMENT_SHADER, TR.byId[id].glsl));
    gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p));
    const locs = {};
    G.progs[id] = { p, pos: gl.getAttribLocation(p, "pos"), loc: (n) => (n in locs ? locs[n] : (locs[n] = gl.getUniformLocation(p, n))) };
  } catch (e) { console.warn("transition shader", id, e); G.progs[id] = null; }
  return G.progs[id];
}
const hexRgb = (hx) => { const s = String(hx || "#000000").replace("#", ""); return [0, 2, 4].map((i) => parseInt(s.slice(i, i + 2), 16) / 255 || 0); };
function glDraw(G, id, params, srcA, srcB, prog, res, cropA, cropB, w, hgt) {
  const P = glProgram(G, id);
  if (!P) return false;
  const gl = G.gl;
  gl.viewport(0, 0, w, hgt);
  gl.useProgram(P.p);
  [srcA, srcB].forEach((src, i) => {
    gl.activeTexture(gl.TEXTURE0 + i);
    gl.bindTexture(gl.TEXTURE_2D, G.tex[i]);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, src);
  });
  gl.uniform1i(P.loc("uA"), 0); gl.uniform1i(P.loc("uB"), 1);
  gl.uniform4fv(P.loc("cropA"), cropA); gl.uniform4fv(P.loc("cropB"), cropB);
  gl.uniform2f(P.loc("res"), res[0], res[1]);
  gl.uniform1f(P.loc("prog"), clamp(prog, 0, 1));
  gl.uniform1f(P.loc("p_ease"), +(params.ease ?? 1));
  for (const p of TR.byId[id].params) {
    const l = P.loc("p_" + p.id);
    if (!l) continue;
    if (p.kind === "color") gl.uniform3fv(l, hexRgb(params[p.id])); else gl.uniform1f(l, +params[p.id]);
  }
  gl.bindBuffer(gl.ARRAY_BUFFER, G.buf);
  gl.enableVertexAttribArray(P.pos);
  gl.vertexAttribPointer(P.pos, 2, gl.FLOAT, false, 0, 0);
  gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
  return true;
}

/* ---------------------------------------------------------------- preview compositor */
function trCanvas() {
  if (!TR.canvas) {
    TR.canvas = h("canvas", { class: "gl-layer", "aria-hidden": "true" });
    TR.canvas.hidden = true;
    video.after(TR.canvas);
    TR.G = glCtx(TR.canvas);
  }
  return TR.canvas;
}
function trSecond() {
  if (!TR.vB) {
    TR.vB = h("video", { class: "second-video", preload: "auto", playsinline: "" });
    TR.vB.muted = true;
    $("#ed-box").append(TR.vB);
    TR.vB.addEventListener("seeked", () => TR.redraw());
    TR.vB.addEventListener("loadeddata", () => TR.redraw());
  }
  if (TR.vB.dataset.src !== video.src) { TR.vB.src = video.src; TR.vB.dataset.src = video.src; }
  return TR.vB;
}
TR.reset = () => {
  TR.active = TR.ending = TR.pre = TR.stillState = TR.lastStill = TR.previewUntil = null;
  if (TR.vB) { TR.vB.pause(); TR.vB.removeAttribute("src"); TR.vB.dataset.src = ""; TR.vB.load(); }
  TR.hide();
};
TR.hide = () => { if (TR.canvas) TR.canvas.hidden = true; };
/* A part shown mirrored or upside down: sample its texture backwards (a negative width or height in the crop). */
const flipCrop = (c, fl) => { c = [...c]; if (fl?.includes("h")) { c[0] = 1 - c[0]; c[2] = -c[2]; } if (fl?.includes("v")) { c[1] = 1 - c[1]; c[3] = -c[3]; } return c; };
TR.draw = (it, params, A, B, prog) => {
  const id = it.tr.id;
  const c = trCanvas();
  if (!TR.G || !video.videoWidth) return false;
  const r = frameRect(), vw = video.clientWidth || 1, vh = video.clientHeight || 1;
  Object.assign(c.style, { left: r.x + "px", top: r.y + "px", width: r.w + "px", height: r.h + "px", filter: video.style.filter, opacity: video.style.opacity });
  const fit = fitMode();
  const crop = fit ? [0, 0, 1, 1] : [r.x / vw, r.y / vh, r.w / vw, r.h / vh];
  const res = fit ? [r.w * 2, r.h * 2] : [video.videoWidth * crop[2], video.videoHeight * crop[3]];
  const scale = Math.min((devicePixelRatio || 1) * Math.max(1, Ed.pz || 1), res[0] / r.w);
  const W = Math.max(2, Math.round(r.w * scale)), H = Math.max(2, Math.round(r.h * scale));
  if (c.width !== W) c.width = W;
  if (c.height !== H) c.height = H;
  if (fit) { A = trCompose(0, A, W, H); B = trCompose(1, B, W, H); }
  let ok = false;
  try { ok = glDraw(TR.G, id, params, A, B, prog, res, flipCrop(crop, it.s0?.flip), flipCrop(crop, it.s1?.flip), W, H); } catch (e) { console.warn(e); }
  c.hidden = !ok;
  return ok;
};
/* A fit frame as the export makes it: the background (blurred copy or colour) with the whole picture centred. */
function trCompose(i, src, W, H) {
  TR.comp = TR.comp || [document.createElement("canvas"), document.createElement("canvas")];
  const cv = TR.comp[i];
  if (cv.width !== W) cv.width = W;
  if (cv.height !== H) cv.height = H;
  const g = cv.getContext("2d");
  if (Ed.exp.bg === "color") { g.fillStyle = Ed.exp.bg_color || "#000000"; g.fillRect(0, 0, W, H); }
  else drawCover(g, src, W, H, `blur(${Math.max(2, W / 60)}px) brightness(.94) saturate(1.1)`);
  const vw = src.videoWidth, vh = src.videoHeight, k = Math.min(W / vw, H / vh);
  g.drawImage(src, (W - vw * k) / 2, (H - vh * k) / 2, vw * k, vh * k);
  return cv;
}
/* Where clip time t sits in a transition (for a paused playhead): which video is which and the other video's time. */
function trWindowAt(t) {
  for (const it of trLive()) {
    const { s0, s1, half, d } = it;
    if (t >= s0.b - half * s0.speed && t < s0.b) return { it, mainIsA: true, other: s1.a - ((s0.b - t) / s0.speed) * s1.speed, prog: ((t - s0.b) / s0.speed + half) / d };
    if (t >= s1.a && t < s1.a + half * s1.speed) return { it, mainIsA: false, other: s0.b + ((t - s1.a) / s1.speed) * s0.speed, prog: ((t - s1.a) / s1.speed + half) / d };
  }
  return null;
}
/* Paused: show the blended frame at the playhead. */
TR.still = (t) => {
  if (Ed.playing || TR.active || TR.ending || !TR.cat) return;
  const key = `${t.toFixed(4)}|${Ed.gen}`;
  if (key === TR.lastStill) return;
  TR.lastStill = key;
  const w = trWindowAt(t);
  TR.stillState = w;
  if (!w) return TR.hide();
  const vB = trSecond();
  if (Math.abs(vB.currentTime - w.other) > 0.004) vB.currentTime = w.other; else TR.redraw();
};
TR.invalidate = () => { TR.lastStill = null; if (!Ed.playing) TR.still(video.currentTime); };
TR.redraw = () => {
  const w = TR.stillState;
  if (!w || TR.active || TR.ending || Ed.playing || !TR.vB) return;
  if (video.readyState < 2 || TR.vB.readyState < 2) return;
  TR.draw(w.it, TR.params(w.it.tr), w.mainIsA ? video : TR.vB, w.mainIsA ? TR.vB : video, w.prog);
};
video.addEventListener("seeked", () => { if (!Ed.playing) TR.redraw(); });

/* Playing: called from frame() when no transition is running. Starts one when the playhead enters its window. */
TR.check = (t, rate) => {
  if (!TR.cat) return;
  const live = trLive();
  if (!live.length) return;
  const w = trWindowAt(t);
  if (w) return TR.begin(w, rate);
  // warm up the second video just before a transition starts
  const next = live.find((it) => { const st = it.s0.b - it.half * it.s0.speed; return t < st && t >= st - 0.8 * it.s0.speed; });
  if (next && TR.pre !== next.p) {
    TR.pre = next.p;
    const vB = trSecond();
    vB.pause();
    vB.currentTime = next.s1.a - next.half * next.s1.speed;
  }
};
TR.begin = (w, rate) => {
  const vB = trSecond();
  TR.pre = null;
  TR.active = { it: w.it, mainIsA: w.mainIsA };
  if (Math.abs(vB.currentTime - w.other) > 0.08) vB.currentTime = w.other;
  vB.playbackRate = (w.mainIsA ? w.it.s1.speed : w.it.s0.speed) * rate;
  vB.play().catch(() => {});
};
/* While a transition runs: returns the playhead's clip time. With mainIsA, the main video keeps playing the outgoing
   part past its end (into its spare footage) and the second video plays the incoming part. */
TR.tick = (tMain, rate) => {
  const { it, mainIsA } = TR.active, { s0, s1, half, d } = it, vB = TR.vB;
  let prog, logical, other;
  if (mainIsA) {
    const o = (tMain - s0.b) / s0.speed;
    prog = (o + half) / d; logical = o < 0 ? tMain : s1.a + o * s1.speed; other = s1.a + o * s1.speed;
  } else {
    const o = (tMain - s1.a) / s1.speed;
    prog = (o + half) / d; logical = tMain; other = s0.b + o * s0.speed;
  }
  if (prog >= 1 || prog < -0.02) { TR.finish(); return mainIsA ? Math.max(logical, s1.a) : logical; }
  if (Math.abs(vB.currentTime - other) > 0.2) vB.currentTime = other;
  const rm = (mainIsA ? s0.speed : s1.speed) * rate, rb = (mainIsA ? s1.speed : s0.speed) * rate;
  if (Math.abs(video.playbackRate - rm) > 0.001) video.playbackRate = rm;
  if (Math.abs(vB.playbackRate - rb) > 0.001) vB.playbackRate = rb;
  if (vB.paused) vB.play().catch(() => {});
  if (video.readyState >= 2 && vB.readyState >= 2) TR.draw(it, TR.params(it.tr), mainIsA ? video : vB, mainIsA ? vB : video, Math.max(0, prog));
  return logical;
};
TR.finish = () => {
  const a = TR.active;
  TR.active = null;
  if (a.mainIsA) {
    // The main video is still in the outgoing part's spare footage: move it to the incoming part. The canvas keeps
    // showing the second video (already the incoming part) until the main one gets there, so there's no hiccup.
    const it = a.it;
    TR.ending = { it };
    const done = () => { if (!TR.ending) return; TR.ending = null; TR.hide(); TR.vB.pause(); };
    video.addEventListener("seeked", done, { once: true });
    setTimeout(done, 1500);
    video.currentTime = TR.vB.currentTime + 0.04;
  } else { TR.hide(); TR.vB.pause(); }
};
TR.endingTick = () => {
  const { it } = TR.ending, vB = TR.vB;
  if (video.readyState >= 2 && vB.readyState >= 2) TR.draw(it, TR.params(it.tr), video, vB, 1);
  return vB.currentTime;
};
/* Pausing mid-transition: settle on the playhead's clip time. */
TR.stop = () => {
  let t = null;
  if (TR.active) {
    const { it, mainIsA } = TR.active;
    const o = (video.currentTime - (mainIsA ? it.s0.b : it.s1.a)) / (mainIsA ? it.s0.speed : it.s1.speed);
    t = mainIsA ? (o < 0 ? video.currentTime : it.s1.a + o * it.s1.speed) : video.currentTime;
  } else if (TR.ending) t = TR.vB.currentTime;
  TR.active = TR.ending = TR.pre = null;
  TR.previewUntil = null;
  TR.vB?.pause();
  TR.lastStill = null;
  return t;
};

/* ---------------------------------------------------------------- thumbnails: two distinct pictures through the shader */
function trSamples() {
  if (TR.samples) return TR.samples;
  const mk = (draw) => { const c = document.createElement("canvas"); c.width = 384; c.height = 216; draw(c.getContext("2d"), 384, 216); return c; };
  const A = mk((g, w, hh) => {  // dusk over hills
    const sky = g.createLinearGradient(0, 0, 0, hh); sky.addColorStop(0, "#14204e"); sky.addColorStop(0.55, "#c0566e"); sky.addColorStop(0.8, "#f4a259");
    g.fillStyle = sky; g.fillRect(0, 0, w, hh);
    g.fillStyle = "#ffe0a3"; g.beginPath(); g.arc(w * 0.7, hh * 0.6, 30, 0, Math.PI * 2); g.fill();
    g.fillStyle = "rgba(255,255,255,.8)"; for (let i = 0; i < 22; i++) g.fillRect((i * 97) % w, (i * 53) % (hh * 0.35), 2, 2);
    for (const [c, y0, amp, f] of [["#3a1f45", 0.72, 18, 0.018], ["#1c1030", 0.82, 14, 0.026]]) {
      g.fillStyle = c; g.beginPath(); g.moveTo(0, hh);
      for (let x = 0; x <= w; x += 6) g.lineTo(x, hh * y0 - Math.sin(x * f) * amp - Math.sin(x * f * 2.7) * amp * 0.4);
      g.lineTo(w, hh); g.fill();
    }
  });
  const B = mk((g, w, hh) => {  // a bright tiled city
    const bg = g.createLinearGradient(0, 0, w, hh); bg.addColorStop(0, "#0fb5c9"); bg.addColorStop(1, "#1d4ed8");
    g.fillStyle = bg; g.fillRect(0, 0, w, hh);
    const cols = ["#f8fafc", "#fde047", "#f472b6", "#a7f3d0"];
    for (let i = 0; i < 9; i++) { const bw = 30 + (i * 13) % 22, x = i * 44 - 6, top = hh * (0.25 + ((i * 37) % 30) / 100); g.fillStyle = "#0b1b3a"; g.fillRect(x, top, bw, hh - top);
      g.fillStyle = cols[i % 4]; for (let y = top + 8; y < hh - 8; y += 14) for (let xx = x + 5; xx < x + bw - 6; xx += 10) if ((xx * 7 + y * 3 + i) % 5) g.fillRect(xx, y, 5, 6); }
  });
  return (TR.samples = { A, B });
}
function trThumbGL() {
  if (TR.thumbG !== null && TR.thumbG !== undefined) return TR.thumbG;
  const c = document.createElement("canvas"); c.width = 192; c.height = 108;
  TR.thumbG = glCtx(c) || false;
  if (TR.thumbG) TR.thumbG.canvas = c;
  return TR.thumbG;
}
function trThumb(cv, id, params, prog) {
  const G = trThumbGL(), s = trSamples();
  if (!G) return;
  if (glDraw(G, id, params, s.A, s.B, prog, [384, 216], [0, 0, 1, 1], [0, 0, 1, 1], 192, 108)) cv.getContext("2d").drawImage(G.canvas, 0, 0);
}
const TR_POSTER = { dip: 0.3, flip: 0.34, shake: 0.52, impact: 0.47, whip: 0.42 };  // a telling still frame for each tile
function trTile(t, on, onPick) {
  const cv = h("canvas", { width: 192, height: 108, "aria-hidden": "true" });
  const params = TR.defaults(t.id);
  let raf = 0, t0 = 0;
  const still = () => trThumb(cv, t.id, params, TR_POSTER[t.id] ?? 0.45);
  const loop = (now) => { if (!t0) t0 = now; const span = 600 + t.duration.default * 1000 * 1.4, x = ((now - t0) % (span + 500)) / span; trThumb(cv, t.id, params, Math.min(1, x)); raf = requestAnimationFrame(loop); };
  setTimeout(still, 0);
  return h("button", { class: "tr-tile" + (on ? " on" : ""), "data-tr": t.id, "aria-label": `${t.name}: ${t.description}`, "data-tip": t.description,
    onmouseenter: () => { t0 = 0; cancelAnimationFrame(raf); raf = requestAnimationFrame(loop); },
    onmouseleave: () => { cancelAnimationFrame(raf); still(); }, onclick: () => onPick(t) },
  cv, h("span", {}, t.name, t.flashing ? h("i", { class: "flash", "data-tip": "Flashes: careful with light sensitivity" }, "Flash") : null));
}

/* ---------------------------------------------------------------- applying */
function cutPiece() {
  // the selected cut, or the one nearest the playhead
  const segs = keptSegs();
  if (segs.length < 2) return null;
  if (Ed.sel?.type === "cut" && segs.slice(0, -1).some((s) => s.p === Ed.sel.id)) return Ed.sel.id;
  const t = video.currentTime;
  let best = null, bd = Infinity;
  segs.slice(0, -1).forEach((s, k) => { const d = Math.min(Math.abs(t - s.b), Math.abs(t - segs[k + 1].a)); if (d < bd) { bd = d; best = s.p; } });
  return best;
}
function applyTransition(t) {
  const p = cutPiece();
  if (p == null) return toast("Make a cut first", "Split the clip (S) where you want the transition, or cut a part out.", { kind: "info" });
  const prev = Ed.pieces[p].tr;
  edit(() => { Ed.pieces[p].tr = { id: t.id, dur: prev?.id === t.id ? prev.dur : t.duration.default, params: prev?.id === t.id ? prev.params : {} }; Ed.sel = { type: "cut", id: p }; Ed.multi = []; });
  TR.recent = [t.id, ...TR.recent.filter((x) => x !== t.id)].slice(0, 6);
  try { localStorage.setItem("waver.trRecent", JSON.stringify(TR.recent)); } catch { /* private mode */ }
  renderInspector("trans");
  $("#insp").scrollTop = 0;  // show the new transition's settings
  TR.invalidate();
}
function previewCut(p) {
  const it = trPlan().find((x) => x.p === p && !x.none);
  if (!it) return;
  seek(Math.max(it.s0.a, it.s0.b - (it.half + 0.6) * it.s0.speed));
  TR.previewUntil = it.s1.a + (it.half + 0.5) * it.s1.speed;
  play();
}

/* ---------------------------------------------------------------- the Transitions panel */
function renderTransitionsPanel(field, seg) {
  if (!TR.cat) { TR.load().then(() => { if (Ed.tab === "trans") renderInspector(); renderTL(); }); return [h("div", { class: "hint" }, "Loading transitions…")]; }
  if (!TR.cat.transitions.length) return [h("div", { class: "hint" }, "Transitions couldn't be loaded.")];
  const parts = [];
  const segs = keptSegs();
  const p = Ed.sel?.type === "cut" ? Ed.sel.id : null;
  const piece = p != null ? Ed.pieces[p] : null;
  if (segs.length < 2) parts.push(h("div", { class: "hint" }, "Split the clip (S) or cut a part out to make a cut, then pick a transition for it."));
  else if (piece) {
    const k = segs.findIndex((s) => s.p === p), tr = piece.tr, def = tr && TR.byId[tr.id];
    const it = trPlan().find((x) => x.p === p);
    parts.push(h("div", { class: "tr-head" }, h("b", {}, def ? def.name : "No transition"), h("span", { class: "hint" }, `Cut at ${fmt(segs[k]?.b ?? 0)}`)));
    if (def) {
      const params = TR.params(tr);
      const setP = (key, val, live) => { tr.params = { ...(tr.params || {}), [key]: val }; if (live) TR.invalidate(); };
      const ctl = (prm) => {
        if (prm.kind === "range") {
          let before; const lab = h("span", {}, fmtP(params[prm.id], prm));
          return field(h("span", {}, prm.name, " ", lab), h("input", { type: "range", min: prm.min, max: prm.max, step: prm.step, value: params[prm.id], "aria-label": prm.name,
            onpointerdown: () => (before = Ed.snapshot()), oninput: (e) => { setP(prm.id, +e.target.value, true); lab.textContent = fmtP(+e.target.value, prm); },
            onchange: () => edit(null, { before: before || Ed.snapshot() }) }));
        }
        if (prm.kind === "enum") return field(prm.name, h("div", { class: "seg" }, prm.options.map(([, label], i) => h("button", { class: +params[prm.id] === i ? "on" : "", onclick: () => { edit(() => setP(prm.id, i)); renderInspector(); TR.invalidate(); } }, label))));
        return field(prm.name, h("input", { type: "color", value: params[prm.id], "aria-label": prm.name, onchange: (e) => { edit(() => setP(prm.id, e.target.value)); TR.invalidate(); } }));
      };
      let before;
      const durLab = h("span", {}, `${(tr.dur || def.duration.default).toFixed(2)}s`);
      parts.push(field(h("span", {}, "Duration ", durLab), h("input", { type: "range", min: def.duration.min, max: def.duration.max, step: 0.05, value: tr.dur || def.duration.default, "aria-label": "Duration",
        onpointerdown: () => (before = Ed.snapshot()), oninput: (e) => { tr.dur = +e.target.value; durLab.textContent = `${tr.dur.toFixed(2)}s`; renderTL(); TR.invalidate(); },
        onchange: () => { edit(null, { before: before || Ed.snapshot() }); renderInspector(); } })));
      if (it?.none) parts.push(h("div", { class: "hint warn" }, "There isn't enough footage around this cut for a transition, so it stays a hard cut. Make the parts on either side longer."));
      else if (it && it.wanted - it.d > 0.02) parts.push(h("div", { class: "hint" }, `Plays for ${it.d.toFixed(2)}s here: there's no more footage beyond the cut or the parts are short.`));
      if (def.eased) parts.push(field("Easing", h("div", { class: "seg" }, TR.eases.map(([, label], i) => h("button", { class: +params.ease === i ? "on" : "", onclick: () => { edit(() => setP("ease", i)); renderInspector(); TR.invalidate(); } }, label)))));
      def.params.filter((x) => x.simple).forEach((x) => parts.push(ctl(x)));
      const adv = def.params.filter((x) => !x.simple);
      if (adv.length) parts.push(h("details", { class: "tr-more", open: TR.moreOpen || undefined, ontoggle: (e) => (TR.moreOpen = e.target.open) }, h("summary", {}, "More settings"), h("div", { class: "tr-more-body" }, adv.map(ctl))));
      if (def.flashing) parts.push(h("div", { class: "hint" }, "This one flashes. Turn Flash down if your viewers might be sensitive to it."));
      parts.push(h("div", { class: "split-2" },
        h("button", { class: "btn small", onclick: () => previewCut(p), disabled: !it || it.none }, ic("play"), "Preview"),
        h("button", { class: "btn small", onclick: () => { edit(() => segs.slice(0, -1).forEach((s) => (Ed.pieces[s.p].tr = JSON.parse(JSON.stringify(tr))))); toast(`${def.name} on all ${segs.length - 1} cuts`, null, { kind: "info", ms: 1800 }); TR.invalidate(); } }, "Use on every cut")),
        h("div", { class: "split-2" },
          h("button", { class: "btn small ghost", onclick: () => { edit(() => { tr.params = {}; tr.dur = def.duration.default; }); renderInspector(); TR.invalidate(); } }, "Reset"),
          h("button", { class: "btn small danger", onclick: () => { edit(() => { piece.tr = null; }); renderInspector(); TR.invalidate(); } }, "Remove")));
    } else parts.push(h("div", { class: "hint" }, "Pick a transition below for this cut."));
  } else parts.push(h("div", { class: "hint" }, "Click a cut on the timeline (the round button between parts), then pick a transition. Or pick one now for the cut nearest the playhead."));

  const current = piece?.tr?.id;
  const q = TR.query.trim().toLowerCase();
  const match = (t) => !q || [t.name, t.family, t.description, ...(t.tags || [])].join(" ").toLowerCase().includes(q);
  parts.push(h("input", { type: "search", class: "tr-search", placeholder: "Search transitions", value: TR.query, "aria-label": "Search transitions",
    oninput: (e) => { TR.query = e.target.value; const pos = e.target.selectionStart; renderInspector(); const s = $(".tr-search"); if (s) { s.focus(); s.setSelectionRange(pos, pos); } } }));
  const recent = !q && TR.recent.map((id) => TR.byId[id]).filter(Boolean);
  if (recent && recent.length) parts.push(h("div", { class: "tr-fam" }, "Recent"), h("div", { class: "tr-grid" }, recent.map((t) => trTile(t, t.id === current, applyTransition))));
  let any = false;
  for (const fam of TR.families) {
    const list = TR.cat.transitions.filter((t) => t.family === fam && match(t));
    if (!list.length) continue;
    any = true;
    parts.push(h("div", { class: "tr-fam" }, fam), h("div", { class: "tr-grid" }, list.map((t) => trTile(t, t.id === current, applyTransition))));
  }
  if (!any) parts.push(h("div", { class: "hint" }, `No transitions match "${TR.query}".`));
  return parts;
}
function fmtP(v, prm) {
  if (prm.unit === "°") return `${Math.round(v)}°`;
  if (prm.step >= 1) return String(Math.round(v));
  if (prm.max <= 1 && prm.min >= 0 && prm.step >= 0.01) return `${Math.round(v * 100)}%`;
  return (+v).toFixed(prm.step < 0.01 ? 3 : 2);
}

/* ---------------------------------------------------------------- timeline: a button on each cut */
function trTimeline() {
  if (!TR.cat) return [];
  const segs = keptSegs(), plan = trPlan(), els = [];
  segs.slice(0, -1).forEach((s, k) => {
    const it = plan.find((x) => x.k === k), tr = s.tr && TR.byId[s.tr.id] ? s.tr : null;
    const sel = Ed.sel?.type === "cut" && Ed.sel.id === s.p;
    if (it && !it.none) {
      const l = xOf(s.b - it.half * s.speed), r = xOf(segs[k + 1].a + it.half * segs[k + 1].speed);
      els.push(h("div", { class: "tr-ind" + (sel ? " sel" : ""), "data-tr": s.p, style: { left: l + "px", width: Math.max(10, r - l) + "px" },
        "data-tip": `${TR.byId[tr.id].name}, ${it.d.toFixed(2)}s — drag an edge to change the length` },
        h("span", { class: "tr-grip l", "data-tr-handle": s.p }), xOf(s.b) - l > 30 ? h("span", { class: "tr-len" }, `${it.d.toFixed(1)}s`) : null, h("span", { class: "tr-grip r", "data-tr-handle": s.p })));
    }
    els.push(h("button", { class: "cut-chip" + (tr ? " on" : "") + (it?.none ? " none" : "") + (sel ? " sel" : ""), style: { left: xOf(s.b) + "px" }, "data-cut": s.p,
      "data-tip": tr ? `${TR.byId[tr.id].name}${it?.none ? " (no room here)" : `, ${it.d.toFixed(2)}s`}` : "Add a transition", "aria-label": tr ? `Transition: ${TR.byId[tr.id].name}` : "Add a transition",
      html: tr ? '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M4 5l8 7-8 7zM20 5l-8 7 8 7z"/></svg>' : icon("plus") }));
  });
  return els;
}
/* Drag a transition's edge to change how long it runs (symmetric around the cut). Returns the new length typed back. */
function dragTransition(e, p) {
  const tr = Ed.pieces[p]?.tr;
  if (!tr || !TR.byId[tr.id]) return;
  const seg = keptSegs().find((s) => s.p === p);
  if (!seg) return;
  const before = Ed.snapshot(), def = TR.byId[tr.id], cx = xOf(seg.b), max = Math.min(def.duration.max, 4);
  Ed.sel = { type: "cut", id: p }; Ed.multi = []; renderTL(); updateTools();
  drag(e, (ev) => {
    const d = Math.abs(tOf(canvasX(ev)) - seg.b) * 2;  // distance from the cut, both sides
    tr.dur = clamp(+(Math.round(d * 20) / 20).toFixed(2), def.duration.min, max);
    TR.invalidate(); renderTL();
    if (Ed.tab === "trans") renderInspector();
  }, (_, moved) => { if (moved) edit(null, { before }); });
}
