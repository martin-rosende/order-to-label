"""Ship Shopify orders with your own Correos contract.

  python3 order_to_label.py --demo   try it with made-up orders
  python3 order_to_label.py setup    save your keys and test them
  python3 order_to_label.py          open the shipping desk
"""

import getpass
import os
import re
import shutil
import subprocess
import sys
import tempfile
import webbrowser
from pathlib import Path

from correos import Correos
from demo import DemoCorreos, DemoShopify
from desk import PORT, Desk, open_server
from net import Stop
from shipping import Store
from shopify import Shopify, find_cli

# Outside the project folder, so keys and labels can never end up in git.
HOME = Path.home() / ".order-to-label"
KEYS = HOME / ".env"

# name, question, pattern for a valid answer
QUESTIONS = (
    ("SHOPIFY_STORE", "Shop address, like my-shop.myshopify.com", r"[a-z0-9][a-z0-9-]*\.myshopify\.com"),
    ("ITEM_GRAMS", "Usual weight of one item in grams, for orders with no weight in Shopify", r"[1-9]\d{0,4}"),
    ("CORREOS_CLIENT_ID", "Correos ID client ID (login)", r"\S+"),
    ("CORREOS_CLIENT_SECRET", "Correos ID client secret (login)", r"\S+"),
    ("CORREOS_PORTAL_CLIENT_ID", "Correos developer portal client ID (API)", r"\S+"),
    ("CORREOS_PORTAL_CLIENT_SECRET", "Correos developer portal client secret (API)", r"\S+"),
    ("CORREOS_CLIENTE", "Correos customer number", r"\d+"),
    ("CORREOS_CONTRATO", "Correos contract number", r"\d+"),
    ("CORREOS_ETIQUETADOR", "Correos labeller code", r"[A-Za-z0-9]{4}"),
    ("SENDER_NAME", "Sender: name on the label", r".+"),
    ("SENDER_STREET", "Sender: street, without the number", r".+"),
    ("SENDER_NUMBER", "Sender: street number", r".+"),
    ("SENDER_CITY", "Sender: city", r".+"),
    ("SENDER_POSTCODE", "Sender: postcode", r"(0[1-9]|[1-4]\d|5[0-2])\d{3}"),
    ("SENDER_PHONE", "Sender: phone, 9 digits", r"[6-9]\d{8}"),
    ("SENDER_EMAIL", "Sender: email", r"\S+@\S+"),
)


def load_settings():
    if not KEYS.exists():
        return {}
    lines = KEYS.read_text(encoding="utf-8").splitlines()
    return dict(line.split("=", 1) for line in lines if "=" in line)


def save_settings(settings):
    HOME.mkdir(mode=0o700, exist_ok=True)
    temporary = KEYS.with_name(".env.tmp")
    handle = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(handle, "w", encoding="utf-8") as file:
        file.writelines(f"{name}={value}\n" for name, value in settings.items())
    os.replace(temporary, KEYS)


def missing_settings(settings):
    return [name for name, _, pattern in QUESTIONS if not re.fullmatch(pattern, settings.get(name, ""))]


def setup():
    print("Your keys stay on this computer, in", KEYS)
    print("Press Enter to keep a saved value. Secrets do not show while you type.\n")
    settings = load_settings()
    for name, question, pattern in QUESTIONS:
        saved = settings.get(name, "")
        ask = getpass.getpass if name.endswith("SECRET") else input
        while True:
            answer = ask(f"{question}{' [saved]' if saved else ''}: ").strip() or saved
            if re.fullmatch(pattern, answer):
                break
            print("  That does not look right. Try again.")
        settings[name] = answer
        save_settings(settings)
    try:
        Correos(settings).login()
        print("\nCorreos: login OK. The portal keys and contract are only used by the first real shipment.")
    except Stop as stop:
        print(f"\nCorreos: login failed ({stop.detail}). Check the Correos ID client ID and secret.")
    connect_shopify(settings["SHOPIFY_STORE"])
    print("Shopify: OK. Open the desk with: python3 order_to_label.py")


def connect_shopify(store):
    """Return a working connection. Installs Shopify's tool or opens the login if needed."""
    cli = find_cli(HOME)
    if not cli:
        npm = shutil.which("npm")
        if not npm:
            sys.exit("Shopify's tool needs Node.js. Install it from https://nodejs.org and run this again.")
        if input("Shopify's official tool is missing. Install it now? [y/n] ").strip().lower() not in ("y", "yes", "s", "si", "sí"):
            sys.exit("It is needed to read your orders.")
        HOME.mkdir(mode=0o700, exist_ok=True)
        subprocess.run([npm, "install", "--prefix", str(HOME), "@shopify/cli@5"])
        cli = find_cli(HOME) or sys.exit("The install failed.")
    shopify = Shopify(cli, store)
    try:
        shopify.orders()
    except Stop:
        print("Approve the access in your browser.")
        if not shopify.login():
            sys.exit("Shopify login was not finished. Run this again.")
        try:
            shopify.orders()
        except Stop as stop:
            sys.exit(f"Shopify did not answer: {stop.detail or stop.code}")
    return shopify


def main():
    arguments = sys.argv[1:]
    if arguments == ["setup"]:
        return setup()
    if arguments == ["--demo"]:
        with tempfile.TemporaryDirectory() as folder:
            return run(Desk(DemoShopify(), DemoCorreos(), Store(Path(folder) / "demo"), True, "demo", 300))
    if arguments:
        sys.exit(__doc__)
    settings = load_settings()
    if missing_settings(settings):
        sys.exit("Some settings are missing. Run: python3 order_to_label.py setup\n"
                 "Or try it with made-up orders: python3 order_to_label.py --demo")
    shop = settings["SHOPIFY_STORE"].split(".")[0]
    shopify = connect_shopify(settings["SHOPIFY_STORE"])
    run(Desk(shopify, Correos(settings), Store(HOME / "shipments" / shop), False, shop, int(settings["ITEM_GRAMS"])))


def run(desk):
    try:
        server = open_server(desk)
    except OSError:
        sys.exit(f"Port {PORT} is busy. The desk is probably open already.")
    link = f"http://127.0.0.1:{PORT}/?key={desk.key}"
    print(f"Shipping desk{' (demo)' if desk.demo else ''}: {link}\nPress Ctrl+C to close it.", flush=True)
    webbrowser.open(link)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nClosing.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
