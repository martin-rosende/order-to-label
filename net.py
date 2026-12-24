"""HTTP calls that never follow redirects, so keys only go where we send them."""

import http.client
import json
import os
import ssl
import urllib.error
import urllib.request


class Stop(Exception):
    """A known reason to stop. The page turns the code into a sentence."""

    def __init__(self, code, detail=""):
        super().__init__(code)
        self.code = code
        self.detail = detail


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


NETWORK_ERRORS = (OSError, http.client.HTTPException)

# Some Python installs on Mac come without certificates. The system has its own copy.
certificates = ssl.create_default_context()
if not certificates.get_ca_certs() and os.path.exists("/etc/ssl/cert.pem"):
    certificates.load_verify_locations("/etc/ssl/cert.pem")
opener = urllib.request.build_opener(NoRedirect, urllib.request.HTTPSHandler(context=certificates))


def post(url, data, headers):
    """Return (status, parsed JSON or None). Raises one of NETWORK_ERRORS if there is no answer."""
    headers = {"User-Agent": "order-to-label", "Accept": "application/json", **headers}
    request = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with opener.open(request, timeout=45) as response:
            status, body = response.status, response.read()
    except urllib.error.HTTPError as error:
        with error:
            status, body = error.code, error.read()
    try:
        return status, json.loads(body)
    except ValueError:
        return status, None
