"""List orders, read one, add tracking.

This goes through Shopify's own command line tool. The shop owner logs in once in the
browser, so there is no app to create and no Shopify key to store here. It also reads
addresses on the Basic plan, where Shopify hides them from the shop's own apps.
"""

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from app.net import Stop

VERSION = "2026-10"
SCOPES = "read_orders,write_merchant_managed_fulfillment_orders"
ORDER = """
  id name note updatedAt cancelledAt email displayFinancialStatus displayFulfillmentStatus currentTotalWeight
  lineItems(first: 50) { pageInfo { hasNextPage } nodes { title variantTitle sku currentQuantity } }
  shippingLine { title }
  shippingAddress { firstName lastName company address1 address2 zip city provinceCode countryCodeV2 phone }
  fulfillments(first: 20) { id status trackingInfo(first: 10) { number } }
  fulfillmentOrders(first: 10) { pageInfo { hasNextPage } nodes { id status deliveryMethod { methodType }
    lineItems(first: 50) { nodes { id remainingQuantity } } } }
"""
LIST = """query { orders(first: 50, sortKey: CREATED_AT,
  query: "status:open financial_status:paid fulfillment_status:unfulfilled") {
  pageInfo { hasNextPage } nodes { %s } } }""" % ORDER
ONE = "query($id: ID!) { order(id: $id) { %s } }" % ORDER
FULFILL = """mutation($fulfillment: FulfillmentInput!) { fulfillmentCreate(fulfillment: $fulfillment) {
  fulfillment { id } userErrors { message } } }"""
UNFULFILL = """mutation($id: ID!) { fulfillmentCancel(id: $id) {
  fulfillment { id } userErrors { message } } }"""
# contactEmail is the public one. The other one is the private email of the owner.
SHOP = "query { shop { name contactEmail billingAddress { company address1 city zip phone } } }"
NO_ANALYTICS = {"SHOPIFY_CLI_NO_ANALYTICS": "1"}
TRACKING_PAGE = "https://www.correos.es/es/es/herramientas/localizador/envios/detalle?tracking-number="


def find_cli(folder):
    """Return the path of the Shopify tool that setup installed, or None."""
    return shutil.which("shopify", path=str(folder / "node_modules" / ".bin"))


class Shopify:
    def __init__(self, cli, store):
        self.cli = cli
        self.store = store
        self.waiting = None

    def login(self):
        """Open the browser so the shop owner can approve access. Returns True if they did."""
        with subprocess.Popen([self.cli, "store", "auth", "--store", self.store, "--scopes", SCOPES],
                              env={**os.environ, **NO_ANALYTICS}) as self.waiting:
            try:
                return self.waiting.wait(timeout=600) == 0
            except subprocess.TimeoutExpired:
                self.waiting.kill()
                return False

    def cancel_login(self):
        """Stop waiting, for example if the shop owner closed the Shopify window."""
        if self.waiting:
            self.waiting.terminate()

    def shop(self):
        return self.ask(SHOP)["shop"]

    def ask(self, query, variables=None):
        try:
            # Files, because Windows breaks quotes and line ends in command arguments.
            with tempfile.TemporaryDirectory() as folder:
                query_file, variable_file = Path(folder) / "query.graphql", Path(folder) / "variables.json"
                query_file.write_text(query, encoding="utf-8")
                variable_file.write_text(json.dumps(variables or {}), encoding="utf-8")
                command = [self.cli, "store", "execute", "--store", self.store, "--version", VERSION,
                           "--query-file", str(query_file), "--variable-file", str(variable_file),
                           "--json", "--no-input", "--no-color"]
                if query.startswith("mutation"):
                    command.append("--allow-mutations")
                result = subprocess.run(command, capture_output=True, timeout=90, encoding="utf-8",
                                        env={**os.environ, **NO_ANALYTICS})
            if result.returncode == 0:
                answer = json.loads(result.stdout)
                if "ACCESS_DENIED" in str(answer.get("errors")):
                    raise Stop("shopify_login")
                if answer.get("errors") or not answer["data"]:
                    raise Stop("shopify_failed", str(answer.get("errors"))[:300])
                return answer["data"]
        except (OSError, subprocess.SubprocessError, ValueError, KeyError) as error:
            raise Stop("shopify_failed", type(error).__name__)
        if "store auth" in result.stderr or "ACCESS_DENIED" in result.stderr:
            raise Stop("shopify_login")
        found = [line for line in result.stderr.splitlines() if line.startswith('{"error"')]
        raise Stop("shopify_failed", found[-1][:300] if found else "")

    def orders(self):
        orders = self.ask(LIST)["orders"]
        return orders["nodes"], orders["pageInfo"]["hasNextPage"]

    def order(self, order_id):
        order = self.ask(ONE, {"id": f"gid://shopify/Order/{order_id}"})["order"]
        if not order:
            raise Stop("shopify_failed", "Order not found")
        return order

    def add_tracking(self, order, target, code, notify):
        """target is what was packed: the fulfillment order and its items, saved before paying."""
        # A lost answer may hide a success, so look before adding it again.
        if any(t["number"] == code for f in order["fulfillments"] if f["status"] == "SUCCESS" for t in f["trackingInfo"]):
            return
        if not any(f["id"] == target["fulfillmentOrderId"] and f["status"] == "OPEN" for f in order["fulfillmentOrders"]["nodes"]):
            raise Stop("tracking_failed", "Shopify closed this shipment. Add the code by hand")
        data = self.ask(FULFILL, {"fulfillment": {
            "lineItemsByFulfillmentOrder": [target],
            "notifyCustomer": notify,
            "trackingInfo": {"company": "Correos", "number": code, "url": TRACKING_PAGE + code},
        }})
        result = data["fulfillmentCreate"]
        if result["userErrors"] or not result["fulfillment"]:
            raise Stop("tracking_failed", "; ".join(e["message"] for e in result["userErrors"]))

    def remove_tracking(self, order, code):
        """Undo add_tracking, so the order waits to be shipped again. Shopify does not email the customer."""
        for sent in order["fulfillments"]:
            if sent["status"] == "SUCCESS" and any(track["number"] == code for track in sent["trackingInfo"]):
                result = self.ask(UNFULFILL, {"id": sent["id"]})["fulfillmentCancel"]
                if result["userErrors"] or not result["fulfillment"]:
                    raise Stop("untrack_failed", "; ".join(e["message"] for e in result["userErrors"]))
