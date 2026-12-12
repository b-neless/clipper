"use strict";
/* Waver export dialog: Export opens this; nothing renders until its Export button is pressed. Settings for the video,
   a separate audio file and a GIF, the range, where it's saved, presets; then progress and a finished screen that shows
   what the file really is (read back with FFprobe). */

const XD = { st: null, jobs: [], view: "settings", check: null, checkT: 0, from: 0, to: 0 };
const XD_QUALITY = [["low", "Smaller file"], ["medium", "Balanced"], ["high", "Recommended"], ["max", "Highest"], ["custom", "Custom bitrate"]];
const XD_MBPS = { low: 6, medium: 12, high: 20, max: 40 };
const XD_CODEC = { h264: "H.264", hevc: "HEVC (H.265)", av1: "AV1", vp9: "VP9", prores: "ProRes 422 HQ" };
const XD_FORMAT = { mp4: "MP4", mov: "MOV", mkv: "MKV", webm: "WebM", gif: "GIF" };
const XD_AUDIO = { mp3: "MP3", m4a: "M4A (AAC)", wav: "WAV", flac: "FLAC" };

function xdOptions() {
  const x = S.state?.ffmpeg?.export;
  if (x && x.video) return x;
  const f = S.state?.ffmpeg?.formats || {};
  return { video: { mp4: ["h264", "hevc"], ...(f.webm !== false ? { webm: ["vp9"] } : {}), gif: [] }, audio: ["m4a", "wav", ...(f.mp3 !== false ? ["mp3"] : [])], gpu: [] };
}

/* The pixel size the export will have (the same sums as the export's _geometry). */
function xdDims(e) {
  let w = Ed.a?.width || 1920, h = Ed.a?.height || 1080;
  const th = /^\d+$/.test(String(e.resolution)) ? +e.resolution : null, ev = (v) => Math.floor(v / 2) * 2, rd = (v) => Math.round(v / 2) * 2;
  const shape = frameShape();
  if (shape) {
    const [rw, rh] = shape;
    let cw, ch;
    if (e.fit === "fit") [cw, ch] = w * rh > h * rw ? [ev(w), rd(w * rh / rw)] : [rd(h * rw / rh), ev(h)];
    else [cw, ch] = w * rh > h * rw ? [ev(Math.floor(h * rw / rh)), ev(h)] : [ev(w), ev(Math.floor(w * rh / rw))];
    if (e.aspect === "custom") return [ev(rw), ev(rh)];
    if (th) {
      const short = ev(Math.min(th, Math.min(cw, ch)));
      if (short === Math.min(cw, ch)) return [cw, ch];
      return cw <= ch ? [short, rd(short * ch / cw)] : [rd(short * cw / ch), short];
    }
    return [cw, ch];
  }
  if (th && th < h) return [ev(Math.floor(w * th / h)), th];
  return [w, h];
}
const xdShort = (e) => { const [w, h] = xdDims({ ...e, resolution: "source" }); return Math.min(w, h); };
const xdFps = (e) => (/^\d+$/.test(String(e.fps)) ? +e.fps : Math.round(Ed.a?.fps || 60));
function xdVideoKbps(e) {
  const [w, h] = xdDims(e);
  if (e.quality === "custom") return Math.round(clamp(+e.mbps || 20, 0.5, 200) * 1000);
  return Math.round((XD_MBPS[e.quality] || 20) * clamp((w * h) / (1920 * 1080), 0.4, 4) * 10) * 100;
}
const xdAudioKbps = (e, fmt, target) => (fmt === "wav" ? (e.audio_rate === "44100" ? 44.1 : 48) * 16 * (e.channels === "mono" ? 1 : 2) : [96, 128, 160, 192, 256, 320].includes(+e.audio_kbps) ? +e.audio_kbps : fmt === "webm" ? 128 : target ? 128 : 192);

