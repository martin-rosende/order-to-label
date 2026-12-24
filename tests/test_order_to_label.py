import base64
import contextlib
import hashlib
import http.client
import io
import json
import os
import socket
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

import order_to_label
from app import correos, setup, shopify
from app.address import PROVINCES, clean_parcel, order_problems, parcel_from_order, parcel_problems, split_street
from app.demo import DemoCorreos, DemoShopify
from app.desk import Desk
from app.net import Stop
from app.server import HOSTS, open_server
from app.shipping import Store, packed, resolve, ship, void
from order_to_label import App

SETTINGS = {
    "CORREOS_CLIENT_ID": "c", "CORREOS_CLIENT_SECRET": "d", "CORREOS_PORTAL_CLIENT_ID": "e",
    "CORREOS_PORTAL_CLIENT_SECRET": "f", "CORREOS_CLIENTE": "1", "CORREOS_CONTRATO": "2",
    "CORREOS_ETIQUETADOR": "TEST", "SENDER_NAME": "Shop", "SENDER_STREET": "Calle Inventada",
    "SENDER_NUMBER": "1", "SENDER_CITY": "Madrid", "SENDER_POSTCODE": "28001",
    "SENDER_PHONE": "600000000", "SENDER_EMAIL": "shop@example.com",
}
real = subprocess.Popen
CODE = "PKTEST0000000000001"


def codes(problems):
    return [p["code"] for p in problems]


