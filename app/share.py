"""Auto-share: every so often, send the last couple of minutes of the replay buffer to a Discord webhook.

This is a convenience backup of your gameplay into a Discord channel. It runs entirely off the replay
buffer that's already recording, so it never starts a second capture and never affects recording. Each
clip is written to a temporary file, compressed to fit Discord's upload limit, posted to the webhook,
then deleted - it is not added to your library and nothing is left in your clips folder, so it doesn't
use disk on this PC.

The webhook URL is a secret (anyone with it can post to that channel). Waver keeps it only in
settings.json on this PC and sends it to nobody but Discord.
"""

import json
import logging
import re
import shutil
import tempfile
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from urllib import error as urlerror, request as urlrequest

from . import ffmpeg_tools
from .util import no_window, run, safe_name

log = logging.getLogger("share")

# A Discord (or discordapp) webhook URL. Anything else is rejected so we never POST a clip somewhere unexpected.
WEBHOOK_RE = re.compile(r"^https://(?:[\w-]+\.)?discord(?:app)?\.com/api/webhooks/\d+/[\w-]+$")


def valid_webhook(url):
    return bool(url) and bool(WEBHOOK_RE.match(str(url).strip()))


class AutoShare:
    """Background timer that shares buffer clips to a Discord webhook. Owned by App; one per app."""

    def __init__(self, app):
        self.app = app
        self.settings = app.settings
        self._stop = threading.Event()
        self._wake = threading.Event()        # settings changed or shutting down: re-read and re-time
        self._thread = None
        self._busy = threading.Lock()         # only one encode+upload at a time
        self.last_sent = 0.0
        self.last_error = ""

    # ----------------------------------------------------------- lifecycle
    def apply(self):
        """Start or stop the background loop to match the current settings. Safe to call repeatedly."""
        cfg = self.settings["auto_share"]
        want = bool(cfg.get("enabled") and valid_webhook(cfg.get("webhook")))
        running = self._thread is not None and self._thread.is_alive()
        if want and not running:
            self._stop.clear()
            self._wake.clear()
            self._thread = threading.Thread(target=self._loop, daemon=True, name="auto-share")
            self._thread.start()
            log.info("auto-share on (every %ss)", self._interval())
        elif want and running:
            self._wake.set()        # pick up a new interval
        elif not want and running:
            self._stop.set()
            self._wake.set()
            log.info("auto-share off")

    def shutdown(self):
        self._stop.set()
        self._wake.set()

    def status(self):
        cfg = self.settings["auto_share"]
        return {"enabled": bool(cfg.get("enabled")), "configured": valid_webhook(cfg.get("webhook")),
                "last_sent": self.last_sent or None, "last_error": self.last_error,
                "running": self._thread is not None and self._thread.is_alive()}

    # ----------------------------------------------------------- the timer
    def _interval(self):
        return max(30, int(self.settings["auto_share"].get("interval_seconds") or 120))

    def _loop(self):
        target = time.time() + self._interval()   # wait one interval so there's footage to send
        while not self._stop.is_set():
            if self._wake.wait(max(0.0, target - time.time())):
                self._wake.clear()
                cfg = self.settings["auto_share"]
                if self._stop.is_set() or not (cfg.get("enabled") and valid_webhook(cfg.get("webhook"))):
                    return
                target = time.time() + self._interval()   # settings changed: re-time
                continue
            try:
                self.share_once()
            except Exception:
                log.exception("auto-share round")
            target = time.time() + self._interval()

    # ----------------------------------------------------------- sharing
    def _eligible(self):
        cfg = self.settings["auto_share"]
        if not self.app.recorder.running:
            return False
        if cfg.get("only_while_gaming") and not self.app.games.current:
            return False
        return True

    def send_now(self):
        """Share a clip right now, in the background (the 'Send a clip now' button)."""
        def work():
            try:
                if self.share_once(manual=True):
                    self.app.notify("info", "Sent a clip to Discord", "The last few minutes are in your channel.")
                else:
                    self.app.notify("info", "Nothing to send yet", "Start the replay buffer and give it a few seconds.")
            except Exception as e:
                self.app.notify("error", "Couldn't send the clip", str(e))
        threading.Thread(target=work, daemon=True, name="auto-share-now").start()
        return True

    def share_once(self, manual=False):
        cfg = self.settings["auto_share"]
        if not valid_webhook(cfg.get("webhook")):
            raise ValueError("Set a valid Discord webhook URL first (Settings -> Auto-share).")
        if not manual and not self._eligible():
            return False
        if not self._busy.acquire(blocking=False):
            log.info("auto-share: previous upload still running, skipping this round")
            return False
        try:
            return self._do_share(cfg, manual)
        finally:
            self._busy.release()

    def _do_share(self, cfg, manual):
        rec = self.app.recorder
        runner = next((r for r in rec.runners if r.state == "recording"), None)
        if not runner:
            if manual:
                raise ValueError("Nothing is recording yet. Start the replay buffer first.")
            return False
        seconds = max(5, int(cfg.get("seconds") or self.settings["clip_long_seconds"]))
        limit_mb = int(cfg.get("limit_mb") or 0) or int(self.settings["discord_limit_mb"]) or 10
        limit_mb = max(2, limit_mb)
        game = self.app.games.label_for_clip()
        tmp = Path(tempfile.mkdtemp(prefix="waver-share-"))
        try:
            ts = tmp / "clip.ts"
            if not runner.snapshot(seconds, ts):
                if manual:
                    raise ValueError("The buffer has nothing to send yet. Give it a few seconds.")
                return False
            dur = self.app.ff.probe(ts).get("duration") or seconds
            out = tmp / (f"{safe_name(game)} {datetime.now():%Y-%m-%d %H-%M}.mp4")
            if not self._encode(ts, out, dur, limit_mb):
                raise ValueError("Couldn't prepare the clip for Discord (details are in the log).")
            size = out.stat().st_size
            self._upload(cfg, out, game, dur)
            self.last_sent, self.last_error = time.time(), ""
            self.app.emit("auto_share", {"ok": True, "at": self.last_sent, "seconds": round(dur, 1), "size": size})
            log.info("auto-share: sent %.0fs clip (%.1f MB)", dur, size / 1048576)
            return True
        except Exception as e:
            self.last_error = str(e)
            self.app.emit("auto_share", {"ok": False, "error": str(e)})
            raise
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def _encode(self, ts, out, dur, limit_mb, budget_mb=None, attempt=0):
        """Compress the snapshot to an H.264 MP4 that fits under limit_mb. Mirrors the editor's size-fit maths."""
        ff = self.app.ff
        budget_mb = budget_mb or limit_mb
        # bitrate budget: Discord's byte limit spread over the clip, minus room for the audio track
        kbps = max(150, int(budget_mb * 8 * 1024 * 0.94 / max(dur, 0.5) - 128))
        vendor = ff.file_encoder(self.settings["encoder"], "h264")  # H.264 so every Discord client can play it
        info = ff.probe(ts)
        naud = len(info.get("audio", []))
        graph = ["[0:v]scale=-2:'min(720,ih)':flags=bilinear,format=nv12[v]"]
        maps = ["-map", "[v]"]
        if naud == 1:
            maps += ["-map", "0:a:0"]
        elif naud > 1:   # several tracks (Game & PC, Discord, Mic...): mix down to one so Discord plays them all
            graph.append("".join(f"[0:a:{i}]" for i in range(naud)) + f"amix=inputs={naud}:duration=longest:normalize=0[a]")
            maps += ["-map", "[a]"]
        cmd = [ff.path, "-hide_banner", "-loglevel", "error", "-y",
               "-analyzeduration", "60M", "-probesize", "400M", "-i", str(ts),
               "-filter_complex", ";".join(graph), *maps,
               *ffmpeg_tools.codec_args(vendor, "h264"),
               "-b:v", f"{kbps}k", "-maxrate", f"{int(kbps * 1.15)}k", "-bufsize", f"{kbps}k",
               "-r", str(min(60, int(self.settings["fps"])))]
        if naud >= 1:
            cmd += ["-c:a", "aac", "-b:a", "128k", "-ac", "2", "-ar", "48000"]
        else:
            cmd += ["-an"]
        cmd += ["-movflags", "+faststart", str(out)]
        r = run(cmd, timeout=1800)
        if r.returncode != 0 or not ff.verify(out):
            log.warning("auto-share encode failed: %s", r.stderr.decode(errors="ignore")[-400:])
            return False
        over = out.stat().st_size - limit_mb * 1024 * 1024
        if over > 0 and attempt < 1:   # a touch too big (software H.264 can overshoot): shrink once and retry
            shrink = (limit_mb * 1024 * 1024) / out.stat().st_size * 0.9
            log.info("auto-share: %.1f MB over the limit, re-encoding at %.0f%% of the budget", over / 1048576, shrink * 100)
            return self._encode(ts, out, dur, limit_mb, budget_mb=budget_mb * shrink, attempt=attempt + 1)
        return True

    def _upload(self, cfg, path, game, dur):
        """POST the file to the Discord webhook as multipart/form-data (standard library only)."""
        secs = int(round(dur))
        payload = {"content": f"\U0001F3AC {game} - {secs // 60}:{secs % 60:02d} - {datetime.now():%H:%M}"}
        if cfg.get("username"):
            payload["username"] = str(cfg["username"])[:80]
        boundary = "----WaverBoundary" + uuid.uuid4().hex
        pre = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"payload_json\"\r\n"
               f"Content-Type: application/json\r\n\r\n{json.dumps(payload)}\r\n"
               f"--{boundary}\r\nContent-Disposition: form-data; name=\"files[0]\"; filename=\"{path.name}\"\r\n"
               f"Content-Type: video/mp4\r\n\r\n").encode("utf-8")
        post = f"\r\n--{boundary}--\r\n".encode("utf-8")
        body = pre + path.read_bytes() + post
        req = urlrequest.Request(cfg["webhook"].strip(), data=body, method="POST",
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}",
                                          "User-Agent": "Waver (https://github.com/b-neless/clipper)"})
        try:
            with urlrequest.urlopen(req, timeout=120) as resp:
                resp.read()
        except urlerror.HTTPError as e:
            detail = e.read().decode("utf-8", "ignore")[:200]
            if e.code == 404:
                raise ValueError("Discord rejected the webhook (404). Check the URL, or make a new webhook.")
            if e.code == 413:
                raise ValueError("Discord says the file is too large. Lower the clip length or size limit.")
            if e.code == 429:
                raise ValueError("Discord is rate-limiting the webhook. Try a longer interval.")
            raise ValueError(f"Discord refused the upload (HTTP {e.code}). {detail}")
        except urlerror.URLError as e:
            raise ValueError(f"Couldn't reach Discord: {e.reason}")

    def test(self):
        """Post a short text message to the webhook to confirm it works (no video)."""
        cfg = self.settings["auto_share"]
        if not valid_webhook(cfg.get("webhook")):
            raise ValueError("Enter a valid Discord webhook URL first.")
        payload = {"content": "✅ Waver is connected. Auto-share will post your clips here."}
        if cfg.get("username"):
            payload["username"] = str(cfg["username"])[:80]
        data = json.dumps(payload).encode("utf-8")
        req = urlrequest.Request(cfg["webhook"].strip(), data=data, method="POST",
                                 headers={"Content-Type": "application/json",
                                          "User-Agent": "Waver (https://github.com/b-neless/clipper)"})
        try:
            with urlrequest.urlopen(req, timeout=30) as resp:
                resp.read()
        except urlerror.HTTPError as e:
            raise ValueError("Discord rejected the webhook (404). Check the URL." if e.code == 404
                             else f"Discord refused it (HTTP {e.code}).")
        except urlerror.URLError as e:
            raise ValueError(f"Couldn't reach Discord: {e.reason}")
        return True