/* The edit's parts, limited to the chosen range. */
function xdSegs(st) {
  let segs = keptSegs().map((s) => ({ ...s }));
  let spans = null;
  if (st.range === "parts") spans = selection().filter((x) => x.type === "piece").map((x) => [Ed.pieces[x.i].a, Ed.pieces[x.i].b]);
  else if (st.range === "custom") spans = [[Math.min(XD.from, XD.to), Math.max(XD.from, XD.to)]];
  if (!spans) return segs;
  const out = [];
  segs.forEach((s) => spans.forEach(([a, b]) => { const x = Math.max(s.a, a), y = Math.min(s.b, b); if (y - x > 0.04) out.push({ ...s, a: x, b: y, tr: y < s.b - 0.001 ? null : s.tr }); }));
  return out.sort((p, q) => p.a - q.a);
}
const xdLength = (segs) => segs.reduce((s, x) => s + (x.b - x.a) / x.speed, 0);

function xdOutputs(st) {
  const out = [];
  const e = st.exp, segs = xdSegs(st), dur = xdLength(segs);
  if (st.video) {
    const fmt = e.format, target = +e.target_mb || 0;
    let est = null, label;
    if (fmt === "gif") label = "Size depends on the picture";
    else if (e.codec === "prores") { const [w, h] = xdDims(e); est = (3.54 * w * h * xdFps(e) / 1000 + xdAudioKbps(e, "wav")) * dur; }
    else if (target) label = `Up to ${target} MB`;
    else est = (xdVideoKbps(e) + (e.audio === "none" ? 0 : xdAudioKbps(e, fmt, target) * (e.audio === "separate" ? Math.max(1, Ed.tracks.length) : 1))) * dur;
    out.push({ kind: "video", exp: { ...e }, est, label, title: st.name });
  }
  if (st.audioFile) {
    const fmt = st.audioFmt;
    const kb = fmt === "flac" ? null : xdAudioKbps(st.aud, fmt);
    out.push({ kind: "audio", exp: { ...e, ...st.aud, format: fmt, target_mb: 0 }, est: kb ? kb * dur : null, label: kb ? null : "Size depends on the sound", title: st.name });
  }
  if (st.gif) out.push({ kind: "gif", exp: { ...e, format: "gif", target_mb: 0 }, est: null, label: "Size depends on the picture", title: `${st.name} (GIF)` });
  out.forEach((o) => { if (o.est != null) o.mb = o.est * 1000 / 8 / 1048576; });
  return { out, segs, dur };
}

function xdProject(st, o, segs) {
  const caps = Ed.captions || [];
  const burn = o.kind === "video" && caps.length && st.capBurn !== false;
  const texts = burn ? [...Ed.texts, ...caps.map(capText)] : Ed.texts;
  return { clip_id: Ed.id, segments: segs, tracks: Ed.tracks.map((t) => ({ index: t.index, volume: t.volume, muted: t.muted, mutes: t.mutes, vk: t.vk })),
    texts, overlays: Ed.overlays, sfx: Ed.sfx, effects: Ed.effects, captions: caps, track_names: Ed.tracks.map((t) => t.name),
    estimate_mb: o.mb || 0, export: { ...o.exp, folder: st.folder || "", title: o.title.trim() || `${Ed.a.title} edit`,
      caption_file: o.kind === "video" && caps.length ? st.capFile || "" : "" } };
}

