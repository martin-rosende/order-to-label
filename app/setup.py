"""What the setup page can ask for: connect Shopify, paste the Correos keys, done."""

import hashlib
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

from app.address import clean_phone, split_street
from app.correos import Correos
from app.desk import Desk
from app.net import NETWORK_ERRORS, Stop, certificates, opener
from app.shipping import LOCK, Store
from app.shopify import Shopify, find_cli

# Outside the project folder, so keys and labels can never end up in git.
HOME = Path.home() / ".order-to-label"
CLI = "5.2.9"
NODE = "v24.24.0"
# From https://nodejs.org/dist/v24.24.0/SHASUMS256.txt
NODE_FILES = {
    "darwin-arm64": "a729e07b7a04780eaf657544ab0a6d6c25a64a06f835cbc4caf50d9fe4126e14",
    "darwin-x64": "584e8ea7a28ae61bd74d550c23883026b6febf7c0def35588a0ff62128875272",
    "linux-x64": "dde10a3a9dc4b3a942ecd0aef322dd9ed3ad869eebe7988cfba8101efd6ea937",
    "win-x64": "97cde0e6f2bfc44422cdb37ea507ca06f257b8bd70852ee532d44684e46561fc",
}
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
        with urllib.request.urlopen(request, timeout=20, context=certificates) as response:
            page = response.read(3_000_000).decode("utf-8", "replace")
    except NETWORK_ERRORS:
        raise Stop("shop_not_found")
    found = re.search(rf'Shopify\.shop\s*=\s*"({SHOP})"', page)
    if not found:
        raise Stop("shop_not_found")
    return found[1]


def use_own_node(home):
    """Put our copy of Node.js first in PATH. Apps opened with a double click get a very short PATH."""
    folder = home / "node"
    places = [str(folder if os.name == "nt" else folder / "bin")] if folder.exists() else []
    places.append(os.environ.get("PATH", ""))
    if sys.platform == "darwin":
        places += ["/opt/homebrew/bin", "/usr/local/bin"]
    os.environ["PATH"] = os.pathsep.join(places)


def has_node():
    try:
        version = subprocess.run(["node", "--version"], capture_output=True, text=True, timeout=20).stdout
        major, minor = re.match(r"v(\d+)\.(\d+)", version).groups()
        return (int(major), int(minor)) >= (22, 12) and shutil.which("npm") is not None
    except (OSError, subprocess.SubprocessError, AttributeError):
        return False


def install_node(home):
    """Download the official Node.js, which Shopify's tool needs, and check that it is the real one."""
    system = {"darwin": "darwin", "linux": "linux", "win32": "win"}.get(sys.platform)
    chip = {"arm64": "arm64", "x86_64": "x64", "amd64": "x64"}.get(platform.machine().lower())
    expected = NODE_FILES.get(f"{system}-{chip}")
    if not expected:
        raise Stop("no_node")
    name = f"node-{NODE}-{system}-{chip}"
    ending = ".zip" if system == "win" else ".tar.gz"
    with tempfile.TemporaryDirectory(dir=home) as folder:
        archive = Path(folder) / f"node{ending}"
        digest = hashlib.sha256()
        with opener.open(f"https://nodejs.org/dist/{NODE}/{name}{ending}", timeout=60) as response, archive.open("wb") as file:
            while block := response.read(1 << 20):
                digest.update(block)
                file.write(block)
        if digest.hexdigest() != expected:
            raise Stop("install_failed", "Node.js checksum")
        shutil.unpack_archive(archive, folder)
        shutil.rmtree(home / "node", ignore_errors=True)
        os.replace(Path(folder) / name, home / "node")
    use_own_node(home)


def install_cli(home):
    home.mkdir(mode=0o700, exist_ok=True)
    try:
        if not has_node():
            install_node(home)
        failed = subprocess.run([shutil.which("npm"), "install", "--prefix", str(home), f"@shopify/cli@{CLI}"],
                                timeout=300).returncode
    except (*NETWORK_ERRORS, subprocess.SubprocessError, shutil.ReadError) as error:
        raise Stop("install_failed", type(error).__name__)
    cli = find_cli(home)
    if failed or not cli:
        raise Stop("install_failed")
    return cli


def sender_from_shop(shop):
    address = {key: value or "" for key, value in (shop["billingAddress"] or {}).items()}
    street, number, _ = split_street(address.get("address1", ""))
    return {"SENDER_NAME": address.get("company") or shop["name"], "SENDER_STREET": street, "SENDER_NUMBER": number,
            "SENDER_CITY": address.get("city", ""), "SENDER_POSTCODE": address.get("zip", ""),
            "SENDER_PHONE": clean_phone(address.get("phone", "")), "SENDER_EMAIL": shop["contactEmail"]}


def make_desk(settings, home):
    shop = settings["SHOPIFY_STORE"].split(".")[0]
    store = Store(home / "shipments" / shop)
    store.forget_labels()
    return Desk(Shopify(find_cli(home), settings["SHOPIFY_STORE"]), Correos(settings), store, False, shop, int(settings["ITEM_GRAMS"]))


class Setup:
    page = "setup.html"
    lock = LOCK
    store = None

    def __init__(self, home, show):
        """show puts another screen in the same page. It receives the finished desk."""
        self.home, self.show = home, show
        self.settings = load_settings(home)
        self.connected = "SHOPIFY_STORE" in self.settings and find_cli(home) is not None
        self.finished = False
        self.shopify = None
        self.actions = {"/api/state": self.state, "/api/shop": self.shop, "/api/save": self.save, "/api/cancel": self.cancel}

    def cancel(self, _=None):
        if self.shopify:
            self.shopify.cancel_login()
        return {}

    def state(self, _):
        # Secrets never go back to the page. It only learns which ones are saved.
        return {"connected": self.connected, "complete": not wrong_settings(self.settings),
                "saved": [n for n in self.settings if n.endswith("SECRET")],
                "values": {n: v for n, v in self.settings.items() if not n.endswith("SECRET")}}

    def shop(self, body):
        with self.lock:
            if self.finished:
                raise Stop("finished")
            store = find_shop(str(body.get("shop") or ""))
            self.shopify = shopify = Shopify(find_cli(self.home) or install_cli(self.home), store)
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
            # An old tab must not touch an open desk, or save the keys of one shop in another.
            if self.finished or body.get("SHOPIFY_STORE") != self.settings.get("SHOPIFY_STORE"):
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
                self.show(make_desk(settings, self.home))
                self.finished = True
            return {"wrong": wrong}
