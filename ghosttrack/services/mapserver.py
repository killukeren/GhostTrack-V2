"""Serve a generated map on 127.0.0.1 so the browser sends a Referer to the tile server."""
from __future__ import annotations

import threading
import webbrowser
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class _SingleFileHandler(BaseHTTPRequestHandler):
    def __init__(self, *args, file_path: Path, **kwargs):
        self._file = file_path
        super().__init__(*args, **kwargs)

    def do_GET(self):
        port = self.server.server_address[1]
        if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            self.send_error(421)
            return
        if self.path.split("?")[0] not in ("/", "/" + self._file.name):
            self.send_error(404)
            return
        body = self._file.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def start(path: Path) -> tuple[ThreadingHTTPServer, str]:
    handler = partial(_SingleFileHandler, file_path=Path(path))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/{Path(path).name}"


def serve_and_open(path: Path, announce) -> None:
    server, url = start(path)
    try:
        announce(f"Map served at {url}  (local only)")
        if not webbrowser.open(url):
            announce("Could not launch a browser automatically - open the URL above manually.")
        try:
            input("\n Keep this running while you view the map. Press Enter to stop the server ")
        except (KeyboardInterrupt, EOFError):
            pass
    finally:
        server.shutdown()
        server.server_close()