/* ---------------------------------------------------------------- opening */
function openExportDialog(preset) {
  if (!Ed.a) return;
  if (!keptSegs().length) return toast("Everything is cut", "Restore a part before exporting.", { kind: "error" });
  pause();
  const opts = xdOptions(), e = { ...Ed.exp };
  if (!opts.video[e.format] && e.format !== "mp3") e.format = "mp4";
  const audioOnly = ["mp3", "m4a", "wav", "flac"].includes(e.format);
  XD.st = { exp: audioOnly ? { ...e, format: "mp4" } : e, name: Ed.saveAs || `${Ed.a.title} edit`, folder: e.folder ?? (ui().export_folder || ""),
    video: !audioOnly, audioFile: audioOnly, gif: false, audioFmt: audioOnly ? e.format : opts.audio.includes("mp3") ? "mp3" : "m4a",
    aud: { audio_kbps: 192, audio_rate: "48000", channels: "stereo" }, capBurn: true, capFile: "srt", range: selection().some((x) => x.type === "piece") && selection().length > 1 ? "parts" : "all", preset: "custom" };
  { const ks = keptSegs(); XD.from = ks.length ? Math.min(...ks.map((s) => s.a)) : Ed.inT; XD.to = ks.length ? Math.max(...ks.map((s) => s.b)) : Ed.outT; }   // the clip's overall extent (each clip carries its own trims)
  if (preset) xdApplyPreset(preset, true);
  xdFixCodec();
  XD.view = "settings"; XD.jobs = [];
  modal(null, null, h("div", { class: "xd", id: "xd" }), null, { cls: "xd-modal", sticky: true });
  xdRender();
  xdCheckSoon();
}
function xdFixCodec() {
  const e = XD.st.exp, cs = xdOptions().video[e.format] || [];
  if (cs.length && !cs.includes(e.codec)) e.codec = cs[0];
  if (e.codec === "prores") e.target_mb = 0;
}

/* ---------------------------------------------------------------- presets */
function xdBuiltins() {
  const lim = S.state.settings.discord_limit_mb, v = xdOptions().video;
  return [
    ["discord", "Discord", { format: "mp4", codec: "h264", target_mb: lim, audio: "mix", resolution: xdShort(XD.st.exp) > 1080 ? "1080" : "source", quality: "high" }],
    ["youtube", "YouTube", { format: "mp4", codec: "h264", target_mb: 0, audio: "mix", resolution: "source", fps: "source", quality: "max" }],
    ["small", "Small file", { format: "mp4", codec: "h264", target_mb: 0, audio: "mix", resolution: xdShort(XD.st.exp) > 720 ? "720" : "source", quality: "low" }],
    ...(v.mov?.includes("prores") ? [["prores", "For editing (ProRes)", { format: "mov", codec: "prores", target_mb: 0, audio: "separate", resolution: "source", fps: "source" }]] : []),
  ];
}
const XD_KEYS = ["format", "codec", "resolution", "fps", "quality", "mbps", "target_mb", "audio", "hw"];
function xdApplyPreset(id, quiet) {
  const b = xdBuiltins().find((x) => x[0] === id), u = (ui().export_presets || []).find((x) => x.name === id);
  const v = b ? b[2] : u?.exp;
  if (!v) return;
  Object.assign(XD.st.exp, v);
  if (u?.audio) Object.assign(XD.st.aud, u.audio);
  XD.st.video = true; XD.st.preset = id;
  xdFixCodec();
  if (!quiet) { xdRender(); xdCheckSoon(); }
}
async function xdSavePreset() {
  const name = (await promptBox("Save export preset", "", "Save", "Saves the format, codec, size, frame rate, quality and sound settings."))?.trim();
  if (!name) return;
  const exp = Object.fromEntries(XD_KEYS.filter((k) => XD.st.exp[k] !== undefined).map((k) => [k, XD.st.exp[k]]));
  const list = (ui().export_presets || []).filter((x) => x.name !== name).concat([{ name, exp, audio: { ...XD.st.aud } }]);
  if (await saveSettings({ ui: { export_presets: list } })) { XD.st.preset = name; toast(`Saved preset ${name}`); xdRender(); }
}
async function xdDeletePreset(name) {
  await saveSettings({ ui: { export_presets: (ui().export_presets || []).filter((x) => x.name !== name) } });
  XD.st.preset = "custom"; xdRender();
}

/* ---------------------------------------------------------------- the check (where it goes, what's in the way) */
function xdCheckSoon() { clearTimeout(XD.checkT); XD.checkT = setTimeout(xdCheck, 220); }
async function xdCheck() {
  const st = XD.st;
  if (!st || XD.view !== "settings") return;
  const { out, segs } = xdOutputs(st);
  if (!out.length || !segs.length) { XD.check = null; return xdRenderFoot(); }
  try { XD.check = await api("export_check", { project: xdProject(st, out[0], segs) }); } catch (e) { XD.check = { problems: [String(e.message || e)], warnings: [] }; }
  xdRenderFoot();
}

