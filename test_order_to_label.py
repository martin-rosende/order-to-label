import json
import unittest
from pathlib import Path

from order_to_label import PROVINCES, find_problems

EXAMPLE = Path(__file__).parent / "examples" / "order.json"


class FindProblemsTest(unittest.TestCase):
    def setUp(self):
        self.order = json.loads(EXAMPLE.read_text(encoding="utf-8"))["data"]["order"]

    def check(self, expected, address=None, **order):
        self.order.update(order)
        self.order["shippingAddress"].update(address or {})
        problems = find_problems(self.order)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn(expected, problems[0])

    def test_good_order(self):
        self.assertEqual(find_problems(self.order), [])

    def test_order_state(self):
        for field, value, expected in (
            ("cancelledAt", "2026-01-01T00:00:00Z", "cancelled"),
            ("displayFinancialStatus", "PENDING", "not paid"),
            ("displayFulfillmentStatus", "FULFILLED", "not waiting"),
        ):
            with self.subTest(field):
                self.setUp()
                self.check(expected, **{field: value})

    def test_no_address(self):
        self.order["shippingAddress"] = None
        self.assertEqual(find_problems(self.order), ["order has no shipping address"])

    def test_bad_address(self):
        for field, value, expected in (
            ("countryCodeV2", "PT", "only Spain"),
            ("name", None, "name is missing"),
            ("address1", None, "address1 is missing"),
            ("city", "  ", "city is missing"),
            ("zip", None, "not valid: empty"),
            ("zip", "2800", "not valid"),
            ("zip", "53001", "not valid"),
            ("zip", "00001", "not valid"),
            ("zip", "08001", "does not match"),
            ("provinceCode", None, "does not match"),
        ):
            with self.subTest(field=field, value=value):
                self.setUp()
                self.check(expected, {field: value})

    def test_street_number(self):
        self.check("no number", {"address1": "Calle Inventada", "address2": None})
        self.order["shippingAddress"]["address1"] = "Calle Inventada, s/n"
        self.assertEqual(find_problems(self.order), [])

    def test_customs_areas(self):
        for postcode, code in (("35001", "GC"), ("38001", "TF"), ("51001", "CE"), ("52001", "ML")):
            with self.subTest(code):
                self.check("customs", {"zip": postcode, "provinceCode": code})

    def test_provinces(self):
        self.assertEqual(len(set(PROVINCES)), 52)
        for postcode, code in (("15001", "C"), ("28001", "M"), ("41001", "SE"), ("50001", "Z")):
            self.order["shippingAddress"].update(zip=postcode, provinceCode=code)
            self.assertEqual(find_problems(self.order), [])


if __name__ == "__main__":
    unittest.main()
