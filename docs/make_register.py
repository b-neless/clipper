"""Write docs/creative_assets.json and the tables in docs/CREATIVE_ASSET_REGISTER.md from the real catalogues.

Run from the repo root after changing any creative asset: python docs/make_register.py
Counts come from the code, so the register can't drift from what ships."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import clip_sounds, transitions  # noqa: E402

items = []
for t in transitions.CATALOGUE:
    items.append({
        "id": f"transition.{t['id']}", "category": "Transition", "subcategory": t["family"], "name": t["name"],
        "description": t["description"], "purpose": t["purpose"], "tags": t["tags"], "algorithm": t["algorithm"],
        "parameters": [{k: v for k, v in p.items()} for p in t["params"]],
        "duration": t["duration"], "eased": t["eased"], "timing": "Centred on the cut; uses footage beyond it on both sides",
        "media": t["media"], "preview": "WebGL 2 shader (editor)", "export": "numpy renderer, same formula (lossless intermediate)",
        "thumbnail": "Rendered live from the shader on two built-in pictures", "performance": t["perf"],
        "flashing": t["flashing"], "dependencies": ["numpy (export)", "WebGL 2 (preview)"], "licence": t["licence"],
        "version": t["version"], "status": "Export verified",
        "evidence": "tests/transitions_test.py (WebGL vs numpy, 5 progress points, default and changed settings); tests/backend_test.py export",
    })
for sid, name, family, _ in clip_sounds.SOUNDS:
    items.append({"id": f"clip_sound.{sid}", "category": "Clip sound", "subcategory": family, "name": name,
                  "algorithm": "Synthesised in Python (modal/FM/Karplus-Strong voices), stereo convolution reverb, levelled",
                  "licence": "Original (Waver)", "version": 2, "status": "Implemented",
                  "evidence": "Rendered and measured (peak, stereo correlation, spectral centroid); heard by the owner"})

(ROOT / "docs" / "creative_assets.json").write_text(json.dumps({"generated_by": "docs/make_register.py", "assets": items}, indent=1), encoding="utf-8")

fams = {}
for t in transitions.CATALOGUE:
    fams.setdefault(t["family"], []).append(t)
lines = ["| Family | Transition | What it does | Settings | Default length | Export speed class |", "|---|---|---|---|---|---|"]
for fam, ts in fams.items():
    for t in ts:
        settings = ", ".join(p["name"] for p in t["params"]) or "Duration, easing"
        lines.append(f"| {fam} | {t['name']} | {t['description']} | {settings} | {t['duration']['default']} s | {t['perf']} |")
table = "\n".join(lines)
sounds = {}
for _, _, family, _ in clip_sounds.SOUNDS:
    sounds[family] = sounds.get(family, 0) + 1

md = ROOT / "docs" / "CREATIVE_ASSET_REGISTER.md"
text = md.read_text(encoding="utf-8") if md.exists() else ""
start, end = "<!-- generated: transitions -->", "<!-- /generated -->"
block = (f"{start}\n**{len(transitions.CATALOGUE)} transitions**, each its own algorithm (directions, shapes and modes are settings, "
         f"not separate entries). **{len(clip_sounds.SOUNDS)} clip sounds** ({', '.join(f'{k} {v}' for k, v in sounds.items())}).\n\n{table}\n{end}")
if start in text:
    text = text[:text.index(start)] + block + text[text.index(end) + len(end):]
else:
    text += "\n" + block + "\n"
md.write_text(text, encoding="utf-8")
print(f"{len(items)} assets written")
