"""Made-up orders and a fake Correos for --demo. Nothing here uses the network."""

import time
from copy import deepcopy
from itertools import count


class DemoShopify:
    def __init__(self):
        customers = [
            ("Alba", "Tintero", "Calle del Papel 14", "2º A", "28001", "Madrid", "M"),
            ("Bruno", "Arcilla", "Calle del Esmalte 8", "", "41001", "Sevilla", "SE"),
            ("Clara", "Pincel", "Carrer de la Tinta 22", "1º B", "07001", "Palma", "PM"),
            ("Diego", "Cuaderno", "Carrer del Torn 5", "", "08001", "Barcelona", "M"),
            ("Elena", "Boceto", "Calle de las Acuarelas", "", "46001", "Valencia", "V"),
            ("Félix", "Porcelana", "Calle del Engobe 9", "", "35001", "Las Palmas", "GC"),
            ("Inés", "Sin Respuesta", "Calle del Lápiz 31", "", "50001", "Zaragoza", "Z"),
        ]
        products = [
            ("Taza de cerámica", "Azul", 1, 450),
            ("Cuaderno de dibujo", "A5", 2, 0),
            ("Cuenco de cerámica", "Arena", 1, 550),
            ("Agenda semanal", "Verde", 1, 320),
            ("Juego de postales", "Flores", 2, 180),
            ("Jarrón pequeño", "Blanco", 1, 850),
            ("Libreta de bolsillo", "Rojo", 3, 360),
        ]

        self._orders = {}
        for i, (customer, product) in enumerate(zip(customers, products), 1):
            first, last, street, extra, postcode, city, province = customer
            title, variant, quantity, grams = product
            order_id = str(1000 + i)
            self._orders[order_id] = {
                "id": f"gid://shopify/Order/{order_id}",
                "name": f"#{order_id}",
                "note": "Es un regalo. No pongáis el precio, por favor." if i == 1 else None,
                "shippingLine": {"title": "Envío estándar" if i % 2 else "Envío rápido"},
                "updatedAt": f"2026-01-{i:02d}T10:00:00Z",
                "cancelledAt": None,
                "email": f"cliente{i}@example.com",
                "displayFinancialStatus": "PAID",
                "displayFulfillmentStatus": "UNFULFILLED",
                "currentTotalWeight": str(grams),
                "lineItems": {
                    "pageInfo": {"hasNextPage": False},
                    "nodes": [{
                        "title": title,
                        "variantTitle": variant,
                        "sku": f"DEMO-{i}",
                        "currentQuantity": quantity,
                    }]
                },
                "shippingAddress": {
                    "firstName": first,
                    "lastName": last,
                    "company": "",
                    "address1": street,
                    "address2": extra,
                    "zip": postcode,
                    "city": city,
                    "provinceCode": province,
                    "countryCodeV2": "ES",
                    "phone": f"60000000{i}",
                },
                "fulfillments": [],
                "fulfillmentOrders": {
                    "pageInfo": {"hasNextPage": False},
                    "nodes": [{
                        "id": f"gid://shopify/FulfillmentOrder/{i}",
                        "status": "OPEN",
                        "deliveryMethod": {"methodType": "SHIPPING"},
                        "lineItems": {"nodes": [{"id": f"gid://shopify/FulfillmentOrderLineItem/{i}",
                                                 "remainingQuantity": quantity}]},
                    }]
                },
            }

    def orders(self) -> tuple[list[dict], bool]:
        return [
            deepcopy(order)
            for order in self._orders.values()
            if order["displayFulfillmentStatus"] == "UNFULFILLED"
        ], False

    def order(self, order_id: str) -> dict:
        return deepcopy(self._orders[order_id])

    def cancel_login(self) -> None:
        pass

    def add_tracking(self, order: dict, target: dict, code: str, notify: bool) -> None:
        order_id = order["id"].rsplit("/", 1)[-1]
        stored = self._orders[order_id]
        stored["displayFulfillmentStatus"] = "FULFILLED"
        stored["fulfillments"].append({"id": code, "status": "SUCCESS", "trackingInfo": [{"number": code}]})

    def remove_tracking(self, order: dict, code: str) -> None:
        stored = self._orders[order["id"].rsplit("/", 1)[-1]]
        stored["displayFulfillmentStatus"] = "UNFULFILLED"
        for sent in stored["fulfillments"]:
            if sent["id"] == code:
                sent["status"] = "CANCELLED"


