"""A small local web server the app window talks to (only reachable from this PC).

Serves the UI, clips (with seeking), editor assets, live screen/window previews,
a JSON API at /api/<name>, and a live event stream at /events.
"""

import json
import logging
import mimetypes
import os
import queue
import re
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

log = logging.getLogger("server")

mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("audio/mp4", ".m4a")
mimetypes.add_type("image/svg+xml", ".svg")
mimetypes.add_type("video/mp4", ".mp4")
mimetypes.add_type("video/webm", ".webm")
mimetypes.add_type("image/webp", ".webp")
mimetypes.add_type("audio/wav", ".wav")


class Server:
    def __init__(self, app, ui_dir):
        self.app, self.ui_dir = app, Path(ui_dir)
        self.token = secrets.token_urlsafe(12)
        self.clients = []
        self.last_client_seen = None
        self._lock = threading.Lock()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(self))
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}/{self.token}/"

    def start(self):
        threading.Thread(target=self.httpd.serve_forever, daemon=True, name="http").start()

    def stop(self):
        self.httpd.shutdown()

    def broadcast(self, event, data):
        msg = json.dumps({"event": event, "data": data}, default=str)
        with self._lock:
            for q in self.clients:
                try:
                    q.put_nowait(msg)
                except queue.Full:
                    pass

    def has_clients(self):
        with self._lock:
            return bool(self.clients)


def _make_handler(server):
    app = server.app

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        # ----------------------------------------------------------- routing
        def _route(self):
            path = unquote(urlparse(self.path).path)
            prefix = f"/{server.token}/"
            if path == f"/{server.token}":
                return "redirect", ""
            if not path.startswith(prefix):
                return None, None
            return "ok", path[len(prefix):]

        def do_GET(self):
            ok, rest = self._route()
            if ok is None:
                return self._send(404, b"Not found")
            if ok == "redirect":
                self.send_response(302)
                self.send_header("Location", f"/{server.token}/")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            try:
                if rest in ("", "index.html"):
                    return self._file(server.ui_dir / "index.html")
                if rest.startswith("ui/"):
                    target = (server.ui_dir / rest[3:]).resolve()
                    if server.ui_dir.resolve() not in target.parents:
                        return self._send(403, b"Forbidden")
                    return self._file(target)
                if rest == "events":
                    return self._events()
                m = re.fullmatch(r"media/(\w+)", rest)
                if m:
                    return self._file(app.library.path(m.group(1)))
                m = re.fullmatch(r"asset/(originals|sounds|images)/([^/\\]+)", rest)
                if m:
                    return self._file(app.assets.path(f"{m.group(1)}/{m.group(2)}"), cache=True)
                m = re.fullmatch(r"sound/([\w-]+)/([\w.]+\.wav)", rest)
                if m:
                    from .util import data_dir
                    return self._file(data_dir() / "sounds" / m.group(1) / m.group(2))
                m = re.fullmatch(r"thumb/(\w+)\.jpg", rest)
                if m:
                    p = app.library.thumbnail(m.group(1))
                    return self._file(p, cache=True) if p else self._send(404, b"No thumbnail")
                m = re.fullmatch(r"cache/(\w+)/(\w[\w.]*)", rest)
                if m:
                    return self._file(app.library.cache_dir(m.group(1)) / m.group(2), cache=True)
                m = re.fullmatch(r"live/(screen|window)/(\d+)\.jpg", rest)
                if m:
                    p = app.live_preview(m.group(1), int(m.group(2)))
                    return self._file(p) if p else self._send(404, b"Preview unavailable")
                return self._send(404, b"Not found")
            except KeyError:
                return self._send(404, b"Not found")
            except (ConnectionError, BrokenPipeError):
                pass
            except Exception:
                log.exception("GET %s", self.path)
                try:
                    self._send(500, b"Error")
                except Exception:
                    pass

        def do_POST(self):
            ok, rest = self._route()
            if ok != "ok" or not rest.startswith("api/"):
                return self._send(404, b"Not found")
            length = int(self.headers.get("Content-Length") or 0)
            try:
                args = json.loads(self.rfile.read(length) or b"{}")
                result = app.api.call(rest[4:], args)
                body = json.dumps({"ok": True, "result": result}, default=str).encode()
            except Exception as e:
                if not isinstance(e, (ValueError, KeyError, PermissionError)):
                    log.exception("api %s", rest)
                body = json.dumps({"ok": False, "error": str(e) or e.__class__.__name__}).encode()
            self._send(200, body, "application/json")

        # ----------------------------------------------------------- helpers
        def _send(self, code, body, ctype="text/plain"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _file(self, path, ctype=None, cache=False):
            path = Path(path)
            if not path.is_file():
                return self._send(404, b"Not found")
            size = path.stat().st_size
            ctype = ctype or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            start, end, status = 0, size - 1, 200
            rng = self.headers.get("Range")
            m = re.match(r"bytes=(\d*)-(\d*)", rng or "")
            if m and (m.group(1) or m.group(2)):
                if m.group(1):
                    start = int(m.group(1))
                    if m.group(2):
                        end = min(int(m.group(2)), size - 1)
                else:
                    start = max(0, size - int(m.group(2)))
                status = 206
                if start >= size or start > end:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(end - start + 1))
            if status == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Cache-Control", "max-age=3600" if cache else "no-cache")
            self.end_headers()
            with open(path, "rb") as f:
                f.seek(start)
                left = end - start + 1
                while left > 0:
                    chunk = f.read(min(262144, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)

        def _events(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            q = queue.Queue(maxsize=500)
            with server._lock:
                server.clients.append(q)
            try:
                self.wfile.write(b"retry: 1500\n\n")
                self.wfile.flush()
                while True:
                    server.last_client_seen = time.time()
                    try:
                        msg = q.get(timeout=5)
                        self.wfile.write(f"data: {msg}\n\n".encode())
                    except queue.Empty:
                        self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
            except (ConnectionError, BrokenPipeError, OSError):
                pass
            finally:
                with server._lock:
                    if q in server.clients:
                        server.clients.remove(q)
                server.last_client_seen = time.time()
                self.close_connection = True

    return Handler