class AddressTest(unittest.TestCase):
    def test_split_street(self):
        for line1, line2, expected in (
            ("Calle Mayor 12", "2 B", ("Calle Mayor", "12", "2 B")),
            ("Calle Mayor, nº 12, 2º B", "", ("Calle Mayor", "12", "2º B")),
            ("Calle Mayor 12-B, 3º A", "", ("Calle Mayor", "12-B", "3º A")),
            ("Calle Mayor 14 bis", "", ("Calle Mayor", "14 bis", "")),
            ("Calle Mayor 12-14, 1º", "", ("Calle Mayor", "12-14", "1º")),
            ("Calle 2 de Mayo 5", "", ("Calle 2 de Mayo", "5", "")),
            ("Avinguda 9 d'Octubre 14", "", ("Avinguda 9 d'Octubre", "14", "")),
            ("Carrer de Balmes 45, 3r 2a", "", ("Carrer de Balmes", "45", "3r 2a")),
            ("Camino del Río s/n, Nave 3", "", ("Camino del Río", "s/n", "Nave 3")),
            ("Ctra. N 340 km 12, Nave 2", "", ("Ctra. N 340", "km 12", "Nave 2")),
            ("Plaza España", "7, 2ºB", ("Plaza España", "7", "2ºB")),
            ("Paseo de Gracia", "Piso 3, 2ª", ("Paseo de Gracia", "", "Piso 3, 2ª")),
            ("Calle Mayor", "", ("Calle Mayor", "", "")),
            ("Calle Mayor", "14 bis", ("Calle Mayor", "14 bis", "")),
            # Floor 3, door B: the street number is missing, and the page must say so.
            ("Calle Mayor", "3 B", ("Calle Mayor", "", "3 B")),
            ("Calle  Mayor", "3  B", ("Calle Mayor", "", "3 B")),
            ("Calle Mayor", "3B, timbre 2", ("Calle Mayor", "", "3B, timbre 2")),
        ):
            with self.subTest(line1):
                self.assertEqual(split_street(line1, line2), expected)

    def test_demo_orders(self):
        found = {o["name"]: codes(order_problems(o) + parcel_problems(parcel_from_order(o, 300)))
                 for o in DemoShopify().orders()[0]}
        self.assertEqual(found, {"#1001": [], "#1002": [], "#1003": [], "#1004": ["province_mismatch"],
                                 "#1005": ["missing"], "#1006": ["customs"], "#1007": []})

    def test_weight(self):
        order = DemoShopify().order("1002")
        self.assertEqual(parcel_from_order(order, 300)["grams"], 600)
        self.assertEqual(codes(parcel_problems(parcel_from_order(order))), ["weight"])
        self.assertEqual(parcel_from_order(DemoShopify().order("1001"), 300)["grams"], 450)

    def test_learns_the_weight(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        client, store = DemoShopify(), Store(Path(folder.name))
        for order in client._orders.values():  # no weights in Shopify
            order["currentTotalWeight"] = "0"
        two = client._orders["1002"]["lineItems"]
        client._orders["1003"]["lineItems"] = two
        client._orders["1004"]["lineItems"] = {**two, "nodes": [{**two["nodes"][0], "currentQuantity": 10}]}
        client._orders["1005"]["lineItems"] = {**two, "nodes": two["nodes"] + client._orders["1001"]["lineItems"]["nodes"]}
        client._orders["1007"]["lineItems"] = {**two, "nodes": [{**two["nodes"][0], "sku": "another"}]}
        service = mock.Mock(**{"register.side_effect": [f"PKTEST{i:013d}" for i in range(9)], "label.return_value": b"%PDF"})
        desk = Desk(client, service, store, False, "shop", 300)

        def grams():
            return [row["parcel"]["grams"] for row in desk.orders({})["orders"] if row["id"] in ("1003", "1004", "1005", "1007")]

        def send(order_id, weight, weighed):
            row = next(row for row in desk.orders({})["orders"] if row["id"] == order_id)
            desk.ship({**row, "parcel": {**row["parcel"], "grams": weight}, "attempt": None, "weighed": weighed})

        self.assertEqual(grams(), [600, 3000, 900, 600])
        send("1001", 300, False)  # nobody weighed it, so there is nothing to learn
        self.assertEqual(store.weights(), {})
        send("1002", 500, True)
        # Only the same product in the same quantity. The box also weighs, so ten are not five times two.
        self.assertEqual(grams(), [500, 3000, 900, 600])
        (store.folder / "weights").write_text("[broken")
        self.assertEqual(grams(), [600, 3000, 900, 600])
        (store.folder / "weights").unlink()
        (store.folder / "weights").mkdir()
        send("1003", 500, True)  # it cannot be saved, but the label is fine
        self.assertEqual(store.read("1003")["state"], "done")

    def test_parcel_problems(self):
        good = parcel_from_order(DemoShopify().order("1001"))
        for change, expected in (
            ({"postcode": "2800"}, "postcode"), ({"postcode": "53001"}, "postcode"), ({"postcode": "00001"}, "postcode"),
            ({"province": "B"}, "province_mismatch"), ({"phone": "123"}, "phone"), ({"grams": 0}, "weight"),
            ({"grams": 30001}, "weight"), ({"name": ""}, "missing"), ({"service": "other"}, "missing"),
            ({"postcode": "52001", "province": "ML"}, "customs"), ({"complement": "x" * 101}, "too_long"),
        ):
            with self.subTest(change):
                self.assertEqual(codes(parcel_problems({**good, **change})), [expected])
        self.assertEqual(len(PROVINCES), 52)
        # A long text must be shown as a problem. Cutting it could lose the floor and the door.
        self.assertTrue(clean_parcel({"complement": "x" * 150 + " 3 B"})["complement"].endswith("3 B"))

    def test_order_problems(self):
        address = DemoShopify().order("1001")["shippingAddress"]
        one = {"pageInfo": {"hasNextPage": False}}
        closed = {"id": "x", "status": "SCHEDULED", "deliveryMethod": None}
        opened = {"id": "x", "status": "OPEN", "deliveryMethod": None}
        for change, expected in (
            ({"cancelledAt": "2026-01-01"}, "cancelled"), ({"displayFinancialStatus": "PENDING"}, "unpaid"),
            ({"displayFulfillmentStatus": "FULFILLED"}, "not_waiting"), ({"shippingAddress": None}, "no_address"),
            ({"shippingAddress": {**address, "countryCodeV2": "PT"}}, "country"),
            ({"lineItems": {**DemoShopify().order("1001")["lineItems"], "pageInfo": {"hasNextPage": True}}}, "too_big"),
            ({"fulfillmentOrders": {**one, "nodes": [closed]}}, "not_waiting"),
            ({"fulfillmentOrders": {**one, "nodes": [opened, opened]}}, "many_locations"),
        ):
            with self.subTest(expected):
                self.assertEqual(codes(order_problems({**DemoShopify().order("1001"), **change})), [expected])


class ShippingTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(Path(folder.name) / "shipments")
        self.shopify = DemoShopify()
        self.correos = mock.Mock()
        self.correos.register.return_value = CODE
        self.correos.label.return_value = b"%PDF"

    def ship(self, order_id="1001", **changes):
        order = self.shopify.order(order_id)
        return ship(order_id, {**parcel_from_order(order, 300), **changes}, order["updatedAt"], True,
                    self.attempt(order_id), self.shopify, self.correos, self.store)

    def attempt(self, order_id):
        return (self.store.read(order_id) or {}).get("attempt")

    def fails(self, code, *args, **changes):
        with self.assertRaises(Stop) as caught:
            self.ship(*args, **changes)
        self.assertEqual(caught.exception.code, code)

    def test_ships_once(self):
        self.assertEqual(self.ship()["state"], "done")
        self.assertEqual(self.ship()["code"], CODE)
        self.correos.register.assert_called_once()
        self.assertEqual(self.shopify.order("1001")["fulfillments"], [{"id": CODE, "status": "SUCCESS", "trackingInfo": [{"number": CODE}]}])

    def test_no_answer_never_repeats(self):
        for answer in (TimeoutError(), KeyError("shipments"), Stop("unexpected"), "bad"):
            with self.subTest(repr(answer)):
                self.correos.register.reset_mock()
                self.correos.register.side_effect = [answer]
                self.fails("no_answer")
                self.fails("no_answer")
                self.correos.register.assert_called_once()
                resolve("1001", None, self.store.read("1001")["attempt"], self.correos, self.store, wait=0)

    def test_closed_while_waiting(self):
        self.correos.register.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            self.ship()
        self.fails("no_answer")

    def test_rejected_can_be_fixed(self):
        self.correos.register.side_effect = [Stop("rejected"), CODE]
        self.fails("rejected")
        self.assertEqual(self.ship()["state"], "done")

    def test_resumes_without_a_second_shipment(self):
        self.correos.label.side_effect = [Stop("label_failed"), b"%PDF"]
        self.fails("label_failed")
        with mock.patch.object(self.shopify, "add_tracking", side_effect=Stop("tracking_failed")):
            self.fails("tracking_failed")
        self.assertEqual(self.ship()["state"], "done")
        self.correos.register.assert_called_once()

    def test_nothing_is_created_for_a_bad_order(self):
        self.fails("has_problems", street="")
        self.fails("has_problems", "1006")
        with self.assertRaises(Stop):
            ship("1001", {}, "an older version", True, None, self.shopify, self.correos, self.store)
        self.correos.register.assert_not_called()

    def test_resolve(self):
        self.ship("1002")
        self.correos.register.side_effect = TimeoutError
        self.fails("no_answer")
        now = self.store.read("1001")["attempt"]
        for code, attempt, expected in ((None, now, "too_soon"), (CODE, now, "bad_code"),
                                        ("../x", now, "bad_code"), (None, "old tab", "busy")):
            with self.assertRaises(Stop) as caught:
                resolve("1001", code, attempt, self.correos, self.store)
            self.assertEqual(caught.exception.code, expected)
        self.correos.label.side_effect = [Stop("label_failed"), b"%PDF"]
        self.assertRaises(Stop, resolve, "1001", "PKTEST0000000000003", now, self.correos, self.store)
        self.assertEqual(self.store.read("1001")["state"], "sending")
        self.assertEqual(resolve("1001", "PKTEST0000000000002", now, self.correos, self.store)["state"], "labelled")
        # The wrong label can be undone, but the order stays blocked.
        self.correos.label.side_effect = None
        typed = self.attempt("1001")
        self.assertRaises(Stop, resolve, "1001", None, now, self.correos, self.store)
        self.assertEqual(resolve("1001", None, typed, self.correos, self.store, wait=0)["state"], "sending")
        self.assertFalse(self.store.path("1001", "pdf").exists())  # it was the label of another customer
        self.store.save("1001", "pdf", b"%PDF")  # as if the program closed before deleting it
        self.assertRaises(Stop, Desk(self.shopify, self.correos, self.store, False, "x").label, {"id": "1001"})
        # The same click in a second tab must not unlock the order.
        self.assertRaises(Stop, resolve, "1001", None, typed, self.correos, self.store, wait=0)
        self.fails("no_answer")
        resolve("1001", "PKTEST0000000000002", self.attempt("1001"), self.correos, self.store)
        self.assertEqual(self.ship()["code"], "PKTEST0000000000002")
        self.assertRaises(Stop, resolve, "1001", None, self.attempt("1001"), self.correos, self.store)

    def test_old_tab(self):
        order = self.shopify.order("1001")
        call = [parcel_from_order(order), order["updatedAt"], True]
        for attempt, exists in (("old", False), (None, True), ("old", True)):
            with self.subTest(attempt=attempt, exists=exists), self.assertRaises(Stop) as caught:
                if exists and not self.store.read("1001"):
                    self.ship()
                ship("1001", *call, attempt, self.shopify, self.correos, self.store)
            self.assertEqual(caught.exception.code, "busy")
        self.correos.register.assert_called_once()

    def void(self, attempt=None):
        return void("1001", attempt or self.attempt("1001"), self.shopify, self.correos, self.store)

    def test_void(self):
        self.ship()
        self.assertRaises(Stop, self.void, "old tab")
        self.correos.void.assert_not_called()
        self.correos.void.side_effect = [Stop("void_failed"), Stop("void_unknown"), Stop("void_failed"), Stop("void_unknown"), None]
        for expected in ("done", "voiding", "done", "voiding"):
            self.assertRaises(Stop, self.void)
            self.assertEqual(self.store.read("1001")["state"], expected)
        self.fails("busy")  # the label may be cancelled already
        self.correos.login.side_effect = Stop("login_failed")
        self.assertRaises(Stop, self.void)
        self.assertEqual(self.store.read("1001")["state"], "voiding")  # a bad login proves nothing about before
        self.correos.login.side_effect = None
        with mock.patch.object(self.shopify, "remove_tracking", side_effect=Stop("untrack_failed")):
            self.assertRaises(Stop, self.void)
        self.assertEqual(self.store.read("1001")["state"], "voided")
        self.fails("busy")  # not again until Shopify knows it
        desk = Desk(self.shopify, self.correos, self.store, False, "shop")
        self.assertRaises(Stop, desk.label, {"id": "1001"})
        self.assertRaises(Stop, desk.labels, {"ids": ["1001"]})
        self.assertEqual(desk.void({"id": "1001", "attempt": self.attempt("1001")}), {})
        self.assertEqual(self.correos.void.call_count, 5)  # Correos is not asked again
        self.assertIsNone(self.store.read("1001"))
        self.assertFalse(self.store.path("1001", "pdf").exists())
        self.correos.register.return_value = CODE[:-1] + "2"
        self.assertEqual(self.ship()["code"], CODE[:-1] + "2")
        self.assertEqual([sent["status"] for sent in self.shopify.order("1001")["fulfillments"]], ["CANCELLED", "SUCCESS"])

    def test_void_needs_a_sure_code(self):
        self.correos.register.side_effect = TimeoutError
        self.fails("no_answer")
        self.assertRaises(Stop, self.void)
        # A typed code may be of another customer until the user has seen the label.
        resolve("1001", CODE, self.attempt("1001"), self.correos, self.store)
        self.assertRaises(Stop, self.void)
        self.correos.void.assert_not_called()

    def test_damaged_record_blocks(self):
        self.store.path("1001", "json").write_text("")
        self.fails("no_answer")
        # Nobody knows when it was sent, so the wait starts when the file was written.
        self.assertRaises(Stop, resolve, "1001", None, None, self.correos, self.store)
        for data in (b"null", b'{"id": "1002"}', b"\xff"):
            self.store.path("1002", "json").write_bytes(data)
            self.fails("no_answer", "1002")
        self.correos.register.assert_not_called()
        # The user finds the code in Correos, and the order can still be finished.
        resolve("1001", CODE, None, self.correos, self.store)
        self.assertEqual(self.ship()["state"], "done")

    def test_a_record_that_goes_away_while_listing(self):
        self.ship()
        with mock.patch.object(self.store, "read", return_value=None):
            self.assertEqual(self.store.all(), [])

    def test_address_changed_after_paying(self):
        self.correos.label.side_effect = [Stop("label_failed"), b"%PDF"]
        self.fails("label_failed")
        desk = Desk(self.shopify, self.correos, self.store, False, "shop")
        self.assertFalse(desk.orders({})["orders"][0]["moved"])
        self.shopify._orders["1001"]["shippingAddress"]["address1"] = "Calle Nueva 9"
        self.assertTrue(desk.orders({})["orders"][0]["moved"])
        self.fails("address_changed")
        order = {"id": "1001", "attempt": self.attempt("1001"), "moved": True}
        self.assertEqual(desk.ship(order)["record"]["state"], "done")
        self.correos.register.assert_called_once()

    def test_old_labels_are_deleted(self):
        self.ship()
        self.correos.label.side_effect = [b"%PDF"]
        self.correos.register.return_value = CODE[:-1] + "2"
        with mock.patch.object(self.shopify, "add_tracking", side_effect=Stop("tracking_failed")):
            self.fails("tracking_failed", "1002")
        half = self.store.folder / "1003.pdf.tmp"  # a crash while saving leaves this
        half.write_bytes(b"%PDF")
        self.store.forget_labels()
        self.assertTrue(self.store.path("1001", "pdf").exists() and half.exists())
        self.store.forget_labels(days=-1)
        self.assertFalse(half.exists())
        self.assertFalse(self.store.path("1001", "pdf").exists())
        self.assertEqual(self.store.read("1001")["state"], "done")  # the record stays, so it is never paid again
        self.assertTrue(self.store.path("1002", "pdf").exists())  # not finished yet

    def test_private_files(self):
        self.ship()
        if os.name == "posix":  # Windows has no such permissions
            self.assertEqual(self.store.path("1001", "pdf").stat().st_mode & 0o077, 0)
        for private in ("Alba", "Papel", "28001", "600000001", "cliente1"):
            self.assertNotIn(private, self.store.path("1001", "json").read_text())
        with self.assertRaises(Stop):
            self.store.path("../secret", "pdf")


class ServicesTest(unittest.TestCase):
    def test_correos_answers(self):
        parcel = parcel_from_order(DemoShopify().order("1001"))
        client = correos.Correos(SETTINGS)
        created = {"shipments": [{"packages": [{"packageCode": CODE}]}]}
        with mock.patch.object(correos, "post", return_value=(200, created)) as post:
            self.assertEqual(client.register("1001", parcel), CODE)
        sent = json.loads(post.call_args.args[1])["shipments"][0]
        self.assertEqual((sent["product"], sent["addressee"]["cp"], sent["packages"][0]["packageWeightGrams"]),
                         ("PADXA", "28001", "450"))
        for phone, sms in (("600000001", "600000001"), ("910000001", None), ("", None)):
            with mock.patch.object(correos, "post", return_value=(200, created)) as post:
                client.register("1001", {**parcel, "phone": phone})
            self.assertEqual(json.loads(post.call_args.args[1])["shipments"][0]["addressee"].get("smsNumber"), sms)
        for status, body, expected in ((400, {"error": "x"}, Stop), (400, None, TypeError),
                                       (403, {"error": "x"}, KeyError), (504, None, TypeError)):
            with self.subTest(status), mock.patch.object(correos, "post", return_value=(status, body)):
                self.assertRaises(expected, client.register, "1001", parcel)

    def test_correos_void(self):
        client = correos.Correos(SETTINGS)
        good, bad, gone = (200, {"errors": []}), (200, {"errors": [{"errorCode": 7005, "description": "x"}]}), TimeoutError()
        state = lambda value, code=CODE: (200, {"shipments": [{"packageCode": code, "isPackageCancelled": value}]})
        # What Correos says when we look decides, not the answer to the first call.
        for answers, expected in (((good, state("true")), None), ((bad, state("true")), None), ((gone, state("true")), None),
                                  ((bad, state("false")), "void_failed"), ((gone, state("false")), "void_unknown"), ((good, state("false")), "void_unknown"), ((good, gone), "void_unknown"),
                                  ((good, state(None)), "void_unknown"), ((good, state("true", "other")), "void_unknown"), ((good, (404, {})), "void_unknown"),
                                  ((good, (504, None)), "void_unknown")):
            with self.subTest(answers), mock.patch.object(correos, "post", side_effect=answers):
                try:
                    found = client.void(CODE)
                except Stop as stop:
                    found = stop.code
                self.assertEqual(found, expected)

    def test_shopify_tool(self):
        client = shopify.Shopify("shopify", "example.myshopify.com")
        order = DemoShopify().order("1001")

        def answer(code, output="", error=""):
            return mock.patch.object(shopify.subprocess, "run", return_value=subprocess.CompletedProcess([], code, output, error))

        with answer(0, json.dumps({"data": {"order": order}})) as run:
            self.assertEqual(client.order("1001"), order)
        self.assertNotIn("--allow-mutations", run.call_args.args[0])
        done = {"data": {"fulfillmentCreate": {"fulfillment": {"id": "x"}, "userErrors": []}}}
        with answer(0, json.dumps(done)) as run:
            client.add_tracking(order, packed(order), CODE, True)
            self.assertIn("--allow-mutations", run.call_args.args[0])
            run.reset_mock()
            client.add_tracking({**order, "fulfillments": [{"status": "SUCCESS", "trackingInfo": [{"number": CODE}]}]}, "x", CODE, True)
            run.assert_not_called()
            client.add_tracking({**order, "fulfillments": [{"status": "FAILURE", "trackingInfo": [{"number": CODE}]}]}, packed(order), CODE, True)
            run.assert_called_once()
        sent = {**order, "fulfillments": [{"id": "f1", "status": "SUCCESS", "trackingInfo": [{"number": CODE}]}]}
        for errors, fulfillment in (([], {"id": "f1"}), ([{"message": "no"}], None)):
            with answer(0, json.dumps({"data": {"fulfillmentCancel": {"fulfillment": fulfillment, "userErrors": errors}}})) as run:
                client.remove_tracking(sent, "another code")
                run.assert_not_called()
                if errors:
                    self.assertRaises(Stop, client.remove_tracking, sent, CODE)
                else:
                    client.remove_tracking(sent, CODE)
                run.assert_called_once()
        for result, expected in (((1, "", '{"error":{"nextSteps":["Run shopify store auth"]}}'), "shopify_login"),
                                 ((1, "", '{"error":{"message":"down"}}'), "shopify_failed"),
                                 ((0, "not json"), "shopify_failed"), ((0, '{"data":{"order":null}}'), "shopify_failed"),
                                 ((0, '{"data":null,"errors":[{}]}'), "shopify_failed")):
            with self.subTest(result), answer(*result), self.assertRaises(Stop) as caught:
                client.order("1001")
            self.assertEqual(caught.exception.code, expected)

    def test_demo_label_is_a_pdf(self):
        client = DemoCorreos()
        with mock.patch("app.demo.time.sleep"):
            code = client.register("1001", parcel_from_order(DemoShopify().order("1001")))
        pdf = client.label(code)
        start = int(pdf.split(b"startxref\n")[1].split()[0])
        self.assertTrue(pdf.startswith(b"%PDF") and pdf[start:].startswith(b"xref"))


class FakeCorreos(BaseHTTPRequestHandler):
    """A real local server, to test the real HTTP code."""
    answers = {}
    seen = []

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.seen.append(self.path)
        answer = self.answers[self.path]
        if answer is None:
            return self.connection.close()
        status, body = answer
        self.send_response(status)
        if status == 302:
            self.send_header("Location", "/stolen")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class HttpTest(unittest.TestCase):
    TOKEN, SHIP, LABEL = "/token", "/admissions/preregister/api/v1/delivery", "/support/labels/api/v1/labels/print"

    def setUp(self):
        server = HTTPServer(("127.0.0.1", 0), FakeCorreos)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(Path(folder.name) / "s")
        url = f"http://127.0.0.1:{server.server_port}/"
        for name, value in (("API", url), ("TOKEN_URL", url + "token")):
            patch = mock.patch.object(correos, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        FakeCorreos.seen = []
        FakeCorreos.answers = {
            self.TOKEN: (200, b'{"idToken": "t"}'),
            self.SHIP: (200, json.dumps({"shipments": [{"packages": [{"packageCode": CODE}]}]}).encode()),
            self.LABEL: (200, json.dumps({"pdf": base64.b64encode(b"%PDF-1").decode()}).encode())}
        self.shopify = DemoShopify()

    def ship(self):
        order = self.shopify.order("1001")
        try:
            return ship("1001", parcel_from_order(order), order["updatedAt"], True,
                        (self.store.read("1001") or {}).get("attempt"), self.shopify,
                        correos.Correos(SETTINGS), self.store)["state"]
        except Stop as stop:
            return stop.code

    def test_good_answers(self):
        self.assertEqual(self.ship(), "done")
        self.assertEqual(self.store.path("1001", "pdf").read_bytes(), b"%PDF-1")

    def test_bad_logins(self):
        for answer in ((401, b"{}"), (200, b"<html>"), (200, b"[]"), (302, b""), None):
            with self.subTest(answer):
                FakeCorreos.answers[self.TOKEN] = answer
                self.assertEqual(self.ship(), "login_failed")
                self.assertIsNone(self.store.read("1001"))
        self.assertNotIn(self.SHIP, FakeCorreos.seen)
        self.assertNotIn("/stolen", FakeCorreos.seen)

    def test_bad_shipment_answers(self):
        for answer, expected in (((400, b'{"e": 1}'), "rejected"), ((400, b"<html>"), "no_answer"), ((500, b"{}"), "no_answer"),
                                 ((200, b"{}"), "no_answer"), ((200, b'{"shipments": []}'), "no_answer"),
                                 ((302, b""), "no_answer"), (None, "no_answer")):
            with self.subTest(answer):
                FakeCorreos.seen.clear()
                FakeCorreos.answers[self.SHIP] = answer
                self.assertEqual(self.ship(), expected)
                if expected == "no_answer":
                    self.assertEqual(self.ship(), "no_answer")
                    self.store.remove("1001")
                self.assertEqual(FakeCorreos.seen.count(self.SHIP), 1)

    def test_bad_labels_can_be_repeated(self):
        good = FakeCorreos.answers[self.LABEL]
        for answer in ((500, b"{}"), (200, b"{}"), (200, b'{"pdf": "AAAA"}'), None):
            with self.subTest(answer):
                FakeCorreos.answers[self.LABEL] = answer
                self.assertEqual(self.ship(), "label_failed")
        FakeCorreos.answers[self.LABEL] = good
        self.assertEqual(self.ship(), "done")
        self.assertEqual(FakeCorreos.seen.count(self.SHIP), 1)

    def test_killed_program(self):
        """Kill the real process while it waits for Correos. The order must stay blocked."""
        code = ("import sys, time; from pathlib import Path; from unittest import mock; from app.demo import *;"
                "from app.shipping import *; from app.address import *; s = DemoShopify(); o = s.order('1001'); c = mock.Mock();"
                "c.register = lambda *a: (print('sent', flush=True), time.sleep(60));"
                "ship('1001', parcel_from_order(o), o['updatedAt'], True, None, s, c, Store(Path(sys.argv[1])))")
        process = subprocess.Popen([sys.executable, "-c", code, str(self.store.folder)], stdout=subprocess.PIPE,
                                   cwd=Path(__file__).parents[1])
        self.assertEqual(process.stdout.readline().strip(), b"sent")
        process.kill()
        process.wait()
        process.stdout.close()
        self.assertEqual(self.ship(), "no_answer")
        self.assertEqual(FakeCorreos.seen, [])


class DeskTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.app = App(Path(folder.name))
        self.addCleanup(self.app.demo_folder.cleanup)
        self.app.show_demo()
        self.desk = self.app.screen
        self.server = self.app.server = open_server(self.app)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.good = {"Host": HOSTS[0], "Origin": f"http://{HOSTS[0]}", "X-Desk-Key": self.app.key}

    def ask(self, method, path, headers, body=None):
        connection = http.client.HTTPConnection(HOSTS[0], timeout=5)
        try:
            connection.request(method, path, None if body is None else json.dumps(body), headers)
            answer = connection.getresponse()
            return answer.status, answer.read()
        finally:
            connection.close()

    def test_only_its_own_page_can_ask(self):
        self.assertEqual(self.ask("POST", "/api/orders", self.good, {})[0], 200)
        self.assertEqual(self.ask("POST", "/api/check", self.good, {"id": "1001"})[0], 200)
        for change in ({"Host": "evil.example"}, {"Origin": "http://evil.example"}, {"X-Desk-Key": "wrong"}):
            with self.subTest(change):
                self.assertEqual(self.ask("POST", "/api/ship", {**self.good, **change}, {"id": "1001"})[0], 403)
        self.assertEqual(self.ask("GET", "/", {"Host": HOSTS[0]})[0], 403)
        self.assertEqual(self.ask("GET", f"/?key={self.app.key}", {"Host": "evil.example"})[0], 403)
        self.assertEqual(self.ask("GET", "/intro", {"Host": HOSTS[0]})[0], 403)
        self.assertIn(b'id="stage"', self.ask("GET", f"/intro?key={self.app.key}", self.good)[1])
        self.assertEqual(self.ask("GET", "/../server.py", self.good)[0], 404)
        self.assertEqual(self.ask("GET", "/style.css", {"Host": HOSTS[0]})[0], 200)
        self.assertEqual(self.ask("GET", "/style.css", {"Host": "evil.example"})[0], 404)

    def test_ship_from_the_page(self):
        order = json.loads(self.ask("POST", "/api/orders", self.good, {})[1])["orders"][0]
        status, body = self.ask("POST", "/api/ship", self.good, {
            "id": order["id"], "updatedAt": order["updatedAt"], "parcel": order["parcel"], "notify": True})
        self.assertEqual((status, json.loads(body)["record"]["state"]), (200, "done"))
        self.assertTrue(self.ask("POST", "/api/label", self.good, {"id": "1001"})[1].startswith(b"%PDF"))
        for path, body in (("/api/label", {"id": "1002"}), ("/api/label", {"id": "../x"}), ("/api/labels", {}), ("/api/labels", {"ids": ["1002"]}), ("/api/labels", {"ids": ["1001", "1002"]}), ("/api/labels", {"ids": ["1001"] * 51})):
            self.assertEqual(self.ask("POST", path, self.good, body)[0], 409)
        after = json.loads(self.ask("POST", "/api/orders", self.good, {})[1])
        self.assertEqual((len(after["orders"]), after["month"][0]["name"]), (6, "#1001"))

    def test_several_labels_in_one_file(self):
        for order in json.loads(self.ask("POST", "/api/orders", self.good, {})[1])["orders"][:3]:
            self.ask("POST", "/api/ship", self.good, {key: order[key] for key in ("id", "updatedAt", "parcel")})
        pdf = self.ask("POST", "/api/labels", self.good, {"ids": ["1001", "1003"]})[1]
        self.assertIn(b"/Count 2 ", pdf)
        one = self.desk.correos.label("DEMO")
        for answer in ({"return_value": one}, {"side_effect": Stop("label_failed")}):
            with mock.patch.object(self.desk.correos, "label", **answer):
                status, body = self.ask("POST", "/api/labels", self.good, {"ids": ["1001", "1003"]})
            self.assertEqual((status, json.loads(body)["error"]), (409, "labels_missing"))

    def test_change_screen_and_quit(self):
        self.assertEqual(self.ask("POST", "/api/setup-screen", self.good, {})[0], 200)
        self.assertEqual(self.ask("POST", "/api/ship", self.good, {"id": "1001"})[0], 400)
        self.assertIn(b'id="shop-form"', self.ask("GET", f"/?key={self.app.key}", self.good)[1])
        self.ask("POST", "/api/demo-screen", self.good, {})
        self.assertEqual(self.ask("POST", "/api/orders", self.good, {})[0], 200)
        self.ask("POST", "/api/orders-screen", self.good, {})
        self.assertFalse(json.loads(self.ask("POST", "/api/state", self.good, {})[1])["connected"])
        with mock.patch.object(self.server, "shutdown") as stop:
            self.assertEqual(self.ask("POST", "/api/quit", {**self.good, "X-Desk-Key": "x"}, {})[0], 403)
            stop.assert_not_called()
            self.assertEqual(self.ask("POST", "/api/quit", self.good, {})[0], 200)
            stop.assert_called_once()

    def test_quit_waits_for_a_shipment(self):
        order = json.loads(self.ask("POST", "/api/orders", self.good, {})[1])["orders"][0]
        body = {key: order[key] for key in ("id", "updatedAt", "parcel")}
        started, register = threading.Event(), self.desk.correos.register

        def slow(*args):
            started.set()
            return register(*args)

        with mock.patch.object(self.desk.correos, "register", side_effect=slow), mock.patch.object(self.server, "shutdown"):
            click = threading.Thread(target=self.ask, args=("POST", "/api/ship", self.good, body))
            click.start()
            started.wait(5)
            self.ask("POST", "/api/quit", self.good, {})
            self.assertEqual(self.desk.store.read("1001")["state"], "done")
            click.join()

    def test_ten_clicks_make_one_shipment(self):
        order = json.loads(self.ask("POST", "/api/orders", self.good, {})[1])["orders"][0]
        body = {"id": order["id"], "updatedAt": order["updatedAt"], "parcel": order["parcel"], "notify": True}
        with mock.patch.object(self.desk.correos, "register", wraps=self.desk.correos.register) as register:
            clicks = [threading.Thread(target=self.ask, args=("POST", "/api/ship", self.good, body)) for _ in range(10)]
            for click in clicks:
                click.start()
            for click in clicks:
                click.join()
        register.assert_called_once()

    def test_bad_requests(self):
        for body in ([], "x", 3, None):
            self.assertEqual(self.ask("POST", "/api/ship", self.good, body)[0], 400)
        self.assertEqual(self.ask("POST", "/api/nothing", self.good, {"a": 1})[0], 400)
        self.assertEqual(self.ask("GET", "/nothing", self.good)[0], 404)
        self.assertEqual(self.ask("POST", "/api/ship", self.good, {"id": "../../x", "parcel": 3})[0], 409)
        page = self.ask("GET", f"/?key={self.app.key}", {"Host": HOSTS[0]})
        self.assertEqual(page[0], 200)
        self.assertNotIn(b"__KEY__", page[1])

    def test_one_unreadable_order_does_not_hide_the_rest(self):
        self.desk.store.path("99", "json").write_text("")
        with mock.patch.object(self.desk.shopify, "order", side_effect=Stop("shopify_failed")):
            rows = json.loads(self.ask("POST", "/api/orders", self.good, {})[1])["orders"]
        self.assertEqual((len(rows), rows[0]["record"]["state"]), (8, "sending"))

    def test_resolve_needs_an_explicit_answer(self):
        self.assertEqual(self.ask("POST", "/api/resolve", self.good, {"id": "1001"})[0], 409)

    def test_a_second_copy_cannot_start(self):
        with self.assertRaises(OSError):
            open_server(self.app)

    def test_a_second_window_shows_the_open_copy(self):
        link = f"http://{HOSTS[0]}/?key={self.app.key}"
        (self.app.home / "link").write_text(link)
        with mock.patch.object(order_to_label, "HOME", self.app.home), mock.patch.object(sys, "argv", ["x", "--window"]), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            with self.assertRaises(SystemExit) as end:
                order_to_label.main()
            self.assertEqual((end.exception.code, output.getvalue()), (3, link + "\n"))
            # Somebody who asks for the demo must never get the real orders.
            with mock.patch.object(sys, "argv", ["x", "--demo"]), mock.patch("webbrowser.open") as browser:
                with self.assertRaisesRegex(SystemExit, "ya está abierto"):
                    order_to_label.main()
                browser.assert_not_called()
            # After a crash the old link stays, and another program may be using the port.
            (self.app.home / "link").write_text(f"http://{HOSTS[0]}/?key=old")
            with self.assertRaisesRegex(SystemExit, "Otro programa"):
                order_to_label.main()

    def test_quit_does_not_wait_for_idle_connections(self):
        idle = socket.create_connection(("127.0.0.1", self.server.server_address[1]))
        self.addCleanup(idle.close)
        self.ask("POST", "/api/orders", self.good, {})
        self.server.shutdown()
        start = time.monotonic()
        self.server.server_close()
        self.assertLess(time.monotonic() - start, 10)


class SetupTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name) / "home"
        self.done = mock.Mock()

    def test_find_shop(self):
        for text in ("my-shop.myshopify.com", "https://My-Shop.myshopify.com/admin", "admin.shopify.com/store/my-shop/orders"):
            self.assertEqual(setup.find_shop(text), "my-shop.myshopify.com")
        page = mock.MagicMock()
        page.__enter__.return_value.read.return_value = b'<script>Shopify.shop = "my-shop.myshopify.com";</script>'
        with mock.patch.object(setup.urllib.request, "urlopen", return_value=page) as get:
            self.assertEqual(setup.find_shop("www.example.es"), "my-shop.myshopify.com")
            self.assertEqual(get.call_args.args[0].full_url, "https://www.example.es/")
            page.__enter__.return_value.read.return_value = b"another page"
            for text in ("www.example.es", "", "my shop", "a@b.es", "admin.shopify.com/store/a%2Db/orders"):
                self.assertRaises(Stop, setup.find_shop, text)

    def test_install_node(self):
        name = f"node-{setup.NODE}-linux-x64"
        packed_file = io.BytesIO()
        with tarfile.open(fileobj=packed_file, mode="w:gz") as archive:
            archive.addfile(tarfile.TarInfo(f"{name}/bin/node"), io.BytesIO())
        data = packed_file.getvalue()
        self.home.mkdir()
        good = {"linux-x64": hashlib.sha256(data).hexdigest()}
        with mock.patch.object(setup.sys, "platform", "linux"), mock.patch.object(setup.platform, "machine", return_value="x86_64"), \
                mock.patch.dict(os.environ), mock.patch.object(setup.opener, "open", side_effect=lambda *a, **k: io.BytesIO(data)):
            self.assertRaises(Stop, setup.install_node, self.home)  # not the file we expect
            self.assertFalse((self.home / "node").exists())
            with mock.patch.object(setup, "NODE_FILES", good):
                setup.install_node(self.home)
            self.assertTrue((self.home / "node" / "bin" / "node").exists())
            self.assertTrue(os.environ["PATH"].startswith(str(self.home / "node")))
            with mock.patch.object(setup.platform, "machine", return_value="sparc"):
                self.assertRaises(Stop, setup.install_node, self.home)

    def test_cancel_a_login(self):
        client = shopify.Shopify(sys.executable, "x")
        client.cancel_login()
        with mock.patch.object(shopify.subprocess, "Popen", side_effect=lambda *_, **__: real([sys.executable, "-c", "import time; time.sleep(60)"])) as start:
            waiting = threading.Thread(target=lambda: self.done(client.login()))
            waiting.start()
            while not client.waiting:
                pass
            client.cancel_login()
            waiting.join(5)
        start.assert_called_once()
        self.assertEqual(start.call_args.kwargs["env"]["SHOPIFY_CLI_NO_ANALYTICS"], "1")
        self.done.assert_called_once_with(False)

    def test_two_steps(self):
        page = setup.Setup(self.home, self.done)
        client = mock.Mock()
        client.login.side_effect = [False, True]
        client.shop.return_value = {"name": "Shop", "contactEmail": "shop@example.com", "billingAddress": {
            "company": None, "address1": "Calle Inventada 1", "city": "Madrid", "zip": "28001", "phone": "+34 600 000 000"}}
        with mock.patch.object(setup, "Shopify", return_value=client), mock.patch.object(setup, "find_cli", return_value="x"), \
                mock.patch.object(setup.Correos, "login") as login:
            self.assertRaises(Stop, page.shop, {"shop": "my-shop.myshopify.com"})
            state = page.shop({"shop": "my-shop.myshopify.com"})
            self.assertEqual((state["values"]["SENDER_STREET"], state["values"]["SENDER_PHONE"]), ("Calle Inventada", "600000000"))
            self.assertEqual(state["values"]["SENDER_EMAIL"], "shop@example.com")
            self.assertNotRegex(shopify.SHOP, r"\bemail\b")  # that one is the private email of the owner
            self.assertIn("CORREOS_CLIENT_SECRET", page.save({"ITEM_GRAMS": "300", "SHOPIFY_STORE": "my-shop.myshopify.com"})["wrong"])
            self.done.assert_not_called()
            keys = {name: value for name, value in SETTINGS.items() if name.startswith("CORREOS")}
            keys.update(ITEM_GRAMS="300", SHOPIFY_STORE="other.myshopify.com")
            self.assertRaises(Stop, page.save, keys)  # a tab that still shows another shop
            login.assert_not_called()
            keys["SHOPIFY_STORE"] = "my-shop.myshopify.com"
            login.side_effect = Stop("login_failed")
            self.assertRaises(Stop, page.save, keys)
            self.done.assert_not_called()
            self.assertNotIn("CORREOS_CLIENT_SECRET", setup.load_settings(self.home))
            login.side_effect = None
            self.assertEqual(page.save(keys), {"wrong": []})
            self.assertRaises(Stop, page.save, {"CORREOS_CLIENTE": "9"})
            other = setup.Setup(self.home, self.done)
            client.login.side_effect = None
            self.assertNotIn("CORREOS_CLIENTE", other.shop({"shop": "other.myshopify.com"})["values"])
            setup.save_settings(self.home, {**page.settings, **keys})
        self.done.assert_called_once()
        if os.name == "posix":
            self.assertEqual((self.home / ".env").stat().st_mode & 0o077, 0)
        again = setup.Setup(self.home, self.done).state(None)
        self.assertIn("CORREOS_CLIENT_SECRET", again["saved"])
        self.assertNotIn("CORREOS_CLIENT_SECRET", again["values"])


if __name__ == "__main__":
    unittest.main()
