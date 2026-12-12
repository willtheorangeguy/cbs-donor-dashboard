"""Verify the bundled receiver and userscript in a disposable Compose project."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import subprocess
from tempfile import TemporaryDirectory
from threading import Event, Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

BASE = "http://127.0.0.1:8090/"
RECEIVED = Event()
# The fixture implements the userscript-manager APIs and uses the real receiver.
ADAPTER = """
<script>
function GM_setValue(key, value) { sessionStorage.setItem(key, value); }
function GM_getValue(key, fallback) { return sessionStorage.getItem(key) ?? fallback; }
function GM_xmlhttpRequest(request) {
    fetch(new URL(request.url).pathname, {
        method: request.method, headers: request.headers, body: request.data
    }).then(async response => request.onload({
        status: response.status, responseText: await response.text()
    })).catch(request.onerror);
}
</script>
"""


class Fixture(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/en/dashboard":
            page = ("<!doctype html><meta charset='utf-8'>"
                    "<p>My hemoglobin level</p><p>146 g/L</p>"
                    "<p>My collection volume</p><p>460 ml</p>"
                    "<p>Days until my next eligible blood donation</p><p>January 4, 2027</p>"
                    + ADAPTER + "<script src='/import.user.js'></script>")
            self.send_content(200, "text/html", page.encode())
        elif self.path == "/import.user.js":
            self.send_content(200, "application/javascript", self.server.userscript.encode())
        else:
            self.send_error(404)

    def do_POST(self):
        payload = self.rfile.read(int(self.headers["Content-Length"]))
        upstream = Request(BASE + self.path[1:], data=payload, headers={
            "X-Donor-Import": self.headers.get("X-Donor-Import", ""),
        })
        try:
            with urlopen(upstream, timeout=10) as response:
                self.send_content(response.status, "application/json", response.read())
        except HTTPError as error:
            self.send_content(error.code, "application/json", error.read())
            return
        if self.path == "/firefox-status" and payload == b"ready":
            RECEIVED.set()

    def send_content(self, status, content_type, data):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def check_receiver():
    with urlopen(BASE + "import.user.js", timeout=5) as response:
        script = response.read().decode()
        assert "function collectCards" in script and "GM_xmlhttpRequest" in script

    request = Request(BASE + "capture", data=b"My hemoglobin level\n142 g/L\nMy collection volume\n450 ml")
    try:
        urlopen(request, timeout=5)
    except HTTPError as error:
        assert error.code == 403
    else:
        raise AssertionError("Receiver accepted a plain cross-origin form submission")

    request.add_header("X-Donor-Import", "1")
    with urlopen(request, timeout=15) as response:
        assert json.load(response)["imported"] == 2
    return script


def main():
    with ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as server, TemporaryDirectory() as profile:
        server.userscript = check_receiver()
        Thread(target=server.serve_forever, daemon=True).start()
        firefox = subprocess.Popen([
            "firefox-esr", "--headless", "--no-remote", "--profile", profile,
            f"http://127.0.0.1:{server.server_port}/en/dashboard",
        ])
        try:
            if not RECEIVED.wait(timeout=45):
                raise AssertionError(f"Firefox did not complete the fixture import (exit status {firefox.poll()})")
            print("Firefox imported the synthetic page and reported ready.")
        finally:
            if firefox.poll() is None:
                firefox.terminate()
            firefox.wait(timeout=15)
            server.shutdown()


if __name__ == "__main__":
    main()
