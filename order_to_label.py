"""Read a Shopify order (Admin GraphQL JSON) and check it can be shipped in Spain."""

import json
import re
import sys

# The first two digits of a Spanish postcode are the province, 01 to 52.
# These are the Shopify province codes in that order.
PROVINCES = (
    "VI AB A AL AV BA PM B BU CC CA CS CR CO C CU GI GR GU SS H HU J LE L LO "
    "LU M MA MU NA OR O P GC PO SA TF S SG SE SO T TE TO V VA BI ZA Z CE ML"
).split()


def find_problems(order):
    """Return the reasons this order cannot get a label. Empty means it can."""
    problems = []
    if order["cancelledAt"]:
        problems.append("order is cancelled")
    if order["displayFinancialStatus"] != "PAID":
        problems.append(f"order is not paid: {order['displayFinancialStatus']}")
    if order["displayFulfillmentStatus"] != "UNFULFILLED":
        problems.append(f"order is not waiting to ship: {order['displayFulfillmentStatus']}")

    address = order["shippingAddress"]
    if not address:
        return problems + ["order has no shipping address"]
    if address["countryCodeV2"] != "ES":
        return problems + [f"only Spain is supported, not {address['countryCodeV2']}"]

    # Shopify sends null for fields the customer left empty.
    address = {key: (value or "").strip() for key, value in address.items()}
    for field in ("name", "address1", "city"):
        if not address[field]:
            problems.append(f"{field} is missing")

    street = f"{address['address1']} {address['address2']}"
    if address["address1"] and not re.search(r"\d|\bs/?n\b", street, re.IGNORECASE):
        problems.append("street has no number (use s/n if there is none)")

    postcode = address["zip"]
    if not re.fullmatch(r"(0[1-9]|[1-4][0-9]|5[0-2])[0-9]{3}", postcode):
        problems.append(f"postcode is not valid: {postcode or 'empty'}")
    elif PROVINCES[int(postcode[:2]) - 1] != address["provinceCode"]:
        problems.append(
            f"postcode {postcode} does not match province {address['provinceCode'] or 'empty'}"
        )
    elif address["provinceCode"] in ("GC", "TF", "CE", "ML"):
        problems.append("Canary Islands, Ceuta and Melilla need customs papers, not supported yet")
    return problems


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: python3 order_to_label.py ORDER.json")
    with open(sys.argv[1], encoding="utf-8") as file:
        response = json.load(file)
    order = (response.get("data") or {}).get("order")
    if not order:
        sys.exit("no order in this file")
    problems = find_problems(order)
    if problems:
        sys.exit("\n".join([f"{order['name']}: cannot ship", *(f"- {p}" for p in problems)]))
    print(f"{order['name']}: ready to ship")


if __name__ == "__main__":
    main()
