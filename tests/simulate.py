"""Use the desk at random while everything fails, and check that no order is ever paid twice.

  python3 -m tests.simulate          500 shops, 20,000 actions
  python3 -m tests.simulate 4000     4,000 shops, 160,000 actions
"""

import os
import random
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.address import parcel_from_order
from app.demo import DemoShopify
from app.desk import Desk
from app.net import Stop
from app.shipping import Store

ACTIONS = 40  # for each shop


class Crash(BaseException):
    """The program was killed at this point."""


class BadCorreos:
    def __init__(self, dice):
        self.dice = dice
        self.paid = []  # (order, code)

    def login(self):
        if self.dice.random() < .05:
            raise Stop("login_failed")

    def register(self, reference, parcel):
        luck = self.dice.random()
        if luck < .10:
            raise Stop("rejected")
        if luck < .15:
            raise TimeoutError  # nothing was created
        self.paid.append((reference, f"PKTEST{len(self.paid):08d}"))
        if luck < .25:
            raise TimeoutError  # paid, but the answer was lost
        if luck < .30:
            raise Crash
        return self.paid[-1][1] if luck > .33 else None

    def label(self, *codes):
        luck = self.dice.random()
        if luck < .20:
            raise Stop("label_failed")
        if luck < .24:
            raise Crash
        return b"%PDF"


class BadShopify(DemoShopify):
    def __init__(self, dice):
        super().__init__()
        self.dice = dice
        self.tracked = []

    def add_tracking(self, order, target, code, notify):
        if any(track["number"] == code for sent in order["fulfillments"] for track in sent["trackingInfo"]):
            return
        luck = self.dice.random()
        if luck < .15:
            raise Stop("tracking_failed")
        super().add_tracking(order, target, code, notify)
        self.tracked.append((order["name"].lstrip("#"), code))
        if luck < .25:
            raise Stop("shopify_failed")  # added, but the answer was lost


class BadStore(Store):
    dice = None

    def save(self, order_id, kind, data):
        if self.dice.random() < .03:
            raise OSError("disk full")
        super().save(order_id, kind, data)


def act(dice, shopify, correos, store, desk):
    """One action of the user on one order."""
    order_id = dice.choice(["1001", "1002", "1003"])
    if dice.random() < .05:
        shopify._orders[order_id]["shippingAddress"]["address1"] = f"Calle Nueva {dice.randint(1, 99)}"
    record, order = store.read(order_id), shopify.order(order_id)

    if record and record["state"] == "sending" and dice.random() < .5:
        # The user looks in the Correos account and says what is there.
        found = [code for paid, code in correos.paid if paid == order_id]
        return desk.resolve({"id": order_id, "code": found[0] if found else None, "attempt": record["attempt"]})

    old_tab = dice.random() < .15
    body = {"id": order_id, "updatedAt": order["updatedAt"], "parcel": parcel_from_order(order, 300), "notify": True,
            "attempt": "old" if old_tab else record and record["attempt"], "moved": dice.random() < .5}

    def ship(_):
        try:
            desk.ship(dict(body))
        except (Stop, Crash, OSError):
            pass

    with ThreadPoolExecutor(4) as pool:  # any other error comes out here and stops the simulation
        list(pool.map(ship, range(4 if dice.random() < .2 else 1)))


def check(seed, shopify, correos, store):
    where = f"shop {seed}: {correos.paid}"
    assert max(Counter(order for order, _ in correos.paid).values(), default=0) <= 1, f"paid twice, {where}"
    assert all(store.read(order) for order, _ in correos.paid), f"paid and forgotten, {where}"
    for record in store.all():
        shipment = record["id"], record["code"]
        assert record["state"] == "sending" or shipment in correos.paid, f"code lost, {where}"
        assert record["state"] != "done" or shipment in shopify.tracked, f"finished without tracking, {where}"
    assert set(shopify.tracked) <= set(correos.paid), f"wrong tracking code, {where}"
    assert len(shopify.tracked) == len(set(shopify.tracked)), f"tracking added twice, {where}"


def simulate(shops):
    paid = done = 0
    for seed in range(shops):
        dice = random.Random(seed)
        with tempfile.TemporaryDirectory() as folder:
            shopify, correos, store = BadShopify(dice), BadCorreos(dice), BadStore(Path(folder) / "records")
            store.dice = dice
            desk = Desk(shopify, correos, store, False, "shop", 300)
            desk.wait = 0  # do not wait ten minutes before "it is not there"
            for _ in range(ACTIONS):
                try:
                    act(dice, shopify, correos, store, desk)
                except (Stop, Crash, OSError):
                    pass
                check(seed, shopify, correos, store)
            paid += len(correos.paid)
            done += sum(record["state"] == "done" for record in store.all())
    assert done > shops, "almost nothing was shipped, so this proves nothing"
    return f"{shops * ACTIONS:,} actions, {paid:,} orders paid once, 0 paid twice, {done:,} finished"


if __name__ == "__main__":
    os.fsync = lambda file: None  # nothing here needs to survive a power cut
    print(simulate(int(sys.argv[1]) if len(sys.argv) > 1 else 500))
