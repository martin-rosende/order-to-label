"""The three things this tool asks Shopify: list orders, read one, add tracking."""

import json
import time
import urllib.parse

from net import NETWORK_ERRORS, Stop, post

VERSION = "2026-10"
SCOPES = ("read_orders", "write_merchant_managed_fulfillment_orders")
ORDER = """
  id name updatedAt cancelledAt email displayFinancialStatus displayFulfillmentStatus currentTotalWeight
  lineItems(first: 50) { nodes { title variantTitle currentQuantity } }
  shippingAddress { firstName lastName company address1 address2 zip city provinceCode countryCodeV2 phone }
  fulfillments(first: 20) { trackingInfo(first: 10) { number } }
  fulfillmentOrders(first: 10) { nodes { id status deliveryMethod { methodType } } }
"""
LIST = """query { orders(first: 50, sortKey: CREATED_AT,
  query: "status:open financial_status:paid fulfillment_status:unfulfilled") {
  pageInfo { hasNextPage } nodes { %s } } }""" % ORDER
ONE = "query($id: ID!) { order(id: $id) { %s } }" % ORDER
FULFILL = """mutation($fulfillment: FulfillmentInput!) { fulfillmentCreate(fulfillment: $fulfillment) {
  fulfillment { id } userErrors { message } } }"""
TRACKING_PAGE = "https://www.correos.es/es/es/herramientas/localizador/envios/detalle?tracking-number="


class Shopify:
    def __init__(self, settings):
        self.settings = settings
        self.url = f"https://{settings['SHOPIFY_STORE']}/admin"
        self.token = None
        self.expires = 0

    def login(self):
        """Get a token that lasts 24 hours. Returns the permissions the shop granted."""
        data = urllib.parse.urlencode({
            "grant_type": "client_credentials",
            "client_id": self.settings["SHOPIFY_CLIENT_ID"],
            "client_secret": self.settings["SHOPIFY_CLIENT_SECRET"],
        }).encode()
        status, body = post(f"{self.url}/oauth/access_token", data,
                            {"Content-Type": "application/x-www-form-urlencoded"})
        if status != 200 or not isinstance(body, dict) or "access_token" not in body:
            raise Stop("login_failed", f"Shopify {status}")
        self.token = body["access_token"]
        self.expires = time.time() + body["expires_in"] - 300
        return body["scope"].split(",")

    def ask(self, query, variables=None):
        """Return (data, hidden). hidden is true when Shopify blanked customer fields."""
        try:
            if time.time() > self.expires:
                self.login()
            status, body = post(f"{self.url}/api/{VERSION}/graphql.json",
                                json.dumps({"query": query, "variables": variables or {}}).encode(),
                                {"Content-Type": "application/json", "X-Shopify-Access-Token": self.token})
        except NETWORK_ERRORS as error:
            raise Stop("shopify_failed", type(error).__name__)
        body = body if isinstance(body, dict) else {}
        errors = body.get("errors") or []
        messages = [str(e.get("message") if isinstance(e, dict) else e)
                    for e in (errors if isinstance(errors, list) else [errors])]
        # On the Basic plan Shopify returns the order but blanks the customer's details.
        blocked = [m for m in messages if "not approved" in m.lower()]
        if status != 200 or not body.get("data") or len(blocked) != len(messages):
            raise Stop("shopify_failed", "; ".join(messages)[:300] or f"HTTP {status}")
        return body["data"], bool(blocked)

    def orders(self):
        data, hidden = self.ask(LIST)
        if not data["orders"]:
            raise Stop("shopify_failed", "This app cannot read orders")
        orders = data["orders"]["nodes"]
        for order in orders:
            order["addressHidden"] = hidden
        return orders, data["orders"]["pageInfo"]["hasNextPage"]

    def order(self, order_id):
        data, hidden = self.ask(ONE, {"id": f"gid://shopify/Order/{order_id}"})
        if not data["order"]:
            raise Stop("shopify_failed", "Order not found")
        return {**data["order"], "addressHidden": hidden}

    def add_tracking(self, order, target, code, notify):
        # A lost answer may hide a success, so look before adding it again.
        if any(t["number"] == code for f in order["fulfillments"] for t in f["trackingInfo"]):
            return
        if not any(f["id"] == target and f["status"] == "OPEN" for f in order["fulfillmentOrders"]["nodes"]):
            raise Stop("tracking_failed", "Shopify closed this shipment. Add the code by hand")
        data, _ = self.ask(FULFILL, {"fulfillment": {
            "lineItemsByFulfillmentOrder": [{"fulfillmentOrderId": target}],
            "notifyCustomer": notify,
            "trackingInfo": {"company": "Correos", "number": code, "url": TRACKING_PAGE + code},
        }})
        result = data["fulfillmentCreate"]
        if result["userErrors"] or not result["fulfillment"]:
            raise Stop("tracking_failed", "; ".join(e["message"] for e in result["userErrors"]))
