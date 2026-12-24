"""Turn a Shopify order into a parcel, and find what would make the parcel fail."""

import re

# The first two digits of a Spanish postcode are the province, 01 to 52.
# These are the Shopify province codes in that order.
PROVINCES = {
    "VI": "Álava", "AB": "Albacete", "A": "Alicante", "AL": "Almería", "AV": "Ávila",
    "BA": "Badajoz", "PM": "Illes Balears", "B": "Barcelona", "BU": "Burgos", "CC": "Cáceres",
    "CA": "Cádiz", "CS": "Castellón", "CR": "Ciudad Real", "CO": "Córdoba", "C": "A Coruña",
    "CU": "Cuenca", "GI": "Girona", "GR": "Granada", "GU": "Guadalajara", "SS": "Gipuzkoa",
    "H": "Huelva", "HU": "Huesca", "J": "Jaén", "LE": "León", "L": "Lleida",
    "LO": "La Rioja", "LU": "Lugo", "M": "Madrid", "MA": "Málaga", "MU": "Murcia",
    "NA": "Navarra", "OR": "Ourense", "O": "Asturias", "P": "Palencia", "GC": "Las Palmas",
    "PO": "Pontevedra", "SA": "Salamanca", "TF": "Santa Cruz de Tenerife", "S": "Cantabria",
    "SG": "Segovia", "SE": "Sevilla", "SO": "Soria", "T": "Tarragona", "TE": "Teruel",
    "TO": "Toledo", "V": "Valencia", "VA": "Valladolid", "BI": "Bizkaia", "ZA": "Zamora",
    "Z": "Zaragoza", "CE": "Ceuta", "ML": "Melilla",
}
CODES = list(PROVINCES)
NEEDS_CUSTOMS = ("GC", "TF", "CE", "ML")
SERVICES = ("premium", "standard")
TEXT_FIELDS = ("name", "lastName", "street", "number", "complement", "postcode", "city",
               "province", "phone", "email", "service")

LONG_FIELDS = ("name", "lastName", "street", "number", "complement", "city", "email")

# "Calle Mayor 12, 2 B" is street, number, rest. A number before "de" or "d'" is part of
# the street name, as in "Calle 2 de Mayo 5" or "Avinguda 9 d'Octubre 14".
NUMBER = re.compile(
    r"[\s,]+(?:n[uú]m\.?\s*|n[º°.]+\s*)?"
    r"(km\.?\s*\d+(?:[.,]\d+)?|\d+(?:-\d+)?(?:[\s-]?(?:bis|[a-z]))?|s/?n)"
    r"(?=$|[\s,.\-/])(?!\s+(?:de\b|d['’]))",
    re.IGNORECASE,
)
# A number after one of these words is a floor, a door or a road, not a street number.
NOT_STREET = re.compile(
    r"\b(piso|planta|puerta|pta|esc|escalera|nave|pol[ií]gono|parcela|bloque|portal|n)\.?$", re.IGNORECASE)


def province_of(postcode):
    """Return the province code for a postcode, or None if the postcode is not valid."""
    if not re.fullmatch(r"[0-9]{5}", postcode) or not 1 <= int(postcode[:2]) <= 52:
        return None
    return CODES[int(postcode[:2]) - 1]


def clean_phone(phone):
    return re.sub(r"^(\+|00)34", "", re.sub(r"[\s().-]", "", phone))


def find_number(line):
    for match in NUMBER.finditer(line):
        street = line[:match.start()]
        if street and not NOT_STREET.search(street):
            return street, match[1], line[match.end():].strip(" ,.-/")
    return None


def split_street(line1, line2=""):
    """Return (street, number, complement). The user reviews the result."""
    line1, line2 = " ".join(line1.split()), " ".join(line2.split())
    found = find_number(line1)
    if found:
        street, number, rest = found
        return street, number, ", ".join(part for part in (rest, line2) if part)
    found = find_number(f"{line1} {line2}".strip())
    # In the second line "3 B" is more often floor 3, door B, so the user must type the number.
    if found and not re.search(r"\d[\s-]?[a-z]$", found[1], re.IGNORECASE):
        return found
    return line1, "", line2


