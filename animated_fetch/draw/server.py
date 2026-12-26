"""Serves the drawing page to this computer only, and saves what it sends.

Other websites open in the same browser must not be able to read or change drawings, so every
``/api/`` request needs the random token from the link, and the host name must be a local one.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
import threading
from collections.abc import Mapping
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .. import drawing, gif
from ..drawing import MAX_BYTES, SUFFIX, DrawingError
from ..scene import name_is_taken

HERE = Path(__file__).parent
PAGES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/editor.css": ("editor.css", "text/css; charset=utf-8"),
    "/editor.js": ("editor.js", "text/javascript; charset=utf-8"),
    "/model.js": ("model.js", "text/javascript; charset=utf-8"),
}
HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'self'; img-src 'self' blob:; frame-ancestors 'none'",
}


class Refused(Exception):
    def __init__(self, status: int, message: str, **extra: str) -> None:
        super().__init__(message)
        self.status, self.extra = status, extra


class DrawServer(ThreadingHTTPServer):
    def __init__(self, name: str, preview_rows: int) -> None:
        super().__init__(("127.0.0.1", 0), Handler)
        self.name, self.preview_rows = name, preview_rows
        self.path = drawing.drawing_path(name)
        self.token = secrets.token_urlsafe(24)
        self.saving = threading.Lock()
        self.url = f"http://127.0.0.1:{self.server_address[1]}/?t={self.token}"

    def handle_error(self, request, client_address) -> None:
        """A browser that closes a connection early is normal; keep the terminal clean."""
        if not isinstance(sys.exception(), OSError):
            super().handle_error(request, client_address)

    def read(self) -> tuple[bytes | None, str]:
        """The saved file and a fingerprint that tells versions apart."""
        try:
            data = self.path.read_bytes()
        except FileNotFoundError:
            return None, "none"
        return data, hashlib.sha256(data).hexdigest()

    def start(self) -> dict[str, Any]:
        data, revision = self.read()
        if data is not None:
            drawing.parse(data)
        examples = {path.name.removesuffix(SUFFIX): json.loads(path.read_bytes())
                    for path in sorted((HERE / "examples").glob(f"*{SUFFIX}"))}
        return {"name": self.name, "rows": self.preview_rows, "drawing": None if data is None else json.loads(data),
                "revision": revision, "examples": examples}

    def save(self, data: bytes, revision: str | None) -> dict[str, Any]:
        with self.saving:
            current = self.read()[1]
            if revision != current:
                raise Refused(409, "this drawing changed in another window", revision=current)
            drawing.save(self.path, data)
        return {"revision": hashlib.sha256(data).hexdigest()}


class Handler(BaseHTTPRequestHandler):
    server: DrawServer
    timeout = 30

    def log_message(self, format: str, *args: Any) -> None:
        pass

    def do_GET(self) -> None:
        self._answer("GET")

    def do_PUT(self) -> None:
        self._answer("PUT")

    def do_POST(self) -> None:
        self._answer("POST")

    def _answer(self, method: str) -> None:
        try:
            self._send(200, *self._route(method, urlsplit(self.path).path))
        except Refused as exc:
            self._send_error(exc.status, str(exc), exc.extra)
        except DrawingError as exc:
            self._send_error(400, str(exc))
        except ConnectionError:
            raise                       # the browser has gone; there is nobody to answer
        except OSError as exc:
            self._send_error(500, exc.strerror or str(exc))

    def _route(self, method: str, path: str) -> tuple[bytes, str]:
        if urlsplit(f"//{self.headers.get('Host', '')}").hostname not in ("127.0.0.1", "localhost"):
            raise Refused(403, "this page only works on this computer")
        if method == "GET" and path in PAGES:
            file, kind = PAGES[path]
            return (HERE / "web" / file).read_bytes(), kind
        if method == "GET" and path == "/favicon.ico":
            cat = drawing.load(HERE / "examples" / f"blinking-cat{SUFFIX}")
            return gif.encode(replace(cat, frames=cat.frames[:1]), zoom=1), "image/gif"
        if (method, path) not in (("GET", "/api/start"), ("PUT", "/api/drawing"), ("POST", "/api/gif")):
            raise Refused(404, "not found")
        token = self.headers.get("X-Draw-Token", "")
        if not secrets.compare_digest(token.encode("utf-8", "replace"), self.server.token.encode()):
            raise Refused(403, "open the page with the link shown in the terminal")
        if method == "GET":
            return self._json(self.server.start())
        body = self._body()
        if method == "PUT":
            return self._json(self.server.save(body, self.headers.get("X-Revision")))
        return gif.encode(drawing.parse(body)), "image/gif"

    def _body(self) -> bytes:
        length = self.headers.get("Content-Length", "")
        if not (length.isascii() and length.isdigit()):
            raise Refused(400, "missing Content-Length")
        if int(length) > MAX_BYTES:
            raise Refused(413, "too large to be a drawing")
        return self.rfile.read(int(length))

    @staticmethod
    def _json(value: Any) -> tuple[bytes, str]:
        return json.dumps(value).encode(), "application/json"

    def _send_error(self, status: int, message: str, extra: Mapping[str, str] | None = None) -> None:
        self._send(status, *self._json({"error": message, **(extra or {})}))

    def _send(self, status: int, body: bytes, kind: str) -> None:
        self.send_response(status)
        for key, value in {**HEADERS, "Content-Type": kind, "Content-Length": str(len(body))}.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)


def make_server(name: str, preview_rows: int) -> DrawServer:
    return DrawServer(name, preview_rows)


def should_open_browser(env: Mapping[str, str], platform: str) -> bool:
    """Without a desktop, Python would start a text browser inside the terminal."""
    if env.get("SSH_CONNECTION"):
        return False
    return not platform.startswith("linux") or bool(env.get("DISPLAY") or env.get("WAYLAND_DISPLAY"))


def open_browser(url: str) -> None:
    """Open the page from a separate process: some browsers make Python wait until they are closed,
    and Ctrl+C in this terminal must not close the browser."""
    subprocess.Popen([sys.executable, "-I", "-m", "webbrowser", url], start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def run(name: str) -> int:
    path = drawing.drawing_path(name)
    if name_is_taken(name):
        raise DrawingError(f"another scene is already called {name!r}; choose a different name")
    if path.exists():
        drawing.load(path)              # refuse now rather than replace a file we cannot read
    server = make_server(name, max(1, shutil.get_terminal_size((80, 24)).lines - 1))
    print(f"Drawing {name}: {server.url}\nIt saves by itself. Press Ctrl+C when you are done.\n"
          f"Play it with:  animated-fetch --art {name}", flush=True)
    try:
        if should_open_browser(os.environ, sys.platform):
            open_browser(server.url)
        server.serve_forever()
    except KeyboardInterrupt:
        print()
    with server.saving:                 # let a save that has started finish
        server.server_close()
    return 0
