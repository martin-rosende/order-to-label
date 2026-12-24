"""The local web server. It listens on this computer only and answers only to its own page."""

import hmac
import json
import os
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from socketserver import TCPServer
from urllib.parse import parse_qs, urlsplit

from app.net import Stop

# The port is fixed on purpose: a second copy cannot start, so two copies never ship the same order.
PORT = 8765
HOSTS = (f"127.0.0.1:{PORT}", f"localhost:{PORT}")
PAGES = Path(__file__).with_name("pages")
FILES = {"/style.css": "text/css; charset=utf-8", "/archivo.woff2": "font/woff2", "/icon.png": "image/png"}


def sign(key, text):
    return hmac.new(key.encode(), text.encode(), "sha256").hexdigest()


class Handler(BaseHTTPRequestHandler):
    timeout = 5  # browsers open spare connections, and closing the program waits for them

    def log_message(self, *args):
        pass  # the address of the page holds its key

    def reply(self, status, body, kind="application/json", policy="default-src 'none'"):
        self.send_response(status)
        for name, value in {
            "Content-Type": kind, "Content-Length": str(len(body)), "Cache-Control": "no-store",
            "Content-Security-Policy": policy + "; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
            "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
            "Cross-Origin-Resource-Policy": "same-origin",
        }.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def reply_json(self, status, data):
        self.reply(status, json.dumps(data).encode())

    def allowed(self, key):
        # Checking Host stops other websites that point their own name at 127.0.0.1.
        return self.headers.get("Host") in HOSTS and hmac.compare_digest(key.encode(), self.server.app.key.encode())

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path in FILES and self.headers.get("Host") in HOSTS:
            return self.reply(200, (PAGES / url.path[1:]).read_bytes(), FILES[url.path])
        if url.path == "/alive" and self.headers.get("Host") in HOSTS:
            # A second copy asks this. Only the program that has the key can answer it.
            return self.reply(200, sign(self.server.app.key, url.query).encode(), "text/plain")
        name = {"/": self.server.app.screen.page, "/intro": "intro.html"}.get(url.path)
        if not name:
            return self.reply(404, b"Not found", "text/plain")
        if not self.allowed(parse_qs(url.query).get("key", [""])[0]):
            return self.reply(403, "Abre order-to-label otra vez para tener un enlace nuevo.".encode(), "text/plain; charset=utf-8")
        nonce = secrets.token_urlsafe(16)
        page = (PAGES / name).read_text(encoding="utf-8")
        page = page.replace("__NONCE__", nonce).replace("__KEY__", self.server.app.key)
        self.reply(200, page.encode(), "text/html; charset=utf-8",
                   f"default-src 'none'; connect-src 'self'; font-src 'self'; img-src 'self'; style-src 'self'; script-src 'nonce-{nonce}'")

    def do_POST(self):
        length = self.headers.get("Content-Length", "")
        known = length.isdecimal() and int(length) <= 65536
        # Read it even if we refuse it. Windows drops the answer when something was not read.
        data = self.rfile.read(int(length)) if known else b""
        if (not self.allowed(self.headers.get("X-Desk-Key", ""))
                or self.headers.get("Origin") != f"http://{self.headers.get('Host')}"):
            return self.reply_json(403, {"error": "forbidden"})
        app = self.server.app
        action = app.actions.get(self.path) or app.screen.actions.get(self.path)
        if not action or not known:
            return self.reply_json(400, {"error": "bad_request"})
        try:
            body = json.loads(data)
        except ValueError:
            body = None
        if not isinstance(body, dict):
            return self.reply_json(400, {"error": "bad_request"})
        self.run(action, body)

    def run(self, action, body):
        try:
            result = action(body)
            if isinstance(result, bytes):
                return self.reply(200, result, "application/pdf")
            return self.reply_json(200, result)
        except Stop as stop:
            error, detail = stop.code, stop.detail
        except Exception as failure:
            error, detail = "unexpected", type(failure).__name__
        # After a failed shipment the page needs to know how far it got.
        record, store = None, self.server.app.screen.store
        if store and "id" in body:
            try:
                record = store.read(str(body["id"]))
            except Stop:
                pass
        self.reply_json(409, {"error": error, "detail": detail, "record": record})


class Server(ThreadingHTTPServer):
    daemon_threads = False  # closing waits for a shipment in progress
    allow_reuse_address = os.name == "posix"  # on Windows it would allow a second copy

    def server_bind(self):
        # The usual one looks up the name of this computer, which can take half a minute.
        TCPServer.server_bind(self)


def open_server(app):
    server = Server(("127.0.0.1", PORT), Handler)
    server.app = app
    return server
