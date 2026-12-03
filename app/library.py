"""The clip library: what clips exist, their names, thumbnails and editor assets.

Clips are plain MP4s in Videos\\Clipper\\<Game>\\. Extra info lives in a hidden
.clipper folder next to them, so the clips stay normal files you can share or move.
"""

import array
import json
import logging
import os
import threading
import uuid
from datetime import datetime
from pathlib import Path

from . import win32
from .util import run, safe_name, unique_path

log = logging.getLogger("library")


class Library:
    def __init__(self, root, ff, on_change=None):
        self.ff = ff
        self.on_change = on_change or (lambda: None)
        self._lock = threading.RLock()
        self.set_root(root)

    def set_root(self, root):
        with self._lock:
            self.root = Path(root)
            self.meta = self.root / ".clipper"
            self.meta.mkdir(parents=True, exist_ok=True)
            if os.name == "nt":
                try:
                    import ctypes
                    ctypes.windll.kernel32.SetFileAttributesW(str(self.meta), 0x2)  # hidden
                except Exception:
                    pass
            self.db_path = self.meta / "library.json"
            self.entries = {}
            try:
                self.entries = json.loads(self.db_path.read_text(encoding="utf-8"))
            except FileNotFoundError:
                pass
            except Exception:
                log.exception("library db unreadable; rebuilding")
            self.scan()

    # ------------------------------------------------------------- storage
    def _save(self):
        tmp = self.db_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.entries, indent=1), encoding="utf-8")
        os.replace(tmp, self.db_path)

    def scan(self):
        """Pick up MP4s added by hand and forget ones that were deleted outside the app."""
        with self._lock:
            known = {e["path"].lower() for e in self.entries.values()}
            changed = False
            for eid, e in list(self.entries.items()):
                if not (self.root / e["path"]).exists():
                    del self.entries[eid]
                    changed = True
            for f in self.root.rglob("*.mp4"):
                if ".clipper" in f.parts:
                    continue
                rel = f.relative_to(self.root).as_posix()
                if rel.lower() in known:
                    continue
                st = f.stat()
                eid = uuid.uuid4().hex[:12]
                game = f.parent.name if f.parent != self.root else "Clips"
                self.entries[eid] = {"id": eid, "path": rel, "title": f.stem, "game": game,
                                     "created": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds"),
                                     "duration": 0, "tracks": [], "kind": "clip", "favorite": False,
                                     "source": "", "group": None, "size": st.st_size}
                changed = True
            if changed:
                self._save()
        threading.Thread(target=self._fill_missing_info, daemon=True).start()

    def _fill_missing_info(self):
        if not self.ff.ok:
            return
        for e in list(self.entries.values()):
            if e.get("duration"):
                continue
            try:
                info = self.ff.probe(self.root / e["path"])
                with self._lock:
                    e["duration"] = round(info.get("duration", 0), 2)
                    e["width"], e["height"] = info.get("width"), info.get("height")
                    if not e.get("tracks"):
                        e["tracks"] = [a["title"] or f"Track {a['index'] + 1}" for a in info.get("audio", [])]
                    self._save()
            except Exception:
                log.exception("probe %s", e["path"])
        self.on_change()

    # ----------------------------------------------------------------- API
    def add(self, path, title, game, source="", tracks=(), group=None, kind="clip", parent=None):
        path = Path(path)
        info = self.ff.probe(path) if self.ff.ok else {}
        eid = uuid.uuid4().hex[:12]
        entry = {"id": eid, "path": path.relative_to(self.root).as_posix(), "title": title, "game": game,
                 "created": datetime.now().isoformat(timespec="seconds"),
                 "duration": round(info.get("duration", 0), 2), "width": info.get("width"),
                 "height": info.get("height"), "tracks": list(tracks), "kind": kind, "parent": parent,
                 "favorite": False, "source": source, "group": group, "size": path.stat().st_size}
        with self._lock:
            self.entries[eid] = entry
            self._save()
        threading.Thread(target=self.thumbnail, args=(eid,), daemon=True).start()
        return dict(entry)

    def list(self):
        with self._lock:
            return sorted((dict(e) for e in self.entries.values()), key=lambda e: e["created"], reverse=True)

    def get(self, eid):
        with self._lock:
            e = self.entries.get(eid)
            return dict(e) if e else None

    def path(self, eid):
        e = self.get(eid)
        if not e:
            raise KeyError("Clip not found")
        return self.root / e["path"]

    def rename(self, eid, title):
        title = title.strip()[:80] or "Clip"
        with self._lock:
            e = self.entries[eid]
            old = self.root / e["path"]
            new = unique_path(old.with_name(safe_name(title) + old.suffix)) if safe_name(title) != old.stem else old
            if new != old:
                os.replace(old, new)
                e["path"] = new.relative_to(self.root).as_posix()
            e["title"] = title
            self._save()
            return dict(e)

    def set_favorite(self, eid, value):
        with self._lock:
            self.entries[eid]["favorite"] = bool(value)
            self._save()
            return dict(self.entries[eid])

    def delete(self, eid):
        with self._lock:
            e = self.entries.pop(eid)
            self._save()
        try:
            win32.recycle(self.root / e["path"])
        except FileNotFoundError:
            pass
        for p in [self.meta / "thumbs" / f"{eid}.jpg"]:
            p.unlink(missing_ok=True)
        cache = self.meta / "cache" / eid
        if cache.exists():
            for f in cache.iterdir():
                f.unlink(missing_ok=True)
            cache.rmdir()

    # ------------------------------------------------------- generated files
    def thumbnail(self, eid):
        out = self.meta / "thumbs" / f"{eid}.jpg"
        if out.exists():
            return out
        out.parent.mkdir(parents=True, exist_ok=True)
        src = self.path(eid)
        dur = self.get(eid).get("duration") or 2
        run([self.ff.path, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{dur * 0.4:.2f}", "-i", str(src),
             "-frames:v", "1", "-vf", "scale=-2:360", "-q:v", "4", str(out)], timeout=30)
        return out if out.exists() else None

    def cache_dir(self, eid):
        d = self.meta / "cache" / eid
        d.mkdir(parents=True, exist_ok=True)
        return d

    def editor_assets(self, eid):
        """Everything the editor needs: separate audio files per track, waveforms and a filmstrip."""
        src = self.path(eid)
        entry = self.get(eid)
        info = self.ff.probe(src)
        dur = info.get("duration") or entry.get("duration") or 1
        cache = self.cache_dir(eid)
        names = entry.get("tracks") or []
        tracks = []
        for a in info.get("audio", []):
            i = a["index"]
            audio_file = cache / f"a{i}.m4a"
            if not audio_file.exists():
                run([self.ff.path, "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), "-map", f"0:a:{i}",
                     "-vn", "-c:a", "copy", str(audio_file)], timeout=120)
            tracks.append({"index": i, "name": (names[i] if i < len(names) else "") or a["title"] or f"Track {i + 1}",
                           "file": audio_file.name, "peaks": self._peaks(src, i, dur, cache)})
        strip = cache / "strip.jpg"
        frames = int(min(60, max(8, dur / 1.5)))
        if not strip.exists():
            run([self.ff.path, "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), "-vf",
                 f"fps={frames}/{dur:.3f},scale=-2:72,tile={frames}x1", "-frames:v", "1", "-q:v", "5", str(strip)],
                timeout=120)
        return {"id": eid, "title": entry["title"], "duration": dur, "width": info.get("width"),
                "height": info.get("height"), "fps": info.get("fps") or 60, "tracks": tracks,
                "strip": "strip.jpg" if strip.exists() else None, "strip_frames": frames}

    def _peaks(self, src, index, dur, cache, per_second=100):
        f = cache / f"peaks{index}.json"
        if f.exists():
            return json.loads(f.read_text())
        r = run([self.ff.path, "-hide_banner", "-loglevel", "error", "-i", str(src), "-map", f"0:a:{index}",
                 "-ac", "1", "-ar", "4000", "-f", "s16le", "-"], timeout=120)
        samples = array.array("h", r.stdout[: len(r.stdout) // 2 * 2])
        step = max(1, 4000 // per_second)
        peaks = []
        for i in range(0, len(samples), step):
            chunk = samples[i:i + step]
            peaks.append(round(max(max(chunk), -min(chunk)) / 32768, 3))
        top = max(max(peaks, default=0), 0.25)
        peaks = [round(min(1.0, p / top), 3) for p in peaks]  # scale up a bit so quiet tracks are visible
        f.write_text(json.dumps(peaks))
        return peaks