/* ---------------------------------------------------------------- drawing */
const xdSel = (value, options, onpick, label) => { const s = h("select", { "aria-label": label, onchange: (ev) => onpick(ev.target.value) }, options.map(([v, l]) => h("option", { value: v }, l))); s.value = String(value); return s; };
const xdRow = (label, ...ctl) => h("div", { class: "xd-row" }, h("label", {}, label), h("div", { class: "xd-ctl" }, ctl));
const xdSection = (title, on, toggle, ...body) => h("section", { class: "xd-sec" + (on ? "" : " off") },
  h("header", {}, h("b", {}, title), toggle ? h("label", { class: "switch" }, h("input", { type: "checkbox", checked: on, "aria-label": title, onchange: (ev) => toggle(ev.target.checked) }), h("span")) : null),
  on ? body : null);
const xdSet = (fn) => { fn(); XD.st.preset = "custom"; xdFixCodec(); xdRender(); xdCheckSoon(); };
const fmtMB = (mb) => (mb >= 1024 ? `${(mb / 1024).toFixed(2)} GB` : mb >= 10 ? `${Math.round(mb)} MB` : `${mb.toFixed(1)} MB`);
const parseTime = (s) => { const p = String(s).trim().split(":").map(Number); if (p.some((x) => isNaN(x))) return null; return p.length === 2 ? p[0] * 60 + p[1] : p.length === 3 ? p[0] * 3600 + p[1] * 60 + p[2] : p[0]; };

