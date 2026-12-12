"""Verify the paired loopback receiver in a disposable Compose project."""
import json
from urllib.error import HTTPError
from urllib.request import Request, urlopen

base = "http://127.0.0.1:8090/"
with urlopen(base + "import.user.js", timeout=5) as response:
    script = response.read().decode()
    assert "function collectCards" in script and "GM_xmlhttpRequest" in script

request = Request(base + "capture", data=b"My hemoglobin level\n142 g/L\nMy collection volume\n450 ml")
try:
    urlopen(request, timeout=5)
except HTTPError as error:
    assert error.code == 403
else:
    raise AssertionError("Receiver accepted a plain cross-origin form submission")

request.add_header("X-Donor-Import", "1")
with urlopen(request, timeout=15) as response:
    assert json.load(response)["imported"] == 2
