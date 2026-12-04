"""Preview and export draw the same transitions (and clip animations).

Every transition is rendered two ways on the same two pictures: by the editor's WebGL shader (headless Chrome) and by
the export's numpy renderer (app/transitions.py), at several points of its progress and with default and changed
settings. Run from the repo root: python tests/transitions_test.py  (needs Chrome; set WAVER_CHROME to its path).
A side-by-side sheet goes to tests/shots/transitions_compare.png."""
import base64, io, json, os, sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import transitions as T
from app import animations as AN  # clip animations use the same renderer; checked here too
from app import effects as FX

W, H = 320, 180
yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
# two pictures with detail, colour and gradients everywhere, so sampling differences show
A = np.stack([0.5 + 0.45 * np.sin(xx / 11) * np.cos(yy / 17), 0.35 + 0.3 * np.sin((xx + yy) / 23), 0.55 + 0.4 * np.cos(xx / 31)], -1)
B = np.stack([0.2 + 0.7 * ((xx // 20 + yy // 20) % 2), 0.4 + 0.5 * yy / H, 0.9 - 0.7 * xx / W], -1)
A8, B8 = (np.clip(A, 0, 1) * 255).round().astype(np.uint8), (np.clip(B, 0, 1) * 255).round().astype(np.uint8)
Af, Bf = A8.astype(np.float32) / 255, B8.astype(np.float32) / 255


def png(a):
    buf = io.BytesIO(); Image.fromarray(a).save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def variant(tid):
    """Defaults, and a second set with every setting moved off its default."""
    d = T.defaults(tid); v = dict(d)
    for prm in T.BY_ID[tid]["params"]:
        if prm["kind"] == "range":
            v[prm["id"]] = prm["min"] + (prm["max"] - prm["min"]) * 0.7
        elif prm["kind"] == "enum":
            v[prm["id"]] = (prm["default"] + 1) % len(prm["options"])
        else:
            v[prm["id"]] = "#3fa7ff"
    v["ease"] = 3
    last = dict(v)  # and every choice on its last option (new options are usually added at the end)
    for prm in T.BY_ID[tid]["params"]:
        if prm["kind"] == "enum":
            last[prm["id"]] = len(prm["options"]) - 1
    return [d, v] + ([last] if last != v else [])


PAGE = """<canvas id=c width=%d height=%d></canvas><script>
const VS = `#version 300 es
in vec2 pos; out vec2 vuv; void main(){ vuv = vec2(pos.x*0.5+0.5, 0.5-pos.y*0.5); gl_Position = vec4(pos,0.,1.); }`;
const gl = document.getElementById('c').getContext('webgl2', {preserveDrawingBuffer: true});
const buf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, buf); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1,-1,1,-1,-1,1,1,1]), gl.STATIC_DRAW);
function tex(img){ const t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t);
  for (const [k,v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR],[gl.TEXTURE_MAG_FILTER, gl.LINEAR],[gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE],[gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D,k,v);
  gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,img); return t; }
const load = (src) => new Promise((res) => { const i = new Image(); i.onload = () => res(i); i.src = src; });
window.render = async (A, B, jobs) => {
  const ta = tex(await load(A)), tb = tex(await load(B)), out = [], progs = {};
  for (const j of jobs) {
    if (!progs[j.id]) { const p = gl.createProgram();
      for (const [type, src] of [[gl.VERTEX_SHADER, VS], [gl.FRAGMENT_SHADER, j.glsl]]) { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s);
        if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) return {error: j.id + ': ' + gl.getShaderInfoLog(s)}; gl.attachShader(p, s); }
      gl.linkProgram(p); progs[j.id] = p; }
    const p = progs[j.id]; gl.useProgram(p); gl.viewport(0,0,%d,%d);
    gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, ta); gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, tb);
    const L = (n) => gl.getUniformLocation(p, n);
    gl.uniform1i(L('uA'),0); gl.uniform1i(L('uB'),1); gl.uniform4f(L('cropA'),0,0,1,1); gl.uniform4f(L('cropB'),0,0,1,1);
    gl.uniform2f(L('res'), %d, %d); gl.uniform1f(L('prog'), j.prog);
    for (const [k, v] of Object.entries(j.params)) { const l = L('p_' + k); if (!l) continue; if (Array.isArray(v)) gl.uniform3fv(l, v); else gl.uniform1f(l, v); }
    const pos = gl.getAttribLocation(p, 'pos'); gl.bindBuffer(gl.ARRAY_BUFFER, buf); gl.enableVertexAttribArray(pos); gl.vertexAttribPointer(pos,2,gl.FLOAT,false,0,0);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    const px = new Uint8Array(%d*%d*4); gl.readPixels(0,0,%d,%d,gl.RGBA,gl.UNSIGNED_BYTE,px);
    let s = ''; for (let i = 0; i < px.length; i += 8192) s += String.fromCharCode.apply(null, px.subarray(i, i + 8192));
    out.push(btoa(s));
  }
  return out;
};
</script>""" % (W, H, W, H, W, H, W, H, W, H)

PROGS = [0.15, 0.35, 0.5, 0.65, 0.85]
jobs, meta = [], []
ONLY = tuple(x for x in os.environ.get("WAVER_ONLY", "").split(",") if x)  # e.g. WAVER_ONLY=fx_ (effects), or fx_spin,fx_warp
for it in T.CATALOGUE + AN.ANIMATIONS + FX.EFFECTS:
    if ONLY and not it["id"].startswith(ONLY):
        continue
    for vi, prm in enumerate(variant(it["id"])):
        clean = T.clean_params(it["id"], prm)
        gl_params = {k: (T.hex_rgb(v) if isinstance(v, str) else float(v)) for k, v in clean.items()}
        for pr in PROGS:
            jobs.append({"id": it["id"], "glsl": T.glsl(it["id"]), "params": gl_params, "prog": pr})
            meta.append((it["id"], vi, pr, clean))

chrome = os.environ.get("WAVER_CHROME", "/usr/bin/google-chrome")
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=chrome, args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
    pg = b.new_page()
    res = []
    for k in range(0, len(jobs), 250):  # in batches: thousands of frames in one call run the page out of memory
        pg.set_content(PAGE)
        part = pg.evaluate("([a, b, j]) => render(a, b, j)", [png(A8), png(B8), jobs[k:k + 250]])
        if isinstance(part, dict):
            sys.exit(f"shader error: {part['error']}")
        res.extend(part)
    b.close()

rows, worst, failed = {}, {}, []
for (tid, vi, pr, clean), data in zip(meta, res):
    gl_img = np.frombuffer(base64.b64decode(data), dtype=np.uint8).reshape(H, W, 4)[::-1, :, :3].astype(np.float32) / 255
    np_img = T.render_frame(tid, clean, Af, Bf, pr)
    err = np.abs(gl_img - np_img).max(axis=-1)
    mse = float(np.mean((gl_img - np_img) ** 2))
    psnr = 99.0 if mse == 0 else 10 * np.log10(1 / mse)
    off = float((err > 0.1).mean())  # share of pixels that differ visibly
    key = (tid, vi)
    worst[key] = min(worst.get(key, (99, 0))[0], psnr), max(worst.get(key, (99, 0))[1], off)
    if pr == 0.5 and vi == 0:
        rows[tid] = (gl_img, np_img)
for (tid, vi), (psnr, off) in worst.items():
    ok = psnr >= 30 and off <= 0.01
    if not ok:
        failed.append((tid, vi))
    print(f"{tid:10s} {('defaults', 'changed ', 'last opts')[vi]}  worst PSNR {psnr:5.1f} dB   pixels off by >10%: {off * 100:5.2f}%  {'ok' if ok else 'DIFFERENT'}")

shots = ROOT / "tests" / "shots"; shots.mkdir(exist_ok=True)
sheet = Image.new("RGB", (W + 134, H * len(rows) // 2 + 4), (16, 20, 28)); d = ImageDraw.Draw(sheet)
for i, (tid, (g, n)) in enumerate(rows.items()):
    y = i * H // 2
    d.text((6, y + 38), tid, fill=(220, 225, 235))
    sheet.paste(Image.fromarray((g * 255).astype(np.uint8)).resize((W // 2, H // 2)), (130, y))
    sheet.paste(Image.fromarray((n * 255).astype(np.uint8)).resize((W // 2, H // 2)), (130 + W // 2 + 4, y))
sheet.save(shots / "transitions_compare.png")
print(f"{len(worst) - len(failed)} of {len(worst)} transition settings match between preview (WebGL) and export (numpy)")
sys.exit(1 if failed else 0)
