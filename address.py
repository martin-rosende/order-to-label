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

# "Calle Mayor 12, 2 B" is street, number, rest. A number before "de" is part of
# the street name, as in "Calle 2 de Mayo 5".
STREET = re.compile(
    r"^(.+?)[\s,]+(?:n(?:[uú]m)?[º°.]*\s*)?(\d+(?:\s?[a-z])?|s/?n)(?=$|[\s,.\-/])(?!\s+de\b)[\s,.\-/]*(.*)$",
    re.IGNORECASE,
)


def province_of(postcode):
    """Return the province code for a postcode, or None if the postcode is not valid."""
    if not re.fullmatch(r"[0-9]{5}", postcode) or not 1 <= int(postcode[:2]) <= 52:
        return None
    return CODES[int(postcode[:2]) - 1]


def clean_phone(phone):
    return re.sub(r"^(\+|00)34", "", re.sub(r"[\s().-]", "", phone))


def split_street(line1, line2=""):
    """Return (street, number, complement). The user reviews the result."""
    match = STREET.match(line1)
    if match:
        street, number, rest = match.groups()
        return street, number, ", ".join(part for part in (rest, line2) if part)
    match = STREET.match(f"{line1} {line2}")
    return match.groups() if match else (line1, "", line2)


def clean_parcel(raw):
    """Keep only the fields we know, as trimmed text. Used on everything the page sends."""
    parcel = {key: " ".join(str(raw.get(key) or "").split())[:100] for key in TEXT_FIELDS}
    parcel["phone"] = clean_phone(parcel["phone"])
    try:
        parcel["grams"] = int(raw.get("grams") or 0)
    except (TypeError, ValueError, OverflowError):
        parcel["grams"] = 0
    return parcel


def parcel_from_order(order):
    # Shopify sends null for empty fields, and for the whole address when it is hidden.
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
        "grams": order["currentTotalWeight"], "service": "premium",
    })


def parcel_from_text(text):
    """Read an address copied from the Shopify order page, one part per line."""
    lines = [" ".join(line.split()) for line in text.splitlines() if line.strip()]
    found = {}
    for line in lines:
        if re.fullmatch(r"\S+@\S+\.\S+", line):
            found["email"] = line
        elif re.fullmatch(r"[6-9][0-9]{8}", clean_phone(line)):
            found["phone"] = line
    lines = [line for line in lines if line not in found.values()]
    for index, line in enumerate(lines):
        match = re.search(r"(?<!\d)([0-9]{5})(?!\d)", line)
        if index and match:
            found["postcode"] = match[1]
            found["city"] = (line[:match.start()] + line[match.end():]).strip(" ,-")
            found["province"] = province_of(match[1]) or ""
            lines = lines[:index]
            break
    if lines:
        found["name"], _, found["lastName"] = lines[0].partition(" ")
    if len(lines) > 1:
        found["street"], found["number"], found["complement"] = split_street(
            lines[1], ", ".join(lines[2:]))
    return found


def problem(code, field=None, detail=""):
    return {"code": code, "field": field, "detail": detail}


def order_problems(order):
    """Problems the user must fix in Shopify, not on the label."""
    found = []
    if order["cancelledAt"]:
        found.append(problem("cancelled"))
    if order["displayFinancialStatus"] != "PAID":
        found.append(problem("unpaid"))
    if order["displayFulfillmentStatus"] != "UNFULFILLED":
        found.append(problem("not_waiting"))
    waiting = [f for f in order["fulfillmentOrders"]["nodes"] if f["status"] == "OPEN"]
    if len(waiting) > 1:
        found.append(problem("many_locations"))
    if any((f["deliveryMethod"] or {}).get("methodType") in ("PICK_UP", "LOCAL") for f in waiting):
        found.append(problem("pickup"))
    address = order["shippingAddress"]
    if not address and not order.get("addressHidden"):
        found.append(problem("no_address"))
    if address and address["countryCodeV2"] not in ("ES", None):
        found.append(problem("country", detail=address["countryCodeV2"]))
    return found


def parcel_problems(parcel):
    """Problems the user can fix on the label."""
    found = [problem("missing", field)
             for field in ("name", "street", "number", "city") if not parcel[field]]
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
