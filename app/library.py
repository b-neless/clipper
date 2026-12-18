"""The library: clips, recordings, screenshots and edits, plus folders, trash and storage.

Files stay plain MP4/PNG files in Videos\\Waver\\<Game>\\. Waver's own info lives in a hidden
.waver folder next to them. That info can always be rebuilt by rescanning, so losing it
never loses footage (one of the most common complaints about other clippers).
"""

import array
import json
import logging
import os
import shutil
import threading
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from . import win32
from .util import run, safe_name, unique_path

log = logging.getLogger("library")

VIDEO_EXT = {".mp4", ".mkv", ".mov", ".webm"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif"}


def _dir_size(path):
    total = 0
    for root, _, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


class Library:
    def __init__(self, root, ff, on_change=None):
        self.ff = ff
        self.on_change = on_change or (lambda: None)
        self._lock = threading.RLock()
        self._strip_locks = {}
        self.set_root(root)

    # ------------------------------------------------------------- storage
    def set_root(self, root):
        with self._lock:
            self.root = Path(root)
            self.root.mkdir(parents=True, exist_ok=True)
            old_meta, self.meta = self.root / ".clipper", self.root / ".waver"
            if old_meta.exists() and not self.meta.exists():
                try:
                    old_meta.rename(self.meta)  # library made by Clipper 1.x
                except OSError:
                    pass
            self.meta.mkdir(parents=True, exist_ok=True)
            for sub in ("thumbs", "cache", "trash", "projects", "recording"):
                (self.meta / sub).mkdir(exist_ok=True)
            if os.name == "nt":
                try:
                    import ctypes
                    ctypes.windll.kernel32.SetFileAttributesW(str(self.meta), 0x2)  # hidden
                except Exception:
                    pass
            self.db_path = self.meta / "library.json"
            data = {}
            try:
                data = json.loads(self.db_path.read_text(encoding="utf-8"))
            except FileNotFoundError:
                pass
            except Exception:
                log.exception("library db unreadable; rebuilding from files")
                try:
                    shutil.copy(self.db_path, self.db_path.with_suffix(".broken.json"))
                except OSError:
                    pass
            if data and "entries" not in data:  # Clipper 1.x stored entries at the top level
                data = {"entries": data}
            self.entries = data.get("entries", {})
            self.folders = data.get("folders", {})
            self.exports = data.get("exports", [])
            for e in self.entries.values():
                e.setdefault("folders", [])
                e.setdefault("markers", [])
                e.setdefault("notes", "")
            self.scan()

    def _save(self):
        tmp = self.db_path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"version": 2, "entries": self.entries, "folders": self.folders,
                                   "exports": self.exports[-200:]}, indent=1), encoding="utf-8")
        os.replace(tmp, self.db_path)
        try:  # keep a rolling backup so a bad write can never lose names/favourites/folders
            shutil.copy(self.db_path, self.meta / "library.backup.json")
        except OSError:
            pass

    def _kind_for(self, f):
        if f.suffix.lower() in IMAGE_EXT and f.suffix.lower() != ".gif":
            return "screenshot"
        return "clip"

    def scan(self):
        """Pick up files added by hand and forget ones deleted outside the app."""
        with self._lock:
            known = {e["path"].lower() for e in self.entries.values()}
            changed = False
            for eid, e in list(self.entries.items()):
                p = self.meta / "trash" / e["trash_name"] if e.get("deleted_at") else self.root / e["path"]
                if not p.exists():
                    del self.entries[eid]
                    changed = True
            for f in self.root.rglob("*"):
                if not f.is_file() or ".waver" in f.parts or f.suffix.lower() not in VIDEO_EXT | IMAGE_EXT:
                    continue
                rel = f.relative_to(self.root).as_posix()
                if rel.lower() in known:
                    continue
                st = f.stat()
                eid = uuid.uuid4().hex[:12]
                parent = f.parent
                game = parent.name if parent != self.root else "Clips"
                if parent.parent.name == "Screenshots":
                    game = parent.name
                self.entries[eid] = {"id": eid, "path": rel, "title": f.stem, "game": game,
                                     "created": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds"),
                                     "duration": 0, "tracks": [], "kind": self._kind_for(f), "favorite": False,
                                     "source": "", "group": None, "size": st.st_size, "folders": [], "markers": [],
                                     "notes": ""}
                changed = True
            if changed:
                self._save()
        threading.Thread(target=self._fill_missing_info, daemon=True).start()

    def _fill_missing_info(self):
        if not self.ff.ok:
            return
        changed = False
        for e in list(self.entries.values()):
            if e.get("width") or e.get("deleted_at"):
                continue
            try:
                info = self.ff.probe(self.root / e["path"])
                with self._lock:
                    e["duration"] = round(info.get("duration", 0), 2) if e["kind"] != "screenshot" else 0
                    e["width"], e["height"], e["fps"] = info.get("width"), info.get("height"), info.get("fps")
                    e["codec"] = info.get("codec")
                    if not e.get("tracks"):
                        e["tracks"] = [a["title"] or f"Track {a['index'] + 1}" for a in info.get("audio", [])]
                changed = True
            except Exception:
                log.exception("probe %s", e["path"])
        if changed:
            with self._lock:
                self._save()
            self.on_change()

    # ----------------------------------------------------------------- entries
    def add(self, path, title, game, source="", tracks=(), group=None, kind="clip", parent=None, markers=None,
            primary=False):
        path = Path(path)
        info = self.ff.probe(path) if self.ff.ok else {}
        eid = uuid.uuid4().hex[:12]
        entry = {"id": eid, "path": path.relative_to(self.root).as_posix(), "title": title, "game": game,
                 "created": datetime.now().isoformat(timespec="seconds"),
                 "duration": round(info.get("duration", 0), 2) if kind != "screenshot" else 0,
                 "width": info.get("width"), "height": info.get("height"), "fps": info.get("fps"),
                 "codec": info.get("codec"), "tracks": list(tracks), "kind": kind, "parent": parent,
                 "favorite": False, "source": source, "group": group, "size": path.stat().st_size,
                 "folders": [], "markers": list(markers or []), "notes": "",
                 "primary": bool(primary)}   # of a group (one save of several screens): the one you were looking at
        with self._lock:
            self.entries[eid] = entry
            self._save()
        threading.Thread(target=self.thumbnail, args=(eid,), daemon=True).start()
        return self._public(entry)

    def _public(self, e):
        out = dict(e)
        out["edits"] = sum(1 for x in self.entries.values() if x.get("parent") == e["id"] and not x.get("deleted_at"))
        out["has_project"] = (self.meta / "projects" / f"{e['id']}.json").exists()
        return out

    def list(self):
        with self._lock:
            items = [self._public(e) for e in self.entries.values() if not e.get("deleted_at")]
        return sorted(items, key=lambda e: e["created"], reverse=True)

    def list_deleted(self):
        with self._lock:
            items = [self._public(e) for e in self.entries.values() if e.get("deleted_at")]
        return sorted(items, key=lambda e: e["deleted_at"], reverse=True)

    def get(self, eid):
        with self._lock:
            e = self.entries.get(eid)
            return self._public(e) if e else None

    def path(self, eid):
        e = self.entries.get(eid)
        if not e:
            raise KeyError("Clip not found")
        if e.get("deleted_at"):
            return self.meta / "trash" / e["trash_name"]
        return self.root / e["path"]

    def update(self, eid, **fields):
        allowed = {"notes", "favorite", "game"}
        with self._lock:
            e = self.entries[eid]
            for k, v in fields.items():
                if k in allowed:
                    e[k] = v
            self._save()
            return self._public(e)

    def rename(self, eid, title):
        title = title.strip()[:100] or "Clip"
        with self._lock:
            e = self.entries[eid]
            if not e.get("deleted_at"):
                old = self.root / e["path"]
                stem = safe_name(title)
                if stem != old.stem:
                    new = unique_path(old.with_name(stem + old.suffix))
                    os.replace(old, new)
                    e["path"] = new.relative_to(self.root).as_posix()
            e["title"] = title
            self._save()
            return self._public(e)

    def set_favorite(self, ids, value):
        with self._lock:
            for eid in ids:
                if eid in self.entries:
                    self.entries[eid]["favorite"] = bool(value)
            self._save()

    # ------------------------------------------------------------------- trash
    def delete(self, ids):
        """Move to Recently Deleted (restorable for `trash_days`)."""
        moved = 0
        with self._lock:
            for eid in ids:
                e = self.entries.get(eid)
                if not e or e.get("deleted_at"):
                    continue
                src = self.root / e["path"]
                name = f"{eid}{src.suffix}"
                try:
                    shutil.move(str(src), str(self.meta / "trash" / name))
                except FileNotFoundError:
                    del self.entries[eid]
                    continue
                e["deleted_at"] = datetime.now().isoformat(timespec="seconds")
                e["trash_name"] = name
                moved += 1
            self._save()
        return moved

    def restore(self, ids):
        with self._lock:
            for eid in ids:
                e = self.entries.get(eid)
                if not e or not e.get("deleted_at"):
                    continue
                target = unique_path(self.root / e["path"])
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(self.meta / "trash" / e["trash_name"]), str(target))
                e["path"] = target.relative_to(self.root).as_posix()
                e.pop("deleted_at", None)
                e.pop("trash_name", None)
            self._save()

    def purge(self, ids):
        """Delete for good (to the Windows Recycle Bin when possible)."""
        with self._lock:
            for eid in ids:
                e = self.entries.get(eid)
                if not e or not e.get("deleted_at"):
                    continue
                try:
                    win32.recycle(self.meta / "trash" / e["trash_name"])
                except (FileNotFoundError, OSError):
                    pass
                self.entries.pop(eid, None)
                (self.meta / "thumbs" / f"{eid}.jpg").unlink(missing_ok=True)
                shutil.rmtree(self.meta / "cache" / eid, ignore_errors=True)
                (self.meta / "projects" / f"{eid}.json").unlink(missing_ok=True)
            self._save()

    def purge_expired(self, days):
        cutoff = (datetime.now() - timedelta(days=days)).isoformat()
        old = [e["id"] for e in self.entries.values() if e.get("deleted_at") and e["deleted_at"] < cutoff]
        if old:
            self.purge(old)
        return len(old)

    # ----------------------------------------------------------------- folders
    def folder_list(self):
        with self._lock:
            counts = {}
            for e in self.entries.values():
                if not e.get("deleted_at"):
                    for f in e.get("folders", []):
                        counts[f] = counts.get(f, 0) + 1
            return sorted(({**f, "count": counts.get(f["id"], 0)} for f in self.folders.values()),
                          key=lambda f: f["name"].lower())

    def folder_create(self, name):
        fid = uuid.uuid4().hex[:8]
        with self._lock:
            self.folders[fid] = {"id": fid, "name": name.strip()[:60] or "New folder",
                                 "created": datetime.now().isoformat(timespec="seconds")}
            self._save()
        return self.folders[fid]

    def folder_rename(self, fid, name):
        with self._lock:
            self.folders[fid]["name"] = name.strip()[:60] or self.folders[fid]["name"]
            self._save()

    def folder_delete(self, fid):
        """Removes the folder only; the clips stay in the library."""
        with self._lock:
            self.folders.pop(fid, None)
            for e in self.entries.values():
                if fid in e.get("folders", []):
                    e["folders"].remove(fid)
            self._save()

    def folder_add(self, ids, fid, add=True):
        with self._lock:
            for eid in ids:
                e = self.entries.get(eid)
                if not e:
                    continue
                if add and fid not in e["folders"]:
                    e["folders"].append(fid)
                elif not add and fid in e["folders"]:
                    e["folders"].remove(fid)
            self._save()

    # --------------------------------------------------------------- importing
    def import_files(self, paths):
        out = []
        dest = self.root / "Imported"
        dest.mkdir(exist_ok=True)
        for p in paths:
            p = Path(p)
            if p.suffix.lower() not in VIDEO_EXT | IMAGE_EXT or not p.is_file():
                continue
            target = unique_path(dest / p.name)
            shutil.copy2(p, target)
            info = self.ff.probe(target) if self.ff.ok else {}
            names = [a["title"] or f"Track {a['index'] + 1}" for a in info.get("audio", [])]
            out.append(self.add(target, title=p.stem, game="Imported", tracks=names, kind=self._kind_for(target)))
        return out

    # ----------------------------------------------------------------- storage
    def stats(self, buffer_dir=None):
        with self._lock:
            live = [e for e in self.entries.values() if not e.get("deleted_at")]
            by_kind, by_game = {}, {}
            for e in live:
                size = e.get("size") or 0
                by_kind[e["kind"]] = by_kind.get(e["kind"], 0) + size
                g = by_game.setdefault(e["game"], {"game": e["game"], "bytes": 0, "count": 0})
                g["bytes"] += size
                g["count"] += 1
            trash = sum(e.get("size") or 0 for e in self.entries.values() if e.get("deleted_at"))
        disk = shutil.disk_usage(self.root)
        return {"root": str(self.root), "total": sum(by_kind.values()), "by_kind": by_kind,
                "by_game": sorted(by_game.values(), key=lambda g: g["bytes"], reverse=True),
                "trash": trash, "cache": _dir_size(self.meta / "cache") + _dir_size(self.meta / "thumbs"),
                "buffer": _dir_size(buffer_dir) if buffer_dir and Path(buffer_dir).exists() else 0,
                "disk_total": disk.total, "disk_free": disk.free, "count": len(live)}

    def cleanup_plan(self, max_gb=0, max_age_days=0):
        """What an automatic cleanup would move to Recently Deleted. Never favourites, folder items or edits."""
        with self._lock:
            live = sorted((e for e in self.entries.values() if not e.get("deleted_at")), key=lambda e: e["created"])
            protected = lambda e: e.get("favorite") or e.get("folders") or e["kind"] == "edit"  # noqa: E731
            total = sum(e.get("size") or 0 for e in live)
            plan, freed = [], 0
            cutoff = (datetime.now() - timedelta(days=max_age_days)).isoformat() if max_age_days else None
            for e in live:
                if protected(e):
                    continue
                too_old = cutoff and e["created"] < cutoff
                too_big = max_gb and total - freed > max_gb * 1024 ** 3
                if too_old or too_big:
                    plan.append({"id": e["id"], "title": e["title"], "game": e["game"], "size": e.get("size") or 0,
                                 "created": e["created"], "reason": "older than limit" if too_old else "over size limit"})
                    freed += e.get("size") or 0
            return {"items": plan, "bytes": freed}

    def clear_cache(self):
        for sub in ("cache", "thumbs"):
            shutil.rmtree(self.meta / sub, ignore_errors=True)
            (self.meta / sub).mkdir(exist_ok=True)

    # ---------------------------------------------------------------- projects
    def project_save(self, eid, data):
        data = dict(data, saved=time.time(), clip_id=eid)
        # a temporary name of its own per save: two saves at once (autosave and leaving the editor) mustn't share one
        tmp = self.meta / "projects" / f"{eid}.{os.getpid()}.{threading.get_ident()}.{time.monotonic_ns()}.tmp"
        tmp.write_text(json.dumps(data), encoding="utf-8")
        os.replace(tmp, self.meta / "projects" / f"{eid}.json")

    def has_project(self, eid):
        return (self.meta / "projects" / f"{eid}.json").exists()

    def project_load(self, eid):
        try:
            return json.loads((self.meta / "projects" / f"{eid}.json").read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            return None

    def projects_recent(self, limit=8):
        out = []
        for f in sorted((self.meta / "projects").glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
            e = self.get(f.stem)
            if e and not e.get("deleted_at"):
                out.append({"clip": e, "saved": f.stat().st_mtime})
            if len(out) >= limit:
                break
        return out

    def add_export(self, record):
        with self._lock:
            self.exports.append(record)
            self._save()

    # ------------------------------------------------------- generated files
    def thumbnail(self, eid, at=None):
        out = self.meta / "thumbs" / f"{eid}.jpg"
        if out.exists() and at is None:
            return out
        e = self.entries.get(eid)
        if not e:
            return None
        src = self.path(eid)
        args = [self.ff.path, "-hide_banner", "-loglevel", "error", "-y"]
        if e["kind"] != "screenshot" and src.suffix.lower() != ".gif":
            t = at if at is not None else e.get("thumb_t", (e.get("duration") or 2) * 0.4)
            args += ["-ss", f"{t:.2f}"]
        run(args + ["-i", str(src), "-frames:v", "1", "-vf", "scale=-2:360", "-q:v", "4", str(out)], timeout=30)
        if at is not None:
            with self._lock:
                e["thumb_t"] = at
                self._save()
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
        if info.get("video_end"):  # the picture can end a moment before the sound; the timeline follows the picture
            dur = min(dur, info["video_end"])
        cache = self.cache_dir(eid)
        names = entry.get("tracks") or []
        tracks = []
        self._prepare_audio(src, info, cache)  # every track and its waveform in one pass over the file
        for a in info.get("audio", []):
            i = a["index"]
            audio_file = cache / f"a{i}.m4a"
            if not audio_file.exists():
                # A track that starts later than the picture gets leading silence, so it lines up in the preview.
                late = abs(a.get("start", 0) - info.get("start", 0)) > 0.05
                r = run([self.ff.path, "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), "-map", f"0:a:{i}", "-vn"]
                        + (["-af", "aresample=async=1:first_pts=0", "-c:a", "aac", "-b:a", "192k"] if late else ["-c:a", "copy"])
                        + [str(audio_file)], timeout=600)
                if r.returncode != 0:
                    run([self.ff.path, "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), "-map", f"0:a:{i}",
                         "-vn", "-c:a", "aac", "-b:a", "192k", str(audio_file)], timeout=600)
            tracks.append({"index": i, "name": (names[i] if i < len(names) else "") or a["title"] or f"Track {i + 1}",
                           "file": audio_file.name, "peaks": self._peaks(src, i, dur, cache)})
        strip = cache / "strip.jpg"
        frames = self._strip_frames(dur)
        # The filmstrip is made separately (editor_strip) so the editor opens without waiting for it.
        return {"id": eid, "title": entry["title"], "game": entry["game"], "duration": dur,
                "width": info.get("width"), "height": info.get("height"), "fps": info.get("fps") or 60,
                "codec": info.get("codec"), "tracks": tracks, "markers": entry.get("markers", []),
                "strip": "strip.jpg" if strip.exists() else None, "strip_frames": frames,
                "project": self.project_load(eid)}

    def _prepare_audio(self, src, info, cache):
        """Extract every audio track the editor needs plus raw samples for its waveform, reading the clip once.

        (One FFmpeg run per track and another per waveform used to read a 2-minute clip six times.)
        """
        need = [a for a in info.get("audio", [])
                if not (cache / f"a{a['index']}.m4a").exists() or not (cache / f"peaks{a['index']}.json").exists()]
        if not need:
            return
        cmd = [self.ff.path, "-hide_banner", "-loglevel", "error", "-y", "-i", str(src)]
        for a in need:
            i = a["index"]
            late = abs(a.get("start", 0) - info.get("start", 0)) > 0.05
            cmd += ["-map", f"0:a:{i}", "-vn"]
            cmd += (["-af", "aresample=async=1:first_pts=0", "-c:a", "aac", "-b:a", "192k"] if late else ["-c:a", "copy"])
            cmd += [str(cache / f"a{i}.part.m4a")]
            cmd += ["-map", f"0:a:{i}", "-vn", "-af", "aresample=async=1:first_pts=0", "-ac", "1", "-ar", "4000",
                    "-f", "s16le", str(cache / f"peaks{i}.raw")]
        r = run(cmd, timeout=600)
        for a in need:
            i = a["index"]
            part, raw = cache / f"a{i}.part.m4a", cache / f"peaks{i}.raw"
            if r.returncode == 0 and part.exists() and part.stat().st_size > 0:
                part.replace(cache / f"a{i}.m4a")
                if raw.exists():
                    (cache / f"peaks{i}.json").write_text(json.dumps(self._peaks_from(raw.read_bytes())))
            part.unlink(missing_ok=True)
            raw.unlink(missing_ok=True)
        # Anything that failed here (an odd audio codec) falls back to the per-track path below.

    @staticmethod
    def _strip_frames(dur):
        return int(min(80, max(8, dur / 1.5)))

    def editor_strip(self, eid):
        """The timeline filmstrip. Decodes keyframes only (Waver clips have one every second), not every frame."""
        cache = self.cache_dir(eid)
        strip = cache / "strip.jpg"
        lock = self._strip_locks.setdefault(eid, threading.Lock())
        with lock:
            if strip.exists():
                return strip.name
            src = self.path(eid)
            info = self.ff.probe(src)
            dur = min(info.get("duration") or 1, info.get("video_end") or 1e9)
            frames = self._strip_frames(dur)
            # tpad repeats the last frame so the strip reaches the end (keyframes-only input can stop a bit early)
            vf = f"tpad=stop_mode=clone:stop_duration=3,fps={frames}/{dur:.3f},scale=-2:72,tile={frames}x1"
            r = run([self.ff.path, "-hide_banner", "-loglevel", "error", "-y", "-skip_frame", "nokey", "-i", str(src),
                     "-an", "-vf", vf, "-frames:v", "1", "-q:v", "5", str(strip)], timeout=300)
            if r.returncode != 0 or not strip.exists():
                run([self.ff.path, "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), "-an", "-vf", vf,
                     "-frames:v", "1", "-q:v", "5", str(strip)], timeout=300)
            return strip.name if strip.exists() else None

    def _peaks(self, src, index, dur, cache, per_second=100):
        f = cache / f"peaks{index}.json"
        if f.exists():
            return json.loads(f.read_text())
        r = run([self.ff.path, "-hide_banner", "-loglevel", "error", "-i", str(src), "-map", f"0:a:{index}",
                 "-af", "aresample=async=1:first_pts=0", "-ac", "1", "-ar", "4000", "-f", "s16le", "-"], timeout=300)
        peaks = self._peaks_from(r.stdout, per_second)
        f.write_text(json.dumps(peaks))
        return peaks

    @staticmethod
    def _peaks_from(raw, per_second=100):
        samples = array.array("h", raw[: len(raw) // 2 * 2])
        step = max(1, 4000 // per_second)
        peaks = []
        for i in range(0, len(samples), step):
            chunk = samples[i:i + step]
            peaks.append(round(max(max(chunk), -min(chunk)) / 32768, 3))
        top = max(max(peaks, default=0), 0.25)
        return [round(min(1.0, p / top), 3) for p in peaks]
