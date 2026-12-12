"""Loopback-only receiver for the Firefox userscript in the paired donor profile."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
TOKEN = Path("/pairing/token")
REFRESH = TOKEN.with_name("refresh")
PERIOD = max(1, int(os.getenv("SYNC_INTERVAL_HOURS", "24"))) * 3600
SETUP = """<!doctype html><meta charset="utf-8"><title>Donor Dashboard</title>
<style>body{max-width:38em;margin:10vh auto;font:20px/1.6 system-ui;color:#173044}li{margin:1em 0}</style>
<h1>Connect Firefox</h1>
<ol><li>Install <a target="_blank" href="https://addons.mozilla.org/en-US/firefox/addon/tampermonkey/">Tampermonkey</a> in this Firefox profile.</li>
<li>Return here and <a href="/import.user.js">install the donor dashboard script</a>. Confirm Install.</li>
<li><a href="https://myaccount.blood.ca/en/dashboard">Open CBS MyAccount</a> and sign in. Leave the dashboard tab open.</li></ol>
<p>Setup is saved in this profile. Close the viewer once the first import appears.</p>"""


def post(endpoint, body):
    request = Request(f"http://web:8000/cbs/{endpoint}/", data=body, headers={
        "Host": "localhost", "Content-Type": "text/plain",
        "Authorization": "Bearer " + TOKEN.read_text().strip(),
    })
    with urlopen(request, timeout=12) as response:
        return json.load(response)


class Receiver(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, body, kind="application/json", status=200):
        content = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self):
        if self.headers.get("Host") != "127.0.0.1:8090":
            return self.send_error(403)
        if self.path == "/":
            return self.reply(SETUP, "text/html")
        if self.path == "/import.user.js":
            script = (ROOT / "import.user.js").read_text() + "\n" + (ROOT / "cards.js").read_text()
            return self.reply(script, "application/javascript")
        self.send_error(404)

    def do_POST(self):
        if self.headers.get("Host") != "127.0.0.1:8090" or self.headers.get("X-Donor-Import") != "1":
            return self.send_error(403)
        if self.path not in ("/capture", "/firefox-status"):
            return self.send_error(404)
        length = self.headers.get("Content-Length", "")
        if not length.isdecimal() or len(length) > 4 or not 0 < int(length) <= 4096:
            return self.send_error(400)
        if not TOKEN.is_file():
            return self.reply('{"error":"Pair Firefox on the overview first."}', status=409)
        try:
            result = post(self.path[1:], self.rfile.read(int(length)))
        except HTTPError as exc:
            return self.reply("{}", status=exc.code)
        except (OSError, ValueError):
            return self.reply("{}", status=503)
        result["period"] = PERIOD
        result["refresh"] = str(REFRESH.stat().st_mtime_ns) if REFRESH.exists() else ""
        self.reply(json.dumps(result))


if __name__ == "__main__":
    HTTPServer(("127.0.0.1", 8090), Receiver).serve_forever()
