"""Container-local ACA readiness; no ingress or business calls."""

import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread


def enabled():
    return os.getenv("ACA_BACKGROUND_READINESS") == "true"


class Readiness:
    deadline = 0.0

    def __init__(self):
        state = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(
                    404 if self.path != "/readyz" else 200 if time.monotonic() < state.deadline else 503
                )
                self.end_headers()

            def log_message(self, *_):
                return

        server = ThreadingHTTPServer(("0.0.0.0", 8081), Handler)
        Thread(target=server.serve_forever, daemon=True).start()

    def working(self):
        self.deadline = time.monotonic() + 600

    def healthy(self):
        self.deadline = time.monotonic() + 30

    def failed(self):
        self.deadline = 0
