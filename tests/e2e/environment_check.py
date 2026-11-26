"""Read-only HTTP and owned loopback readiness checks; never authenticates."""
import argparse
import hashlib
import re
import socket
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from run_evidence import save


def read(url):
    try:
        with urlopen(Request(url, headers={"Cache-Control": "no-store"}), timeout=8) as response:
            return response.status, response.read()
    except HTTPError as error:
        return error.code, error.read()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("before", "ready", "cleanup"))
    args = parser.parse_args()
    if args.action == "before":
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 5189))
        result = {"port": 5189, "bind_available": True, "shared": {}}
        for path in ("/", "/api/health", "/api/v1/admin/requests",
                     "/api/v1/admin/resources", "/api/v1/admin/applicants"):
            status, body = read("http://127.0.0.1:8080" + path)
            result["shared"][path] = {"http": status, "sha256": hashlib.sha256(body).hexdigest()}
            assert status == (401 if "/admin/" in path else 200)
            if path == "/":
                result["asset_paths"] = re.findall(r'(?:src|href)="(/assets/[^"]+)"', body.decode())
        for path in result["asset_paths"]:
            status, body = read("http://127.0.0.1:8080" + path)
            result["shared"][path] = {"http": status, "sha256": hashlib.sha256(body).hexdigest()}
            assert status == 200
        save("environment-before.json", result)
        print(result)
    elif args.action == "ready":
        deadline = time.monotonic() + 25
        while True:
            try:
                status, body = read("http://127.0.0.1:5189/")
                assert status == 200 and b"/src/main.jsx" in body
                status_js, js = read("http://127.0.0.1:5189/src/main.jsx")
                assert status_js == 200 and b"function App" in js
                save("isolated-http-ready.json", {
                    "url": "http://127.0.0.1:5189", "http": status,
                    "source_js_http": status_js, "js_sha256": hashlib.sha256(js).hexdigest()})
                print("HTTP root and transformed source ready")
                break
            except URLError as error:
                if getattr(error.reason, "winerror", None) == 10013:
                    raise
                if time.monotonic() > deadline:
                    raise
                time.sleep(0.25)
    else:
        with socket.socket() as probe:
            probe.settimeout(3)
            result = probe.connect_ex(("127.0.0.1", 5189))
        assert result != 0, "Owned service still listening"
        save("cleanup.json", {"port": 5189, "connect_ex": result, "closed": True})
        print("Owned port no longer listening")


if __name__ == "__main__":
    main()