def clean_parcel(raw):
    """Keep only the fields we know, as trimmed text. Used on everything the page sends."""
    parcel = {key: " ".join(str(raw.get(key) or "").split()) for key in TEXT_FIELDS}
    parcel["phone"] = clean_phone(parcel["phone"])
    try:
        parcel["grams"] = int(raw.get("grams") or 0)
    except (TypeError, ValueError, OverflowError):
        parcel["grams"] = 0
    return parcel


def item_name(item):
    return ", ".join(filter(None, (item["title"], item["variantTitle"])))


def content_of(order):
    """A name for what is in the box, like "2 x Mug, Blue (SKU1)", or None if there are different items."""
    items = [item for item in order["lineItems"]["nodes"] if item["currentQuantity"]]
    return f"{items[0]['currentQuantity']} x {item_name(items[0])} ({items[0]['sku'] or ''})" if len(items) == 1 else None


def parcel_from_order(order, item_grams=0, weights=None):
    """Used when Shopify has no weight for the order: weights has the parcels that the user weighed
    before, by content, and item_grams is the weight of one item for the rest."""
    guess = (weights or {}).get(content_of(order)) or item_grams * sum(item["currentQuantity"] for item in order["lineItems"]["nodes"])
    # Shopify sends null for empty fields.
    address = {key: (value or "").strip() for key, value in (order["shippingAddress"] or {}).items()}
    get = lambda key: address.get(key, "")
    street, number, complement = split_street(get("address1"), get("address2"))
    if get("company"):
        complement = ", ".join(part for part in (complement, get("company")) if part)
    return clean_parcel({
        "name": get("firstName"), "lastName": get("lastName"),
        "street": street, "number": number, "complement": complement,
        "postcode": get("zip"), "city": get("city"), "province": get("provinceCode"),
        "phone": get("phone"), "email": order["email"],
        "grams": int(order["currentTotalWeight"] or 0) or guess, "service": "premium",
    })


def problem(code, field=None, detail=""):
    return {"code": code, "field": field, "detail": detail}


def order_problems(order):
    """Problems the user must fix in Shopify, not on the label."""
    found = []
    if order["cancelledAt"]:
        found.append(problem("cancelled"))
    if order["displayFinancialStatus"] != "PAID":
        found.append(problem("unpaid"))
    waiting = [f for f in order["fulfillmentOrders"]["nodes"] if f["status"] == "OPEN"]
    if order["displayFulfillmentStatus"] != "UNFULFILLED" or not waiting:
        found.append(problem("not_waiting"))
    if order["lineItems"]["pageInfo"]["hasNextPage"] or order["fulfillmentOrders"]["pageInfo"]["hasNextPage"]:
        found.append(problem("too_big"))
    if len(waiting) > 1:
        found.append(problem("many_locations"))
    if any((f["deliveryMethod"] or {}).get("methodType") in ("PICK_UP", "LOCAL") for f in waiting):
        found.append(problem("pickup"))
    address = order["shippingAddress"]
    if not address:
        found.append(problem("no_address"))
    if address and address["countryCodeV2"] not in ("ES", None):
        found.append(problem("country", detail=address["countryCodeV2"]))
    return found


def parcel_problems(parcel):
    """Problems the user can fix on the label."""
    found = [problem("missing", field)
             for field in ("name", "street", "number", "city") if not parcel[field]]
    # Never cut a long text: the floor and the door are at the end.
    found += [problem("too_long", field) for field in LONG_FIELDS if len(parcel[field]) > 100]
    real = province_of(parcel["postcode"])
    if not real:
        found.append(problem("postcode", "postcode"))
    elif real != parcel["province"]:
        found.append(problem("province_mismatch", "province", PROVINCES[real]))
    elif real in NEEDS_CUSTOMS:
        found.append(problem("customs", "postcode"))
    if parcel["phone"] and not re.fullmatch(r"[6-9][0-9]{8}", parcel["phone"]):
        found.append(problem("phone", "phone"))
    if not 1 <= parcel["grams"] <= 30000:
        found.append(problem("weight", "grams"))
    if parcel["service"] not in SERVICES:
        found.append(problem("missing", "service"))
    return found
