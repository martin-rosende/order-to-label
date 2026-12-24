"""The local page. It listens on this computer only and answers only to its own page."""

import hmac
import json
import os
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from address import PROVINCES, clean_parcel, order_problems, parcel_from_order, parcel_problems
from net import Stop
from shipping import LATE, resolve, ship

# The port is fixed on purpose: a second copy cannot start, so two copies never ship the same order.
PORT = 8765
HOSTS = (f"127.0.0.1:{PORT}", f"localhost:{PORT}")


class Desk:
    page = Path(__file__).with_name("desk.html")

    def __init__(self, shopify, correos, store, demo, store_name, item_grams=0):
        self.shopify, self.correos, self.store = shopify, correos, store
        self.demo = demo
        self.wait = 0 if demo else LATE
        self.store_name = store_name
        self.item_grams = item_grams
        self.key = secrets.token_urlsafe(32)
        self.lock = threading.Lock()
        self.seen = {}
        self.actions = {"/api/orders": self.orders, "/api/check": self.check, "/api/connect": self.connect,
                        "/api/ship": self.ship, "/api/resolve": self.resolve}

    def connect(self, _):
        with self.lock:
            if not self.shopify.login():
                raise Stop("shopify_login")
        return {}

    def admin_url(self, order_id):
        return f"https://admin.shopify.com/store/{self.store_name}/orders/{order_id}"

    def orders(self, _):
        orders, more = self.shopify.orders()
        records = {record["id"]: record for record in self.store.all()}
        listed = {order["id"].rsplit("/", 1)[1] for order in orders}
        rows = []
        # An unfinished shipment must stay in view, even if the order left Shopify's list.
        for order_id, record in records.items():
            if record["state"] != "done" and order_id not in listed:
                try:
                    orders.append(self.shopify.order(order_id))
                except Stop:  # one order that cannot be read must not hide the rest
                    rows.append({"id": order_id, "name": record["name"], "updatedAt": "", "items": [],
                                 "adminUrl": self.admin_url(order_id), "estimated": False,
                                 "parcel": clean_parcel({}), "record": record, "problems": []})
        for order in orders:
            order_id = order["id"].rsplit("/", 1)[1]
            record = records.get(order_id)
            if record and record["state"] == "done":
                continue
            self.seen[order_id] = order
            parcel = parcel_from_order(order, self.item_grams)
            rows.append({
                "id": order_id, "name": order["name"], "updatedAt": order["updatedAt"],
                "adminUrl": self.admin_url(order_id),
                "estimated": parcel["grams"] > 0 and not int(order["currentTotalWeight"] or 0),
                "items": [{"title": " · ".join(filter(None, (item["title"], item["variantTitle"]))),
                           "quantity": item["currentQuantity"]}
                          for item in order["lineItems"]["nodes"] if item["currentQuantity"]],
                "parcel": parcel, "record": record,
                "problems": order_problems(order) + parcel_problems(parcel),
            })
        today = [r for r in records.values() if r["state"] == "done" and time.time() - r["time"] < 86400]
        return {"demo": self.demo, "wait": self.wait, "more": more, "provinces": PROVINCES, "orders": rows,
                "today": sorted(today, key=lambda r: -r["time"])}

    def check(self, body):
        order = self.seen.get(str(body.get("id")))
        return {"problems": (order_problems(order) if order else []) + parcel_problems(parcel_of(body))}

    def ship(self, body):
        with self.lock:
            return {"record": ship(str(body.get("id")), parcel_of(body), body.get("updatedAt"),
                                   body.get("notify") is True, self.shopify, self.correos, self.store)}

    def resolve(self, body):
        # The code must be sent, even as null. A missing one must never mean "it is not there".
        if "code" not in body:
            raise Stop("bad_code")
        code = body["code"]
        with self.lock:
            return {"record": resolve(str(body.get("id")),
                                      code if code is None else "".join(str(code).split()).upper(),
                                      body.get("attempt"), self.correos, self.store, self.wait)}


def parcel_of(body):
    raw = body.get("parcel")
    return clean_parcel(raw if isinstance(raw, dict) else {})


class Handler(BaseHTTPRequestHandler):
    timeout = 60

    def log_message(self, *args):
        pass  # the address of the page holds its key

    def reply(self, status, body, kind="application/json", policy="default-src 'none'"):
        self.send_response(status)
        for name, value in {
            "Content-Type": kind, "Content-Length": str(len(body)), "Cache-Control": "no-store",
            "Content-Security-Policy": policy + "; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
            "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
        }.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def reply_json(self, status, data):
        self.reply(status, json.dumps(data).encode())

    def allowed(self, key):
        # Checking Host stops other websites that point their own name at 127.0.0.1.
        return self.headers.get("Host") in HOSTS and hmac.compare_digest(key.encode(), self.server.desk.key.encode())

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path == "/":
            if not self.allowed(parse_qs(url.query).get("key", [""])[0]):
                return self.reply(403, b"Open the link shown in the terminal.", "text/plain")
            nonce = secrets.token_urlsafe(16)
            page = self.server.desk.page.read_text(encoding="utf-8")
            page = page.replace("__NONCE__", nonce).replace("__KEY__", self.server.desk.key)
            return self.reply(200, page.encode(), "text/html; charset=utf-8",
                              f"default-src 'none'; connect-src 'self'; script-src 'nonce-{nonce}'; "
                              f"style-src 'nonce-{nonce}'")
        if not self.allowed(self.headers.get("X-Desk-Key", "")):
            return self.reply_json(403, {"error": "forbidden"})
        if url.path in ("/api/orders", "/api/state") and url.path in self.server.desk.actions:
            return self.run(url.path, {})
        if url.path.startswith("/api/label/") and self.server.desk.store:
            try:
                return self.reply(200, self.server.desk.store.path(url.path[11:], "pdf").read_bytes(), "application/pdf")
            except (Stop, FileNotFoundError):
                pass
        self.reply_json(404, {"error": "not_found"})

    def do_POST(self):
        length = self.headers.get("Content-Length", "")
        if (not self.allowed(self.headers.get("X-Desk-Key", ""))
                or self.headers.get("Origin") != f"http://{self.headers.get('Host')}"):
            return self.reply_json(403, {"error": "forbidden"})
        if self.path not in self.server.desk.actions or not length.isdecimal() or int(length) > 65536:
            return self.reply_json(400, {"error": "bad_request"})
        try:
            body = json.loads(self.rfile.read(int(length)))
        except ValueError:
            body = None
        if not isinstance(body, dict):
            return self.reply_json(400, {"error": "bad_request"})
        self.run(self.path, body)

    def run(self, path, body):
        try:
            return self.reply_json(200, self.server.desk.actions[path](body))
        except Stop as stop:
            error, detail = stop.code, stop.detail
        except Exception as failure:
            error, detail = "unexpected", type(failure).__name__
        record = None
        if path in ("/api/ship", "/api/resolve"):
            try:
                record = self.server.desk.store.read(str(body.get("id")))
            except Stop:
                pass
        self.reply_json(409, {"error": error, "detail": detail, "record": record})


class Server(ThreadingHTTPServer):
    daemon_threads = False  # closing waits for a shipment in progress
    allow_reuse_address = os.name == "posix"  # on Windows it would allow a second copy


def open_server(desk):
    server = Server(("127.0.0.1", PORT), Handler)
    server.desk = desk  # the setup page replaces itself with the desk here
    return server