function xdRender() {
  const box = $("#xd");
  if (!box) return;
  if (XD.view !== "settings") return xdRenderProgress();
  const st = XD.st, e = st.exp, opts = xdOptions();
  const { out, segs, dur } = xdOutputs(st);
  const [w, h_] = xdDims(e), short = xdShort(e), srcFps = Ed.a.fps || 60;
  const codecs = opts.video[e.format] || [];
  const user = ui().export_presets || [];
  const resOpts = [["source", `Same as clip (${short}p)`], ...[2160, 1440, 1080, 720, 480].filter((r) => r < short).map((r) => [String(r), `${r}p`]), ["custom", "Custom"]];
  const resVal = e.resolution === "source" || resOpts.some(([v]) => v === String(e.resolution)) ? String(e.resolution) : "custom";
  const fpsOpts = [["source", `Same as clip (${Math.round(srcFps)})`], ...[24, 25, 30, 50, 60, 120].filter((f) => f <= srcFps + 0.5).map((f) => [String(f), `${f} fps`])];
  const nParts = selection().filter((x) => x.type === "piece").length;
  const folderLabel = st.folder ? st.folder : "Next to the clip, in your Waver library";
  const prev = h("canvas", { class: "xd-cover", width: 320, height: Math.max(60, Math.round(320 * h_ / w)) });
  xdDrawCover(prev, e);

  const videoSec = xdSection("Video", st.video, (v) => xdSet(() => (st.video = v)),
    xdRow("Format", xdSel(e.format, Object.keys(opts.video).map((k) => [k, XD_FORMAT[k] || k.toUpperCase()]), (v) => xdSet(() => (e.format = v)), "Format"),
      codecs.length ? xdSel(e.codec, codecs.map((c) => [c, XD_CODEC[c] || c]), (v) => xdSet(() => (e.codec = v)), "Codec") : null),
    xdRow("Resolution", xdSel(resVal, resOpts, (v) => xdSet(() => (e.resolution = v === "custom" ? String(Math.min(short, 900)) : v)), "Resolution"),
      resVal === "custom" ? h("input", { type: "number", class: "xd-num", min: 144, max: short, step: 2, value: e.resolution, "aria-label": "Height in pixels", onchange: (ev) => xdSet(() => (e.resolution = String(clamp(Math.round(+ev.target.value / 2) * 2 || 720, 144, short)))) }) : null,
      h("span", { class: "xd-dim num" }, `${w} × ${h_}`)),
    e.format !== "gif" ? xdRow("Frame rate", xdSel(e.fps || "source", fpsOpts, (v) => xdSet(() => (e.fps = v)), "Frame rate")) : null,
    e.format !== "gif" && e.codec !== "prores" ? xdRow("Quality", xdSel(e.quality || "high", XD_QUALITY, (v) => xdSet(() => { e.quality = v; if (v === "custom" && !e.mbps) e.mbps = Math.round(xdVideoKbps({ ...e, quality: "high" }) / 100) / 10; }), "Quality"),
      e.quality === "custom" ? [h("input", { type: "number", class: "xd-num", min: 0.5, max: 200, step: 0.5, value: e.mbps, "aria-label": "Bitrate in Mbps", onchange: (ev) => xdSet(() => (e.mbps = clamp(+ev.target.value || 20, 0.5, 200))) }), h("span", { class: "hint" }, "Mbps")]
        : h("span", { class: "hint num" }, +e.target_mb ? "set by the size limit" : `${(xdVideoKbps(e) / 1000).toFixed(1)} Mbps`)) : null,
    e.format !== "gif" && e.codec !== "prores" ? xdRow("Fit under", xdSel(String(+e.target_mb || 0), [["0", "No limit"], ...[...new Set([S.state.settings.discord_limit_mb, 25, 50, 100])].map((m) => [String(m), `${m} MB`])], (v) => xdSet(() => (e.target_mb = +v)), "Size limit")) : null,
    e.format !== "gif" ? xdRow("Sound", xdSel(e.audio || "mix", [["mix", "Mixed into one track"], ["separate", "Each track separate"], ["none", "No sound"]], (v) => xdSet(() => (e.audio = v)), "Sound in the video")) : null,
    opts.gpu?.length && ["h264", "hevc", "av1"].includes(e.codec) && e.format !== "gif" ? xdRow("Graphics card", h("label", { class: "switch" }, h("input", { type: "checkbox", checked: e.hw !== false, "aria-label": "Encode on the graphics card", onchange: (ev) => xdSet(() => (e.hw = ev.target.checked)) }), h("span")), h("span", { class: "hint" }, "Faster. Off uses the processor.")) : null,
    e.format !== "gif" && e.codec !== "prores" ? h("p", { class: "xd-note" }, "Resolution is how many pixels each frame has. Bitrate is how much data each second gets: more keeps detail in fast motion. Neither can add detail the clip didn't have.") : null);

  const audioSec = xdSection("Audio file", st.audioFile, (v) => xdSet(() => (st.audioFile = v)),
    xdRow("Format", xdSel(st.audioFmt, opts.audio.map((k) => [k, XD_AUDIO[k] || k]), (v) => xdSet(() => (st.audioFmt = v)), "Audio format"),
      ["mp3", "m4a"].includes(st.audioFmt) ? xdSel(String(st.aud.audio_kbps), [128, 192, 256, 320].map((k) => [String(k), `${k} kbps`]), (v) => xdSet(() => (st.aud.audio_kbps = +v)), "Audio bitrate") : null),
    xdRow("Sample rate", xdSel(st.aud.audio_rate, [["48000", "48 kHz"], ["44100", "44.1 kHz"]], (v) => xdSet(() => (st.aud.audio_rate = v)), "Sample rate"),
      xdSel(st.aud.channels, [["stereo", "Stereo"], ["mono", "Mono"]], (v) => xdSet(() => (st.aud.channels = v)), "Channels")),
    h("p", { class: "xd-note" }, "Saved as its own file, with every unmuted track mixed together."));

  const gifSec = xdSection("GIF", st.gif, (v) => xdSet(() => (st.gif = v)), h("p", { class: "xd-note" }, "Up to 24 fps, no sound. Best for a few seconds."));
  const caps = Ed.captions || [];
  const capSec = caps.length ? xdSection("Captions", true, null,
    xdRow("Burn in", h("label", { class: "switch" }, h("input", { type: "checkbox", checked: st.capBurn !== false, "aria-label": "Burn captions into the video", onchange: (ev) => xdSet(() => (st.capBurn = ev.target.checked)) }), h("span")), h("span", { class: "hint" }, `${caps.length} caption${caps.length > 1 ? "s" : ""} drawn on the video`)),
    xdRow("Caption file", xdSel(st.capFile || "", [["", "None"], ["srt", "SRT (.srt)"], ["vtt", "WebVTT (.vtt)"], ["both", "SRT and VTT"]], (v) => xdSet(() => (st.capFile = v)), "Caption file")),
    st.capFile ? h("p", { class: "xd-note" }, "Saved next to the video, with times matched to the cut edit.") : null) : null;

  const rangeSec = xdSection("Range", true, null,
    h("div", { class: "seg xd-range" }, [["all", "Whole edit"], ["parts", `Selected parts${nParts ? ` (${nParts})` : ""}`], ["custom", "From and to"]].map(([v, l]) =>
      h("button", { class: st.range === v ? "on" : "", disabled: v === "parts" && !nParts, onclick: () => xdSet(() => (st.range = v)) }, l))),
    st.range === "custom" ? xdRow("From", h("input", { type: "text", class: "xd-time num", value: fmt(XD.from), "aria-label": "Start", onchange: (ev) => { const t = parseTime(ev.target.value); if (t != null) XD.from = clamp(t, 0, Ed.D); xdRender(); xdCheckSoon(); } }),
      h("button", { class: "btn small ghost", onclick: () => { XD.from = video.currentTime; xdRender(); } }, "Playhead"), h("span", { class: "hint" }, "to"),
      h("input", { type: "text", class: "xd-time num", value: fmt(XD.to), "aria-label": "End", onchange: (ev) => { const t = parseTime(ev.target.value); if (t != null) XD.to = clamp(t, 0, Ed.D); xdRender(); xdCheckSoon(); } }),
      h("button", { class: "btn small ghost", onclick: () => { XD.to = video.currentTime; xdRender(); } }, "Playhead")) : null);

  const presetSel = xdSel(st.preset, [["custom", "Custom"], ...xdBuiltins().map(([id, l]) => [id, l]), ...user.map((p) => [p.name, p.name])], (v) => (v === "custom" ? null : xdApplyPreset(v)), "Preset");
  const total = out.reduce((s, o) => s + (o.mb || 0), 0), exact = out.every((o) => o.mb != null);

  put(box,
    h("header", { class: "xd-head" }, h("h3", {}, "Export"), h("button", { class: "icon-btn", "aria-label": "Close", html: icon("x"), onclick: closeLayer })),
    h("div", { class: "xd-body" },
      h("aside", { class: "xd-side" }, prev,
        h("dl", { class: "xd-facts" },
          h("dt", {}, "Length"), h("dd", { class: "num" }, fmtDur(dur)),
          st.video ? [h("dt", {}, "Size"), h("dd", { class: "num" }, `${w} × ${h_}${e.format !== "gif" ? `, ${xdFps(e)} fps` : ""}`)] : null,
          h("dt", {}, out.length > 1 ? "Files" : "File"), h("dd", {}, out.length ? out.map((o) => o.kind === "video" ? (XD_FORMAT[e.format] || e.format) : o.kind === "audio" ? XD_AUDIO[st.audioFmt] : "GIF").join(", ") : "None"),
          h("dt", {}, "Estimated size"), h("dd", { class: "num" }, !out.length ? "-" : out.length === 1 && out[0].label ? out[0].label : `${exact ? "About " : "At least "}${fmtMB(total)}`))),
      h("div", { class: "xd-main" },
        xdRow("Name", h("input", { type: "text", class: "xd-name", value: st.name, "aria-label": "File name", oninput: (ev) => { st.name = ev.target.value; xdCheckSoon(); } })),
        xdRow("Save to", h("span", { class: "xd-path", "data-tip": folderLabel }, folderLabel),
          h("button", { class: "btn small", onclick: async () => { const p = await api("pick_folder").catch(errorToast); if (p) { st.folder = p; saveSettings({ ui: { export_folder: p } }, true); xdRender(); xdCheckSoon(); } } }, "Browse"),
          st.folder ? h("button", { class: "btn small ghost", onclick: () => { st.folder = ""; saveSettings({ ui: { export_folder: "" } }, true); xdRender(); xdCheckSoon(); } }, "Library") : null),
        xdRow("Preset", presetSel, h("button", { class: "btn small ghost", onclick: xdSavePreset }, "Save preset"),
          user.some((p) => p.name === st.preset) ? h("button", { class: "btn small ghost", onclick: () => xdDeletePreset(st.preset) }, "Delete") : null),
        videoSec, audioSec, gifSec, capSec, rangeSec)),
    h("footer", { class: "xd-foot", id: "xd-foot" }));
  xdRenderFoot();
}

