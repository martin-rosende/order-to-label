"""Envía pedidos de Shopify con tu propio contrato de Correos.

  python3 order_to_label.py          abre la app (la primera vez te ayuda a configurarla)
  python3 order_to_label.py --demo   la abre con pedidos inventados

La app de Mac lo arranca con --window: escribe la dirección y no abre el navegador.
"""

import http.client
import os
import secrets
import sys
import tempfile
import threading
import webbrowser
from contextlib import contextmanager
from pathlib import Path

from app.demo import DemoCorreos, DemoShopify
from app.desk import Desk
from app.net import NETWORK_ERRORS, Stop
from app.server import PORT, open_server, sign
from app.setup import HOME, Setup, load_settings, make_desk, use_own_node, wrong_settings
from app.shipping import LOCK, Store
from app.shopify import find_cli


def is_open(link):
    """Is our own program on the port? After a crash the link stays, and another program may be there.

    The key is not sent. The other side must prove that it has the same one.
    """
    question = secrets.token_hex(16)
    connection = http.client.HTTPConnection("127.0.0.1", PORT, timeout=5)
    try:
        connection.request("GET", f"/alive?{question}")
        return connection.getresponse().read(200) == sign(link.rpartition("key=")[2], question).encode()
    except NETWORK_ERRORS:
        return False
    finally:
        connection.close()


class App:
    """Shows one screen at a time in the same page: the setup, the desk or the demo."""

    def __init__(self, home):
        self.home = home
        self.key = secrets.token_urlsafe(32)
        self.demo_folder = tempfile.TemporaryDirectory()
        self.server = None
        self.actions = {"/api/orders-screen": self.show_orders, "/api/setup-screen": self.show_setup,
                        "/api/demo-screen": self.show_demo, "/api/quit": self.quit}
        self.screen = Setup(home, self.show)
        self.show_orders()

    def show(self, screen):
        self.screen = screen

    @contextmanager
    def nothing_running(self):
        """Wait for a shipment in progress. A login is not worth the wait."""
        self.screen.cancel()
        if not LOCK.acquire(timeout=120):
            raise Stop("busy")
        try:
            yield
        finally:
            LOCK.release()

    def show_orders(self, _=None):
        with self.nothing_running():
            settings = load_settings(self.home)
            ready = not wrong_settings(settings) and find_cli(self.home)
            self.show(make_desk(settings, self.home) if ready else Setup(self.home, self.show))
        return {}

    def show_setup(self, _):
        with self.nothing_running():
            self.show(Setup(self.home, self.show))
        return {}

    def show_demo(self, _=None):
        folder = Path(self.demo_folder.name) / secrets.token_hex(4)  # every demo starts fresh
        with self.nothing_running():
            self.show(Desk(DemoShopify(), DemoCorreos(), Store(folder), True, "demo", 300))
        return {}

    def quit(self, _):
        with self.nothing_running():
            threading.Thread(target=self.server.shutdown).start()
        return {}


def main():
    if sys.argv[1:] not in ([], ["--demo"], ["--window"]):
        sys.exit(__doc__)
    window = sys.argv[1:] == ["--window"]
    show_page = (lambda link: print(link, flush=True)) if window else webbrowser.open
    HOME.mkdir(mode=0o700, exist_ok=True)
    use_own_node(HOME)
    link_file = HOME / "link"
    app = App(HOME)
    try:
        app.server = open_server(app)
    except OSError:
        # It is open already, so show that page instead of a second copy.
        if link_file.exists() and is_open(link := link_file.read_text()):
            if sys.argv[1:] == ["--demo"]:
                sys.exit("order-to-label ya está abierto, quizá con pedidos reales. Ciérralo y abre la demo otra vez.")
            show_page(link)
            sys.exit(3 if window else 0)  # the Mac window must know that this is not its own copy
        sys.exit(f"Otro programa usa el puerto {PORT}. Ciérralo y abre order-to-label otra vez.")
    if sys.argv[1:] == ["--demo"]:
        app.show_demo()
    link = f"http://127.0.0.1:{PORT}/?key={app.key}"
    with os.fdopen(os.open(link_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as file:
        file.write(link)
    if not window:
        print(f"order-to-label está abierto en tu navegador: {link}\nPulsa Ctrl+C para cerrarlo.", flush=True)
    show_page(link)
    try:
        app.server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        app.screen.cancel()  # a login that waits must not stop the program from closing
        app.server.server_close()
        link_file.unlink()
        app.demo_folder.cleanup()


if __name__ == "__main__":
    main()
