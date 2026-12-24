"""The setup page: connect Shopify, paste the Correos keys, done."""

import os
import re
import secrets
import shutil
import subprocess
import threading
import urllib.request
from pathlib import Path

from address import clean_phone, split_street
from correos import Correos
from desk import Desk
from net import NETWORK_ERRORS, Stop
from shipping import Store
from shopify import Shopify, find_cli

# Outside the project folder, so keys and labels can never end up in git.
HOME = Path.home() / ".order-to-label"
SHOP = r"[a-z0-9][a-z0-9-]*\.myshopify\.com"

# Every setting and what a valid value looks like.
SETTINGS = {
    "SHOPIFY_STORE": SHOP,
    "CORREOS_CLIENT_ID": r"\S+", "CORREOS_CLIENT_SECRET": r"\S+",
    "CORREOS_PORTAL_CLIENT_ID": r"\S+", "CORREOS_PORTAL_CLIENT_SECRET": r"\S+",
    "CORREOS_CLIENTE": r"\d+", "CORREOS_CONTRATO": r"\d+", "CORREOS_ETIQUETADOR": r"[A-Za-z0-9]{4}",
    "ITEM_GRAMS": r"[1-9]\d{0,4}",
    "SENDER_NAME": r".+", "SENDER_STREET": r".+", "SENDER_NUMBER": r".+", "SENDER_CITY": r".+",
    "SENDER_POSTCODE": r"(0[1-9]|[1-4]\d|5[0-2])\d{3}", "SENDER_PHONE": r"[6-9]\d{8}", "SENDER_EMAIL": r"\S+@\S+",
}


def load_settings(home):
    try:
        lines = (home / ".env").read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return {}
    return dict(line.split("=", 1) for line in lines if "=" in line)


def save_settings(home, settings):
    home.mkdir(mode=0o700, exist_ok=True)
    temporary = home / ".env.tmp"
    handle = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(handle, "w", encoding="utf-8") as file:
        file.writelines(f"{name}={value}\n" for name, value in settings.items())
    os.replace(temporary, home / ".env")


def wrong_settings(settings):
    return [name for name, pattern in SETTINGS.items() if not re.fullmatch(pattern, settings.get(name, ""))]


def find_shop(text):
    """Turn what people type, like my-shop.es, into the shop's myshopify.com address."""
    text = re.sub(r"^https?://", "", text.strip().lower())
    admin = re.match(r"admin\.shopify\.com/store/([^/?#]+)", text)
    host = f"{admin[1]}.myshopify.com" if admin else re.split("[/?#]", text)[0]
    if re.fullmatch(SHOP, host):
        return host
    if not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", host):
        raise Stop("shop_not_found")
    try:
        # Every Shopify shop writes its myshopify.com address in its public page.
        request = urllib.request.Request(f"https://{host}/", headers={"User-Agent": "order-to-label"})
        with urllib.request.urlopen(request, timeout=20) as response:
            page = response.read(3_000_000).decode("utf-8", "replace")
    except NETWORK_ERRORS:
        raise Stop("shop_not_found")
    found = re.search(rf'Shopify\.shop\s*=\s*"({SHOP})"', page)
    if not found:
        raise Stop("shop_not_found")
    return found[1]


def install_cli(home):
    npm = shutil.which("npm")
    if not npm:
        raise Stop("no_node")
    home.mkdir(mode=0o700, exist_ok=True)
    try:
        failed = subprocess.run([npm, "install", "--prefix", str(home), "@shopify/cli@5"], timeout=300).returncode
    except (OSError, subprocess.TimeoutExpired):
        failed = True
    cli = find_cli(home)
    if failed or not cli:
        raise Stop("install_failed")
    return cli


def sender_from_shop(shop):
    address = {key: value or "" for key, value in (shop["billingAddress"] or {}).items()}
    street, number, _ = split_street(address.get("address1", ""))
    return {"SENDER_NAME": address.get("company") or shop["name"], "SENDER_STREET": street, "SENDER_NUMBER": number,
            "SENDER_CITY": address.get("city", ""), "SENDER_POSTCODE": address.get("zip", ""),
            "SENDER_PHONE": clean_phone(address.get("phone", "")), "SENDER_EMAIL": shop["email"]}


def make_desk(settings, home):
    shop = settings["SHOPIFY_STORE"].split(".")[0]
    return Desk(Shopify(find_cli(home), settings["SHOPIFY_STORE"]), Correos(settings),
                Store(home / "shipments" / shop), False, shop, int(settings["ITEM_GRAMS"]))


class Setup:
    page = Path(__file__).with_name("setup.html")
    demo = False
    store = None

    def __init__(self, home, done):
        """done receives the finished desk, so the same page can turn into it."""
        self.home, self.done = home, done
        self.key = secrets.token_urlsafe(32)
        self.lock = threading.Lock()
        self.settings = load_settings(home)
        self.connected = self.finished = False
        self.actions = {"/api/state": self.state, "/api/shop": self.shop, "/api/save": self.save}

    def state(self, _):
        # Secrets never go back to the page. It only learns which ones are saved.
        return {"connected": self.connected, "saved": [n for n in self.settings if n.endswith("SECRET")],
                "values": {n: v for n, v in self.settings.items() if not n.endswith("SECRET")}}

    def shop(self, body):
        with self.lock:
            store = find_shop(str(body.get("shop") or ""))
            shopify = Shopify(find_cli(self.home) or install_cli(self.home), store)
            # Always ask, so an older login with fewer permissions is replaced.
            if not shopify.login():
                raise Stop("shopify_login")
            if self.settings.get("SHOPIFY_STORE") not in (None, store):
                self.settings = {}  # another shop has its own contract and sender
            for name, value in {**sender_from_shop(shopify.shop()), "SHOPIFY_STORE": store}.items():
                if name == "SHOPIFY_STORE" or not self.settings.get(name):
                    self.settings[name] = " ".join(value.split())
            save_settings(self.home, self.settings)
            self.connected = True
            return self.state(None)

    def save(self, body):
        with self.lock:
            if self.finished:  # a second tab must not touch the keys of the open desk
                raise Stop("finished")
            settings = dict(self.settings)
            for name in SETTINGS:
                value = " ".join(str(body.get(name) or "").split())
                if value and name != "SHOPIFY_STORE":
                    settings[name] = clean_phone(value) if name == "SENDER_PHONE" else value
            wrong = wrong_settings(settings)
            if not wrong:
                Correos(settings).login()  # wrong keys stop here and are not saved
                save_settings(self.home, settings)
                self.done(make_desk(settings, self.home))
                self.finished = True
            return {"wrong": wrong}