function xdRenderFoot() {
  const foot = $("#xd-foot");
  if (!foot || !XD.st) return;
  const { out, segs } = xdOutputs(XD.st), c = XD.check || {};
  const problems = [...(c.problems || [])];
  if (!out.length) problems.unshift("Turn on at least one of Video, Audio file or GIF.");
  if (!segs.length) problems.unshift("Nothing is inside that range.");
  const name = c.path ? c.path.split(/[\\/]/).pop() : "";
  put(foot,
    h("div", { class: "xd-msg" },
      problems.length ? h("span", { class: "bad" }, problems[0]) :
        c.renamed ? h("span", { class: "warn" }, `A file with that name is already there, so this saves as ${name}`) :
          (c.warnings || []).length ? h("span", { class: "warn" }, c.warnings[0]) : name ? h("span", { class: "hint" }, `Saves as ${name}`) : null),
    h("button", { class: "btn ghost", onclick: closeLayer }, "Cancel"),
    h("button", { class: "btn primary", id: "xd-go", disabled: !!problems.length, onclick: xdStart }, ic("export"), "Export"));
}

function xdDrawCover(cv, e) {
  try {
    const g = cv.getContext("2d"), vw = video.videoWidth, vh = video.videoHeight;
    g.fillStyle = "#000"; g.fillRect(0, 0, cv.width, cv.height);
    if (!vw) return;
    const shape = frameShape();
    if (!shape || e.fit === "fit") {
      const k = Math.min(cv.width / vw, cv.height / vh), dw = vw * k, dh = vh * k;
      g.drawImage(video, (cv.width - dw) / 2, (cv.height - dh) / 2, dw, dh);
    } else {
      const r = shape[0] / shape[1];
      let sw = vw, sh = vh;
      if (vw / vh > r) sw = vh * r; else sh = vw / r;
      g.drawImage(video, (vw - sw) * (e.crop_x ?? 0.5), (vh - sh) * (e.crop_y ?? 0.5), sw, sh, 0, 0, cv.width, cv.height);
    }
  } catch {}
}

