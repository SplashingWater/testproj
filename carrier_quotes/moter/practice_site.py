"""Local practice copy of the quote pages, for testing the filler."""

import contextlib
import http.server
import json
import os
import threading

from .plan import STATE_NAMES

PAGE = os.path.join(os.path.dirname(__file__), "practice.html")


class _Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        with open(PAGE, encoding="utf-8") as f:
            body = f.read().replace("__STATES__", json.dumps(sorted(STATE_NAMES.values()))).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@contextlib.contextmanager
def serve():
    """Yield the practice site's address while it runs."""
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/"
    finally:
        server.shutdown()
        server.server_close()
