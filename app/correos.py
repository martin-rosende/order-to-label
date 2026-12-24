"""Register a shipment with Correos and get its label. Uses the shop's own contract."""

import base64
import json
import urllib.parse

from app.net import NETWORK_ERRORS, Stop, post

TOKEN_URL = "https://apioauthcid.correos.es/Api/Authorize/Token"
API = "https://api1.correos.es/"
PRODUCTS = {"premium": "PADXA", "standard": "PAFXB"}
# Only these answers prove that Correos created nothing. Any other error is treated as unknown.
REJECTED = (400, 401, 422)


def shipment(settings, reference, parcel):
    """Build the request body. Empty fields are left out."""
    def party(**fields):
        return {key: value for key, value in fields.items() if value}

    return {"errorCodeLanguage": "ES", "shipments": [{
        "product": PRODUCTS[parcel["service"]],
        "deliveryMethod": "DOUAOF",
        "contractNumber": settings["CORREOS_CONTRATO"],
        "clientNumber": settings["CORREOS_CLIENTE"],
        "labellerCode": settings["CORREOS_ETIQUETADOR"],
        "packagesNumber": "1",
        "shipmentReference1": reference,
        "sender": party(
            name=settings["SENDER_NAME"], address=settings["SENDER_STREET"],
            number=settings["SENDER_NUMBER"], locality=settings["SENDER_CITY"],
            province=settings["SENDER_POSTCODE"][:2], cp=settings["SENDER_POSTCODE"],
            country="ESP", contactPhone=settings["SENDER_PHONE"], email=settings["SENDER_EMAIL"],
            language="spa"),
        "addressee": party(
            name=parcel["name"], lastName1=parcel["lastName"], address=parcel["street"],
            number=parcel["number"], addressComplement=parcel["complement"], locality=parcel["city"],
            province=parcel["postcode"][:2], cp=parcel["postcode"], country="ESP",
            contactPhone=parcel["phone"], smsNumber=parcel["phone"] if parcel["phone"][:1] in "67" else "", email=parcel["email"],
            language="spa"),
        "packages": [{"packageWeightGrams": str(parcel["grams"]), "clientReference": reference}],
    }]}


class Correos:
    def __init__(self, settings):
        self.settings = settings
        self.token = None

    def login(self):
        data = urllib.parse.urlencode({
            "grant_type": "client_credentials", "scope": "AP3 LBS RCG",
            "client_id": self.settings["CORREOS_CLIENT_ID"],
            "client_secret": self.settings["CORREOS_CLIENT_SECRET"],
        }).encode()
        try:
            status, body = post(TOKEN_URL, data, {
                "Content-Type": "application/x-www-form-urlencoded", "Accept-Language": "es-ES"})
        except NETWORK_ERRORS as error:
            raise Stop("login_failed", f"Correos {type(error).__name__}")
        if not isinstance(body, dict) or not body.get("idToken"):
            raise Stop("login_failed", f"Correos {status}")
        self.token = body["idToken"]

    def call(self, path, body):
        return post(API + path, json.dumps(body).encode(), {
            "Content-Type": "application/json", "Authorization": f"Bearer {self.token}",
            "client_id": self.settings["CORREOS_PORTAL_CLIENT_ID"],
            "client_secret": self.settings["CORREOS_PORTAL_CLIENT_SECRET"]})

    def register(self, reference, parcel):
        """Create a real, paid shipment. Only Stop("rejected") means nothing was created."""
        status, body = self.call("admissions/preregister/api/v1/delivery",
                                 shipment(self.settings, reference, parcel))
        if status in REJECTED and body:
            raise Stop("rejected", json.dumps(body, ensure_ascii=False)[:600])
        return body["shipments"][0]["packages"][0]["packageCode"]

    def void(self, code):
        """Cancel a shipment that was not handed in yet. Safe to call again.

        Only Stop("void_failed") means that it was not cancelled.
        """
        path = "admissions/preregister/api/v1/delivery/"
        try:
            _, answer = self.call(path + "annulment", {"packageCode": code, "errorCodeLanguage": "ES"})
        except NETWORK_ERRORS:
            answer = None
        # Correos answers 200 even when it fails, and its errors do not say if an earlier try worked. So look.
        try:
            status, body = self.call(path + "package", {"shipments": [code]})
            cancelled = {found["packageCode"]: found["isPackageCancelled"] for found in body["shipments"]}[code]
        except NETWORK_ERRORS as error:
            raise Stop("void_unknown", type(error).__name__)
        except (KeyError, TypeError):
            raise Stop("void_unknown", f"HTTP {status}")
        if cancelled == "true":
            return
        refused = answer.get("errors") if isinstance(answer, dict) else None
        # Without a clear no, Correos may still be working on it.
        raise Stop("void_failed" if cancelled == "false" and refused else "void_unknown")

    def label(self, *codes):
        """Return one PDF with a label for each code."""
        self.login()
        try:
            status, body = self.call("support/labels/api/v1/labels/print", {
                "documentationType": 1, "print": {
                    "shipments": list(codes), "labelFormat": 2, "labelPrintMode": 2,
                    "preregisterInd": 1, "labelOrderType": 4}})
            pdf = base64.b64decode(body["pdf"])
        except NETWORK_ERRORS as error:
            raise Stop("label_failed", type(error).__name__)
        except (KeyError, TypeError, ValueError):
            raise Stop("label_failed", f"HTTP {status}")
        if not pdf.startswith(b"%PDF"):
            raise Stop("label_failed", "The answer is not a PDF")
        return pdf