class DemoCorreos:
    _numbers = count(1)

    def __init__(self):
        self._parcels = {}

    def login(self) -> None:
        pass

    def register(self, reference: str, parcel: dict) -> str:
        time.sleep(0.8)
        if parcel["lastName"] == "Sin Respuesta":
            raise TimeoutError("Demo shipment timed out")

        code = f"DEMO{next(self._numbers):018d}"
        self._parcels[code] = deepcopy(parcel)
        return code

    def void(self, code: str) -> None:
        time.sleep(0.4)

    def label(self, *codes: str) -> bytes:
        time.sleep(0.4)
        return make_pdf([self._page(code) for code in codes])

    def _page(self, code: str) -> bytes:
        parcel = self._parcels.get(code, {})
        commands = []

        def text(x, y, size, value, bold=False):
            value = " ".join(str(value).split())
            font = "F2" if bold else "F1"
            # Shrink long lines to fit the label.
            size = min(size, (270 - x) / max(1, len(value) * 0.65))
            value = value.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            commands.append(f"BT /{font} {size:.2f} Tf {x} {y} Td ({value}) Tj ET")

        def rule(y):
            commands.append(f"2 w 13 {y} m 270 {y} l S")

        text(13, 398, 15, "DEMO - NOT VALID FOR POSTING", True)
        rule(385)

        if parcel:
            text(13, 359, 16, f"{parcel['name']} {parcel['lastName']}", True)
            text(13, 337, 13, f"{parcel['street']} {parcel['number']}")
            text(13, 318, 12, parcel.get("complement") or "")
            text(13, 260, 54, parcel["postcode"], True)
            text(13, 235, 18, parcel["city"], True)
            text(13, 216, 12, parcel["province"])

        rule(202)
        if parcel:
            text(13, 179, 14, f"Servicio: {parcel['service']}", True)
            text(13, 158, 13, f"Peso: {parcel['grams']} g")
        rule(143)

        # Decorative bars only. This is not a real barcode.
        bits = "".join(f"{byte:08b}" for byte in code.encode("utf-8"))
        step = 253 / max(1, len(bits))
        for i, bit in enumerate(bits):
            if bit == "1":
                commands.append(f"{15 + i * step:.3f} 65 {step * 0.85:.3f} 61 re f")

        text(15, 42, 16, code, True)
        rule(27)

        return ("\n".join(commands) + "\n").encode("cp1252", errors="replace")


def make_pdf(pages: list) -> bytes:
    """Write a small PDF by hand, one 100 x 150 mm page for each item."""
    first = 5  # objects 1 to 4 are the catalog, the page list and two fonts
    kids = " ".join(f"{first + 2 * i} 0 R" for i in range(len(pages)))
    font = b"<< /Type /Font /Subtype /Type1 /BaseFont /%s /Encoding /WinAnsiEncoding >>"
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode(),
               font % b"Helvetica", font % b"Helvetica-Bold"]
    for i, stream in enumerate(pages):
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 283 425] "
                       b"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents %d 0 R >>" % (first + 2 * i + 1))
        objects.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"endstream")

    # PDF offsets count bytes from the start of the file.
    pdf = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, content in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf += b"%d 0 obj\n" % number + content + b"\nendobj\n"
    start = len(pdf)
    pdf += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for offset in offsets:
        pdf += b"%010d 00000 n \n" % offset
    pdf += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, start)
    return bytes(pdf)
