"""Ship Shopify orders with your own Correos contract.

  python3 order_to_label.py          open the shipping desk (the first time, it helps you set it up)
  python3 order_to_label.py --demo   try it with made-up orders
  python3 order_to_label.py setup    change your settings
"""

import sys
import tempfile
import webbrowser
from pathlib import Path

from demo import DemoCorreos, DemoShopify
from desk import PORT, Desk, open_server
from setup import HOME, Setup, load_settings, make_desk, wrong_settings
from shipping import Store
from shopify import find_cli


def main():
    arguments = sys.argv[1:]
    if arguments == ["--demo"]:
        with tempfile.TemporaryDirectory() as folder:
            return run(Desk(DemoShopify(), DemoCorreos(), Store(Path(folder) / "demo"), True, "demo", 300))
    if arguments not in ([], ["setup"]):
        sys.exit(__doc__)
    settings = load_settings(HOME)
    if arguments or wrong_settings(settings) or not find_cli(HOME):
        return run(None)
    run(make_desk(settings, HOME))


def run(desk):
    """Serve the desk. With no desk yet, serve the setup page, which turns into the desk."""
    try:
        server = open_server(desk)
    except OSError:
        sys.exit(f"Port {PORT} is busy. The desk is probably open already.")

    def finish(new_desk):
        new_desk.key = server.desk.key
        server.desk = new_desk

    if desk is None:
        server.desk = Setup(HOME, finish)
    link = f"http://127.0.0.1:{PORT}/?key={server.desk.key}"
    print(f"order-to-label is open in your browser: {link}\nKeep this window open. Press Ctrl+C to close it.", flush=True)
    webbrowser.open(link)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nClosing.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