/* ---------------------------------------------------------------- starting, progress, done */
async function xdStart() {
  const st = XD.st, { out, segs } = xdOutputs(st);
  if (!out.length || !segs.length) return;
  $("#xd-go").disabled = true;
  try {
    const first = await api("export_check", { project: xdProject(st, out[0], segs) });
    if (first.problems?.length) { XD.check = first; return xdRenderFoot(); }
  } catch (e) { errorToast(e); $("#xd-go").disabled = false; return; }
  Ed.saveAs = st.name;
  Ed.exp = { ...Ed.exp, ...Object.fromEntries(XD_KEYS.map((k) => [k, st.exp[k]])), folder: st.folder };  // remembered with the project
  scheduleSave(); renderInspector();
  XD.jobs = [];
  for (const o of out) {
    try { const j = await api("export", { project: xdProject(st, o, segs) }); XD.jobs.push({ ...j, kind: o.kind }); }
    catch (e) { errorToast(e); }
  }
  if (!XD.jobs.length) return xdRender();
  Ed.job = XD.jobs[0]; renderFoot();
  XD.view = "progress";
  xdRender();
}
bus.on("export", (job) => {
  const i = XD.jobs.findIndex((x) => x.id === job.id);
  if (i < 0) return;
  XD.jobs[i] = { ...job, kind: XD.jobs[i].kind };
  if (XD.jobs.every((x) => !["queued", "running"].includes(x.state))) XD.view = "done";
  if ($("#xd")) xdRender();
});

