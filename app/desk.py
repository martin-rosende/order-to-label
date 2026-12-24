"""What the shipping desk page can ask for."""

import re
import time

from app.address import PROVINCES, clean_parcel, content_of, item_name, order_problems, parcel_from_order, parcel_problems
from app.net import Stop
from app.shipping import LATE, LOCK, address_mark, resolve, ship, void


class Desk:
    page = "desk.html"
    lock = LOCK

    def __init__(self, shopify, correos, store, demo, store_name, item_grams=0):
        self.shopify, self.correos, self.store = shopify, correos, store
        self.demo = demo
        self.wait = 0 if demo else LATE
        self.store_name = store_name
        self.item_grams = item_grams
        self.seen = {}
        self.actions = {"/api/orders": self.orders, "/api/check": self.check, "/api/connect": self.connect,
                        "/api/ship": self.ship, "/api/void": self.void, "/api/resolve": self.resolve, "/api/label": self.label,
                        "/api/labels": self.labels, "/api/cancel": self.cancel}

    def connect(self, _):
        with self.lock:
            if not self.shopify.login():
                raise Stop("shopify_login")
        return {}

    def cancel(self, _=None):
        self.shopify.cancel_login()
        return {}

    def admin_url(self, order_id):
        return f"https://admin.shopify.com/store/{self.store_name}/orders/{order_id}"

    def orders(self, _):
        orders, more = self.shopify.orders()
        records = {record["id"]: record for record in self.store.all()}
        listed = {order["id"].rsplit("/", 1)[1] for order in orders}
        rows, weights = [], self.store.weights()
        # An unfinished shipment must stay in view, even if the order left Shopify's list.
        for order_id, record in records.items():
            if record["state"] != "done" and order_id not in listed:
                try:
                    orders.append(self.shopify.order(order_id))
                except Stop:  # one order that cannot be read must not hide the rest
                    rows.append({"id": order_id, "name": record["name"], "updatedAt": "", "items": [], "note": "", "chosen": "",
                                 "adminUrl": self.admin_url(order_id), "estimated": False,
                                 "parcel": clean_parcel({}), "record": record, "problems": [], "moved": False})
        for order in orders:
            order_id = order["id"].rsplit("/", 1)[1]
            record = records.get(order_id)
            if record and record["state"] == "done":
                continue
            self.seen[order_id] = order
            parcel = parcel_from_order(order, self.item_grams, weights)
            rows.append({
                "id": order_id, "name": order["name"], "updatedAt": order["updatedAt"],
                "adminUrl": self.admin_url(order_id),
                "estimated": parcel["grams"] > 0 and not int(order["currentTotalWeight"] or 0),
                "note": order["note"] or "", "chosen": (order["shippingLine"] or {}).get("title") or "",
                "items": [{"title": item_name(item), "quantity": item["currentQuantity"]}
                          for item in order["lineItems"]["nodes"] if item["currentQuantity"]],
                "parcel": parcel, "record": record,
                # The paid label has the old address. The user must know before finishing.
                "moved": bool(record) and record.get("address") not in (None, address_mark(order)),
                "problems": order_problems(order) + parcel_problems(parcel),
            })
        month = [r for r in records.values() if r["state"] == "done" and time.time() - r["time"] < 30 * 86400]
        return {"demo": self.demo, "wait": self.wait, "more": more, "provinces": PROVINCES, "orders": rows,
                "month": sorted(month, key=lambda r: -r["time"])}

    def check(self, body):
        order = self.seen.get(str(body.get("id")))
        return {"problems": (order_problems(order) if order else []) + parcel_problems(parcel_of(body))}

    def label(self, body):
        """Return the saved label. bytes are sent as a PDF."""
        order_id = str(body.get("id"))
        record = self.store.read(order_id)
        if not record or record["state"] not in ("labelled", "done"):
            raise Stop("no_label")
        try:
            return self.store.path(order_id, "pdf").read_bytes()
        except FileNotFoundError:
            raise Stop("no_label")

    def labels(self, body):
        """One PDF with several labels, so they print in one go."""
        ids = body.get("ids")
        if not isinstance(ids, list) or len(ids) > 50:
            raise Stop("no_label")
        records = [self.store.read(str(order_id)) for order_id in ids]
        codes = [record["code"] for record in records if record and record["state"] in ("labelled", "done")]
        if not codes or len(codes) != len(ids):
            raise Stop("no_label")
        try:
            pdf = self.correos.label(*codes)
        except Stop as stop:
            if stop.code != "label_failed":
                raise
            pdf = b""
        # Correos leaves out the labels it cannot find and says nothing, so count the pages.
        if len(re.findall(rb"/Type\s*/Page\b", pdf)) != len(codes):
            raise Stop("labels_missing")
        return pdf

    def ship(self, body):
        order_id, parcel = str(body.get("id")), parcel_of(body)
        with self.lock:
            record = ship(order_id, parcel, body.get("updatedAt"), body.get("notify") is True, body.get("attempt"),
                          self.shopify, self.correos, self.store, body.get("moved") is True)
            order = self.seen.get(order_id)
            if body.get("weighed") is True and order and content_of(order):
                self.store.learn_weight(content_of(order), parcel["grams"])
            return {"record": record}

    def void(self, body):
        with self.lock:
            void(str(body.get("id")), body.get("attempt"), self.shopify, self.correos, self.store)
        return {}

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
