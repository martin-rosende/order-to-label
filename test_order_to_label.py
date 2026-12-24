import http.client
import json
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import correos
import setup
import shopify
from address import PROVINCES, order_problems, parcel_from_order, parcel_problems, split_street
from demo import DemoCorreos, DemoShopify
from desk import HOSTS, Desk, open_server
from net import Stop
from shipping import Store, resolve, ship

SETTINGS = {
    "CORREOS_CLIENT_ID": "c", "CORREOS_CLIENT_SECRET": "d", "CORREOS_PORTAL_CLIENT_ID": "e",
    "CORREOS_PORTAL_CLIENT_SECRET": "f", "CORREOS_CLIENTE": "1", "CORREOS_CONTRATO": "2",
    "CORREOS_ETIQUETADOR": "TEST", "SENDER_NAME": "Shop", "SENDER_STREET": "Calle Inventada",
    "SENDER_NUMBER": "1", "SENDER_CITY": "Madrid", "SENDER_POSTCODE": "28001",
    "SENDER_PHONE": "600000000", "SENDER_EMAIL": "shop@example.com",
}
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

    def test_parcel_problems(self):
        good = parcel_from_order(DemoShopify().order("1001"))
        for change, expected in (
            ({"postcode": "2800"}, "postcode"), ({"postcode": "53001"}, "postcode"), ({"postcode": "00001"}, "postcode"),
            ({"province": "B"}, "province_mismatch"), ({"phone": "123"}, "phone"), ({"grams": 0}, "weight"),
            ({"grams": 30001}, "weight"), ({"name": ""}, "missing"), ({"service": "other"}, "missing"),
            ({"postcode": "52001", "province": "ML"}, "customs"),
        ):
            with self.subTest(change):
                self.assertEqual(codes(parcel_problems({**good, **change})), [expected])
        self.assertEqual(len(PROVINCES), 52)

    def test_order_problems(self):
        address = DemoShopify().order("1001")["shippingAddress"]
        closed = {"id": "x", "status": "SCHEDULED", "deliveryMethod": None}
        opened = {"id": "x", "status": "OPEN", "deliveryMethod": None}
        for change, expected in (
            ({"cancelledAt": "2026-01-01"}, "cancelled"), ({"displayFinancialStatus": "PENDING"}, "unpaid"),
            ({"displayFulfillmentStatus": "FULFILLED"}, "not_waiting"), ({"shippingAddress": None}, "no_address"),
            ({"shippingAddress": {**address, "countryCodeV2": "PT"}}, "country"),
            ({"fulfillmentOrders": {"nodes": [closed]}}, "not_waiting"),
            ({"fulfillmentOrders": {"nodes": [opened, opened]}}, "many_locations"),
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
                    self.shopify, self.correos, self.store)

    def fails(self, code, *args, **changes):
        with self.assertRaises(Stop) as caught:
            self.ship(*args, **changes)
        self.assertEqual(caught.exception.code, code)

    def test_ships_once(self):
        self.assertEqual(self.ship()["state"], "done")
        self.assertEqual(self.ship()["code"], CODE)
        self.correos.register.assert_called_once()
        self.assertEqual(self.shopify.order("1001")["fulfillments"], [{"status": "SUCCESS", "trackingInfo": [{"number": CODE}]}])

    def test_no_answer_never_repeats(self):
        for answer in (TimeoutError(), KeyError("shipments"), Stop("unexpected"), "bad"):
            with self.subTest(repr(answer)):
                self.correos.register.reset_mock()
                self.correos.register.side_effect = [answer]
                self.fails("no_answer")
                self.fails("no_answer")
                self.correos.register.assert_called_once()
                resolve("1001", None, self.store.read("1001")["attempt"], self.store, wait=0)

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
            ship("1001", {}, "an older version", True, self.shopify, self.correos, self.store)
        self.correos.register.assert_not_called()

    def test_resolve(self):
        self.ship("1002")
        self.correos.register.side_effect = TimeoutError
        self.fails("no_answer")
        now = self.store.read("1001")["attempt"]
        for code, attempt, expected in ((None, now, "too_soon"), (CODE, now, "bad_code"),
                                        ("../x", now, "bad_code"), (None, "old tab", "busy")):
            with self.assertRaises(Stop) as caught:
                resolve("1001", code, attempt, self.store)
            self.assertEqual(caught.exception.code, expected)
        self.assertEqual(resolve("1001", "PKTEST0000000000002", now, self.store)["state"], "created")
        self.assertEqual(self.ship()["code"], "PKTEST0000000000002")

    def test_damaged_record_blocks(self):
        self.store.path("1001", "json").write_text("")
        self.fails("no_answer")
        self.correos.register.assert_not_called()

    def test_private_files(self):
        self.ship()
        self.assertEqual(self.store.path("1001", "pdf").stat().st_mode & 0o077, 0)
        self.assertNotIn("Alba", self.store.path("1001", "json").read_text())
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
        for status, body, expected in ((400, {"error": "x"}, Stop), (400, None, TypeError),
                                       (403, {"error": "x"}, KeyError), (504, None, TypeError)):
            with self.subTest(status), mock.patch.object(correos, "post", return_value=(status, body)):
                self.assertRaises(expected, client.register, "1001", parcel)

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
            client.add_tracking(order, order["fulfillmentOrders"]["nodes"][0]["id"], CODE, True)
            self.assertIn("--allow-mutations", run.call_args.args[0])
            run.reset_mock()
            client.add_tracking({**order, "fulfillments": [{"status": "SUCCESS", "trackingInfo": [{"number": CODE}]}]}, "x", CODE, True)
            run.assert_not_called()
        for result, expected in (((1, "", '{"error":{"nextSteps":["Run shopify store auth"]}}'), "shopify_login"),
                                 ((1, "", '{"error":{"message":"down"}}'), "shopify_failed"),
                                 ((0, "not json"), "shopify_failed"), ((0, '{"data":{"order":null}}'), "shopify_failed"),
                                 ((0, '{"data":null,"errors":[{}]}'), "shopify_failed")):
            with self.subTest(result), answer(*result), self.assertRaises(Stop) as caught:
                client.order("1001")
            self.assertEqual(caught.exception.code, expected)

    def test_demo_label_is_a_pdf(self):
        client = DemoCorreos()
        with mock.patch("demo.time.sleep"):
            code = client.register("1001", parcel_from_order(DemoShopify().order("1001")))
        pdf = client.label(code)
        start = int(pdf.split(b"startxref\n")[1].split()[0])
        self.assertTrue(pdf.startswith(b"%PDF") and pdf[start:].startswith(b"xref"))


class DeskTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.desk = Desk(DemoShopify(), DemoCorreos(), Store(Path(folder.name) / "s"), True, "demo")
        self.server = open_server(self.desk)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.good = {"Host": HOSTS[0], "Origin": f"http://{HOSTS[0]}", "X-Desk-Key": self.desk.key}

    def ask(self, method, path, headers, body=None):
        connection = http.client.HTTPConnection(HOSTS[0], timeout=5)
        try:
            connection.request(method, path, body and json.dumps(body), headers)
            answer = connection.getresponse()
            return answer.status, answer.read()
        finally:
            connection.close()

    def test_only_its_own_page_can_ask(self):
        self.assertEqual(self.ask("GET", "/api/orders", self.good)[0], 200)
        self.assertEqual(self.ask("POST", "/api/check", self.good, {"id": "1001"})[0], 200)
        for change in ({"Host": "evil.example"}, {"Origin": "http://evil.example"}, {"X-Desk-Key": "wrong"}):
            with self.subTest(change):
                self.assertEqual(self.ask("POST", "/api/ship", {**self.good, **change}, {"id": "1001"})[0], 403)
        self.assertEqual(self.ask("GET", "/", {"Host": HOSTS[0]})[0], 403)
        self.assertEqual(self.ask("GET", f"/?key={self.desk.key}", {"Host": "evil.example"})[0], 403)
        self.assertEqual(self.ask("GET", "/api/label/..%2f..%2fetc", self.good)[0], 404)

    def test_ship_from_the_page(self):
        order = json.loads(self.ask("GET", "/api/orders", self.good)[1])["orders"][0]
        status, body = self.ask("POST", "/api/ship", self.good, {
            "id": order["id"], "updatedAt": order["updatedAt"], "parcel": order["parcel"], "notify": True})
        self.assertEqual((status, json.loads(body)["record"]["state"]), (200, "done"))
        self.assertTrue(self.ask("GET", "/api/label/1001", self.good)[1].startswith(b"%PDF"))
        after = json.loads(self.ask("GET", "/api/orders", self.good)[1])
        self.assertEqual((len(after["orders"]), after["today"][0]["name"]), (6, "#1001"))

    def test_one_unreadable_order_does_not_hide_the_rest(self):
        self.desk.store.path("99", "json").write_text("")
        with mock.patch.object(self.desk.shopify, "order", side_effect=Stop("shopify_failed")):
            rows = json.loads(self.ask("GET", "/api/orders", self.good)[1])["orders"]
        self.assertEqual((len(rows), rows[0]["record"]["state"]), (8, "sending"))

    def test_resolve_needs_an_explicit_answer(self):
        self.assertEqual(self.ask("POST", "/api/resolve", self.good, {"id": "1001"})[0], 409)

    def test_a_second_copy_cannot_start(self):
        with self.assertRaises(OSError):
            open_server(self.desk)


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
            for text in ("www.example.es", "", "my shop", "a@b.es"):
                self.assertRaises(Stop, setup.find_shop, text)

    def test_two_steps(self):
        page = setup.Setup(self.home, self.done)
        client = mock.Mock()
        client.login.side_effect = [False, True]
        client.shop.return_value = {"name": "Shop", "email": "shop@example.com", "billingAddress": {
            "company": None, "address1": "Calle Inventada 1", "city": "Madrid", "zip": "28001", "phone": "+34 600 000 000"}}
        with mock.patch.object(setup, "Shopify", return_value=client), mock.patch.object(setup, "find_cli", return_value="x"), \
                mock.patch.object(setup.Correos, "login") as login:
            self.assertRaises(Stop, page.shop, {"shop": "my-shop.myshopify.com"})
            state = page.shop({"shop": "my-shop.myshopify.com"})
            self.assertEqual((state["values"]["SENDER_STREET"], state["values"]["SENDER_PHONE"]), ("Calle Inventada", "600000000"))
            self.assertIn("CORREOS_CLIENT_SECRET", page.save({"ITEM_GRAMS": "300"})["wrong"])
            self.done.assert_not_called()
            keys = {name: value for name, value in SETTINGS.items() if name.startswith("CORREOS")}
            login.side_effect = Stop("login_failed")
            self.assertRaises(Stop, page.save, keys)
            self.done.assert_not_called()
            login.side_effect = None
            self.assertEqual(page.save({}), {"wrong": []})
        self.done.assert_called_once()
        self.assertEqual((self.home / ".env").stat().st_mode & 0o077, 0)
        again = setup.Setup(self.home, self.done).state(None)
        self.assertIn("CORREOS_CLIENT_SECRET", again["saved"])
        self.assertNotIn("CORREOS_CLIENT_SECRET", again["values"])


if __name__ == "__main__":
    unittest.main()
