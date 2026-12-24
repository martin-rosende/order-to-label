"""Ship one order. The rule above all others: never pay for two shipments.

Each order has one small record on disk, and it only moves forward:

  sending   written before we ask Correos. If it stays here, we do not know what happened.
  created   Correos gave us a tracking code.
  labelled  the label PDF is saved.
  done      Shopify has the tracking code.

The user can void a shipment that has a code. The record is deleted at the end, so the order can be
shipped again:

  voiding   written before we ask Correos. If it stays here, the label must not be used.
  voided    Correos cancelled it, but Shopify may still have the code.
"""

import hashlib
import json
import os
import re
import secrets
import threading
import time

from app.address import order_problems, parcel_problems
from app.net import Stop

# Correos may still finish a slow request, so "it is not there" only counts after this many seconds.
LATE = 600
# One thing at a time in the whole program: shipping, setting up, changing the screen, closing.
LOCK = threading.Lock()
FIELDS = {"id", "name", "state", "code", "target", "notify", "time", "attempt"}


class Store:
    """Records and labels in a private folder. Records hold no customer data that can be read."""

    def __init__(self, folder):
        self.folder = folder
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)

    def path(self, order_id, kind):
        if not re.fullmatch(r"[0-9]{1,20}", order_id):
            raise Stop("shopify_failed", "Bad order id")
        return self.folder / f"{order_id}.{kind}"

    def read(self, order_id):
        path = self.path(order_id, "json")
        try:
            data, written = path.read_bytes(), path.stat().st_mtime
        except FileNotFoundError:
            return None
        try:
            record = json.loads(data)
        except ValueError:
            record = None
        if isinstance(record, dict) and FIELDS <= record.keys():
            return record
        # A damaged record still proves that somebody tried.
        return {"id": order_id, "name": order_id, "state": "sending", "code": None,
                "target": None, "notify": False, "time": int(written), "attempt": None}

    def all(self):
        # A rejected shipment can remove its record while we read the others.
        return [record for path in self.folder.glob("*.json") if (record := self.read(path.stem))]

    def start(self, record):
        """Create the record. Fails if one exists, even if two programs try at once."""
        path = self.path(record["id"], "json")
        try:
            handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            raise Stop("busy")
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            json.dump(record, file)
            file.flush()
            os.fsync(file.fileno())
        self.sync_folder()

    def save(self, order_id, kind, data):
        """Replace a file in one step, so a crash leaves the old one or the new one."""
        path = self.path(order_id, kind)
        temporary = path.with_name(path.name + ".tmp")
        handle = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(handle, "wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
        self.sync_folder()

    def update(self, record, **changes):
        record.update(changes)
        self.save(record["id"], "json", json.dumps(record).encode())

    def remove(self, order_id):
        self.path(order_id, "json").unlink()

    def forget_labels(self, days=30):
        """Labels hold customer data, so finished ones do not stay for ever. Correos can print them again."""
        for record in self.all():
            try:
                finished = self.path(record["id"], "json").stat().st_mtime
                if record["state"] == "done" and time.time() - finished > days * 86400:
                    self.path(record["id"], "pdf").unlink(missing_ok=True)
            except OSError:
                pass  # somebody has it open, so try again next time
        for path in self.folder.glob("*.pdf.tmp"):  # left by a crash
            try:
                if time.time() - path.stat().st_mtime > days * 86400:
                    path.unlink()
            except OSError:
                pass

    def weights(self):
        try:
            found = json.loads((self.folder / "weights").read_bytes())
        except (OSError, ValueError):
            return {}
        return found if isinstance(found, dict) else {}

    def learn_weight(self, content, grams):
        temporary = self.folder / "weights.tmp"
        try:
            temporary.write_text(json.dumps({**self.weights(), content: grams}), encoding="utf-8")
            os.replace(temporary, self.folder / "weights")
        except OSError:
            pass  # the label is paid and saved, and this is only a help

    def sync_folder(self):
        if os.name == "posix":
            handle = os.open(self.folder, os.O_RDONLY)
            try:
                os.fsync(handle)
            finally:
                os.close(handle)


def valid_code(code):
    return isinstance(code, str) and re.fullmatch(r"[A-Z0-9]{10,30}", code) is not None


def address_mark(order):
    """A short mark that changes when the address in Shopify changes. The address cannot be read from it."""
    return hashlib.sha256(json.dumps(order["shippingAddress"], sort_keys=True).encode()).hexdigest()[:16]


def ship(order_id, parcel, updated_at, notify, attempt, shopify, correos, store, moved=False):
    """Do every step this order still needs. Safe to call again after a failure.

    attempt is the one the page knows about, or None for a new shipment. An old browser tab
    would show another address, or start a shipment when the user only wanted to finish one.
    moved says that the user knows that the address changed after the label was made.
    """
    record = store.read(order_id)
    if (record and record["attempt"]) != attempt:
        raise Stop("busy")
    if record is None:
        record = register(order_id, parcel, updated_at, notify, shopify, correos, store)
    if record["state"] == "sending":
        raise Stop("no_answer")
    if record["state"] in ("voiding", "voided"):
        raise Stop("busy")
    if record["state"] == "created":
        store.save(order_id, "pdf", correos.label(record["code"]))
        store.update(record, state="labelled")
    if record["state"] == "labelled":
        order = shopify.order(order_id)
        if not moved and record.get("address") not in (None, address_mark(order)):
            raise Stop("address_changed")
        # Only a damaged record has no target.
        shopify.add_tracking(order, record["target"] or packed(order), record["code"], record["notify"])
        store.update(record, state="done")
    return record


def packed(order):
    """What goes in the box now. Items added to the order later must not be marked as shipped."""
    waiting = next(f for f in order["fulfillmentOrders"]["nodes"] if f["status"] == "OPEN")
    return {"fulfillmentOrderId": waiting["id"], "fulfillmentOrderLineItems": [
        {"id": item["id"], "quantity": item["remainingQuantity"]}
        for item in waiting["lineItems"]["nodes"] if item["remainingQuantity"]]}


def register(order_id, parcel, updated_at, notify, shopify, correos, store):
    correos.login()  # first, because it is slow and the next check must be fresh
    # The page may be old. Somebody else may have shipped, changed or cancelled the order.
    order = shopify.order(order_id)
    if order["updatedAt"] != updated_at:
        raise Stop("order_changed")
    if order_problems(order) or parcel_problems(parcel):
        raise Stop("has_problems")
    record = {"id": order_id, "name": order["name"], "state": "sending", "code": None,
              "target": packed(order), "address": address_mark(order),
              "notify": notify, "time": int(time.time()), "attempt": secrets.token_hex(8)}
    store.start(record)
    try:
        code = correos.register(order["name"].lstrip("#"), parcel)
    except Stop as stop:
        if stop.code == "rejected":
            store.remove(order_id)
            raise
        raise Stop("no_answer")
    except Exception as error:
        # Any other failure may hide a shipment that exists, so the record stays.
        raise Stop("no_answer", type(error).__name__)
    if not valid_code(code):
        raise Stop("no_answer", "Correos sent no tracking code")
    try:
        store.update(record, state="created", code=code)
    except OSError:
        raise Stop("no_answer", f"The disk failed. Write down this code: {code}")
    return record


def void(order_id, attempt, shopify, correos, store):
    """Cancel the shipment in Correos and take the tracking out of Shopify. Safe to call again after a failure."""
    record = store.read(order_id)
    # A typed code can be of another customer until the user has checked the label and finished.
    if (not record or record["attempt"] != attempt or record["state"] == "sending"
            or record["state"] == "labelled" and record.get("typed")):
        raise Stop("busy")
    if record["state"] != "voided":
        correos.login()  # first, because if it fails nothing has changed
        before = record.get("before") or record["state"]
        store.update(record, state="voiding", before=before)
        try:
            correos.void(record["code"])
        except Stop as stop:
            if stop.code == "void_failed":  # Correos did not do it, so the label is still good
                store.update(record, state=before, before=None)
            raise
        store.update(record, state="voided")
    shopify.remove_tracking(shopify.order(order_id), record["code"])
    store.path(order_id, "pdf").unlink(missing_ok=True)
    store.remove(order_id)


def resolve(order_id, code, attempt, correos, store, wait=LATE):
    """The user looked in Correos and tells us if the shipment exists.

    attempt stops an old browser tab from answering for a newer try. It changes with every answer.
    """
    record = store.read(order_id)
    if record and record["state"] == "labelled" and record.get("typed") and record["attempt"] == attempt and code is None:
        # The label was for another customer. Go back to not knowing, which keeps the order blocked.
        store.update(record, state="sending", code=None, typed=False, attempt=secrets.token_hex(8))
        store.path(order_id, "pdf").unlink(missing_ok=True)
        return record
    if not record or record["state"] != "sending" or record["attempt"] != attempt:
        raise Stop("busy")
    if code is None:
        if time.time() - record["time"] < wait:
            raise Stop("too_soon")
        store.remove(order_id)
        return None
    if not valid_code(code) or any(other["code"] == code for other in store.all()):
        raise Stop("bad_code")
    # Getting the label proves that the code exists. A wrong code changes nothing.
    store.save(order_id, "pdf", correos.label(code))
    store.update(record, state="labelled", code=code, typed=True, attempt=secrets.token_hex(8))
    return record
