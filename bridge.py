"""Local bridge between the Hauler app and the Studio plugin.

Listens on 127.0.0.1 only and requires a secret token, so other programs
and websites can't talk to it.
"""
import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import hauler

PORT = 38741
MAX_BODY = 5 * 1024 * 1024


class Bridge:
    def __init__(self, token, on_scan, version="0"):
        self.token = token
        self.on_scan = on_scan
        self.version = version
        self.lock = threading.Lock()
        self.state = {"status": "idle", "done": 0, "total": 0, "failed": 0, "mapping": {}}
        self.server = None

    def update(self, **kw):
        with self.lock:
            self.state.update(kw)

    def add_mapping(self, old, new):
        with self.lock:
            self.state["mapping"][old] = new

    def add_failed(self):
        with self.lock:
            self.state["failed"] += 1

    def snapshot(self):
        with self.lock:
            return json.loads(json.dumps(self.state))

    def start(self) -> bool:
        try:
            self.server = ThreadingHTTPServer(("127.0.0.1", PORT), _handler(self))
        except OSError:
            return False
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return True

    def stop(self):
        if self.server:
            self.server.shutdown()


def _handler(bridge):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, code, obj):
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _authed(self):
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
            if host not in ("127.0.0.1", "localhost"):
                self._send(403, {"error": "bad host"})
                return False
            tok = self.headers.get("X-Hauler-Token", "")
            if not secrets.compare_digest(tok.encode("utf-8", "ignore"), bridge.token.encode()):
                self._send(401, {"error": "bad token"})
                return False
            return True

        def do_GET(self):
            if not self._authed():
                return
            if self.path == "/ping":
                self._send(200, {"ok": True, "version": bridge.version})
            elif self.path == "/status":
                s = bridge.snapshot()
                s.pop("mapping")
                self._send(200, s)
            elif self.path == "/mapping":
                self._send(200, {"mapping": bridge.snapshot()["mapping"]})
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self):
            if not self._authed():
                return
            if self.path != "/scan":
                return self._send(404, {"error": "not found"})
            try:
                n = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                n = 0
            if n <= 0 or n > MAX_BODY:
                return self._send(413, {"error": "bad size"})
            assets = hauler.parse_assets(self.rfile.read(n).decode("utf-8", "ignore"))
            bridge.on_scan(assets)
            self._send(200, {"ok": True, "count": len(assets)})

    return H