function xdRenderProgress() {
  const box = $("#xd"), jobs = XD.jobs, done = XD.view === "done";
  const ok = jobs.filter((j) => j.state === "done"), bad = jobs.filter((j) => j.state === "error");
  const title = !done ? "Exporting" : bad.length && !ok.length ? "Export failed" : jobs.every((j) => j.state === "cancelled") ? "Export cancelled" : "Exported";
  const kindName = { video: "Video", audio: "Audio file", gif: "GIF" };
  const facts = (r, j) => {
    if (!r) return null;
    const bits = [];
    if (r.width) bits.push(`${r.width} × ${r.height}`);
    if (r.fps && j.kind !== "audio") bits.push(`${Math.round(r.fps * 100) / 100} fps`);
    if (r.codec) bits.push(XD_CODEC[r.codec] || r.codec.toUpperCase());
    if (r.audio_codec) bits.push(`${r.audio_codec.toUpperCase()}${r.sample_rate ? ` ${r.sample_rate / 1000} kHz` : ""}${r.channels ? (r.channels === 1 ? " mono" : r.channels === 2 ? " stereo" : ` ${r.channels} ch`) : ""}${r.audio_tracks > 1 ? `, ${r.audio_tracks} tracks` : ""}`);
    if (r.duration) bits.push(fmtDur(r.duration));
    return h("div", { class: "hint num" }, bits.join(", "));
  };
  put(box,
    h("header", { class: "xd-head" }, h("h3", {}, title), h("button", { class: "icon-btn", "aria-label": "Close", html: icon("x"), onclick: closeLayer })),
    h("div", { class: "xd-jobs" }, jobs.map((j) => {
      const pct = Math.round((j.progress || 0) * 100);
      return h("div", { class: "xd-job " + j.state },
        h("div", { class: "xd-job-top" }, h("b", {}, kindName[j.kind] || "Export"),
          h("span", { class: "hint num" }, j.state === "running" ? `${j.phase || "Encoding"}, ${pct}%${j.eta != null ? `, ${fmtDur(j.eta)} left` : ""}` : j.state === "queued" ? "Waiting" : j.state === "done" ? fmtBytes(j.size) : j.state === "cancelled" ? "Cancelled" : "Failed")),
        ["running", "queued"].includes(j.state) ? h("div", { class: "progress" }, h("b", { style: { width: pct + "%" } })) : null,
        j.state === "done" ? [h("div", { class: "xd-file", "data-tip": j.path }, j.path), facts(j.result, j),
          h("div", { class: "row xd-acts" },
            h("button", { class: "btn small primary", onclick: () => api("open_clip", { path: j.path }) }, ic("play"), "Play"),
            h("button", { class: "btn small", onclick: () => api("show_in_folder", { path: j.path }) }, "Show in folder"),
            h("button", { class: "btn small", onclick: () => api("copy_text", { text: j.path }).then(() => toast("Path copied")).catch(errorToast) }, "Copy path"),
            j.entry ? h("button", { class: "btn small", onclick: () => api("copy_files", { ids: [j.entry.id] }).then(() => toast("Copied", "Paste it anywhere with Ctrl+V")).catch(errorToast) }, ic("copy"), "Copy file") : null)] : null,
        j.error ? h("div", { class: "hint bad" }, j.error) : null,
        ["running", "queued"].includes(j.state) ? h("button", { class: "btn small ghost", onclick: () => api("export_cancel", { job_id: j.id }) }, "Cancel") : null);
    })),
    h("footer", { class: "xd-foot" }, h("div", { class: "xd-msg" }, !done ? h("span", { class: "hint" }, "You can close this; the export keeps going.") : null),
      done ? h("button", { class: "btn ghost", onclick: () => { XD.view = "settings"; XD.jobs = []; xdRender(); xdCheckSoon(); } }, "Export another version") : null,
      h("button", { class: "btn " + (done ? "primary" : "ghost"), onclick: closeLayer }, done ? "Back to editor" : "Hide")));
}
