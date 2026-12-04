"""The editor's text animation formulas (ui/js/textanim.js) give the same values as the export's (app/textanim.py).
Runs taState() in Node for every animation, letter and moment, and compares with textanim.state(). Needs Node.
Run: python tests/textanim_mirror_test.py"""
import json, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import textanim as TA

cases = [(a["id"], p, i, n, t, sp) for a in TA.catalogue() for (p, t) in ((0.0, 0.0), (0.3, 0.37), (0.62, 1.1), (1.0, 2.9))
         for (i, n) in ((0, 1), (2, 5)) for sp in (1.5, 3.0)]
js = (ROOT / "ui/js/textanim.js").read_text()
script = f"""
const clamp = (x, a, b) => Math.min(Math.max(x, a), b);
const api = async () => ({{}});
{js}
TA.list = {json.dumps(TA.catalogue())}; TA.list.forEach((a) => (TA.byId[a.id] = a));
const cases = {json.dumps(cases)};
console.log(JSON.stringify(cases.map(([id, p, i, n, t, sp]) => taState(id, p, i, n, t, sp))));
"""
out = subprocess.run(["node", "-e", script], capture_output=True, text=True)
if out.returncode:
    print(out.stderr[-2000:]); sys.exit(1)
got = json.loads(out.stdout)
bad = []
for case, js_state in zip(cases, got):
    py = TA.state(case[0], case[1], case[2], case[3], case[4], case[5])
    for k, v in py.items():
        if abs(js_state[k] - v) > 1e-6:
            bad.append((case, k, v, js_state[k]))
print(f"{len(cases)} cases, {len(bad)} differences")
for b in bad[:10]:
    print("DIFF", b)
print("ALL PASSED" if not bad else "FAIL")
sys.exit(1 if bad else 0)
