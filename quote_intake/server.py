#!/usr/bin/env python3
"""Personal auto quote intake: phone-friendly form + JSON API. Stdlib only.

Run:  python3 -m quote_intake.server [--host 0.0.0.0] [--port 8780]

Routes
  GET  /                               intake form
  POST /api/license-scan               multipart: "barcode" text and/or
                                       "back"/"front" photos -> driver fields
  POST /api/vin-scan                   multipart: "barcode" text and/or
                                       "photo" of the VIN sticker -> vin
  POST /api/quote-requests             multipart: "data" (JSON) + photo files
  GET  /api/quote-requests             list saved requests (summary)
  GET  /api/quote-requests/<id>        one saved request
  GET  /api/quote-requests/<id>/photos/<file>
"""

import argparse
import hmac
import html
import http.server
import json
import os
import re
import socketserver
import threading
import time
from email.parser import BytesParser
from email.policy import HTTP
from urllib.parse import urlparse

from . import license, plate, vehicle_data, vin
from .schema import ValidationError, normalize
from .storage import MAX_PHOTO_BYTES, PhotoError, QuoteStore, sniff_image

STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
STATIC_IMAGES = {"vin-door.svg", "vin-windshield.svg"}  # VIN guide pictures
MAX_BODY_BYTES = 45 * 1024 * 1024  # GUESS: 4 photos at ~10 MB plus JSON
DEFAULT_PORT = 8780

# California requires the agency's license number on written quotes and quote
# emails. Set these before going live; they appear on the form and are saved
# on every quote request.
AGENCY = {
    "name": os.environ.get("AGENCY_NAME", "Candor Insurance Services"),
    "ca_license_number": os.environ.get("AGENCY_CA_LICENSE", "0M47039"),
}


def agency_token():
    """Shared secret for agency staff (price entry, request list, photos).
    Without it those routes are switched off."""
    return os.environ.get("AGENCY_TOKEN", "")


def agency_line():
    parts = [AGENCY["name"], f"CA License #{AGENCY['ca_license_number']}"
             if AGENCY["ca_license_number"] else ""]
    return " · ".join(p for p in parts if p)


def parse_multipart(content_type, body):
    """Return ({field: str}, {field: bytes}) from a multipart/form-data body."""
    msg = BytesParser(policy=HTTP).parsebytes(
        b"Content-Type: " + content_type.encode("latin-1") + b"\r\n\r\n" + body)
    if not msg.is_multipart():
        raise ValueError("Expected multipart/form-data")
    fields, files = {}, {}
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if not name:
            continue
        payload = part.get_payload(decode=True) or b""
        if part.get_filename() is not None:
            if payload:
                files[name] = payload
        else:
            fields[name] = payload.decode("utf-8", "replace")
    return fields, files


class Handler(http.server.BaseHTTPRequestHandler):
    store: QuoteStore = None
    server_version = "QuoteIntake/0.1"

    def log_message(self, fmt, *args):
        # Keep request logs free of anything but method/path/status.
        print("%s %s" % (self.address_string(), fmt % args))

    def _json(self, status, obj):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _file(self, path, mime):
        with open(path, "rb") as f:
            self._bytes(f.read(), mime)

    def _bytes(self, data, mime):
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        parts = [p for p in urlparse(self.path).path.split("/") if p]
        if len(parts) == 2 and parts[0] == "img" and parts[1] in STATIC_IMAGES:
            with open(os.path.join(STATIC_DIR, parts[1]), "rb") as f:
                return self._bytes(f.read(), "image/svg+xml")
        if parts == ["privacy"]:
            with open(os.path.join(STATIC_DIR, "privacy-notice.md"), encoding="utf-8") as f:
                return self._bytes(render_notice(f.read()).encode(), "text/html; charset=utf-8")
        if not parts or parts == ["index.html"]:
            return self._page("index.html")
        if len(parts) == 2 and parts[0] == "quote":
            return self._page("results.html")
        if parts == ["agency"]:
            return self._page("agency.html")
        if len(parts) == 3 and parts[:2] == ["api", "vin-decode"]:
            # Year, make and model for a VIN (only the VIN goes to NHTSA).
            return self._json(200, {"vehicle": vehicle_data.decode(parts[2])})
        if parts[:2] != ["api", "quote-requests"]:
            return self._json(404, {"error": "Not found"})
        try:
            if len(parts) == 4 and parts[3] == "results":
                # Public by its unguessable id; carries no personal details.
                return self._json(200, self.store.results(parts[2]))
            if not self._agency_ok():
                return self._json(403, {"error": "Agency sign-in required"})
            if len(parts) == 2:
                return self._json(200, {"quote_requests": self.store.list()})
            if len(parts) == 3:
                return self._json(200, self.store.get(parts[2]))
            if len(parts) == 5 and parts[3] == "photos":
                path = self.store.photo_path(parts[2], parts[4])
                ext = path.rsplit(".", 1)[1]
                mime = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp",
                        "heic": "image/heic"}[ext]
                return self._file(path, mime)
        except KeyError:
            return self._json(404, {"error": "Not found"})
        return self._json(404, {"error": "Not found"})

    def _page(self, name):
        with open(os.path.join(STATIC_DIR, name), encoding="utf-8") as f:
            page = f.read().replace("{{AGENCY_LINE}}", html.escape(agency_line()))
        return self._bytes(page.encode(), "text/html; charset=utf-8")

    def _agency_ok(self):
        tok = agency_token()
        got = self.headers.get("Authorization", "")
        return bool(tok) and hmac.compare_digest(got.encode(), f"Bearer {tok}".encode())

    def _small_json(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = -1
        if not 0 < length <= 65536:
            raise ValueError("Bad request size")
        data = json.loads(self.rfile.read(length))
        if not isinstance(data, dict):
            raise ValueError("Expected a JSON object")
        return data

    def _quote_action(self, request_id, action):
        if action == "prices" and not self._agency_ok():
            return self._json(403, {"error": "Agency sign-in required"})
        try:
            data = self._small_json()
            if action == "prices":
                term = data.get("term_months")
                self.store.set_prices(request_id, str(data.get("carrier", "")),
                                      int(term) if str(term).isdigit() else 0,
                                      data.get("prices") or {}, data.get("quote_numbers") or {})
            else:
                self.store.set_choice(request_id, str(data.get("package", "")),
                                      str(data.get("carrier", "")))
        except KeyError:
            return self._json(404, {"error": "Not found"})
        except ValueError as e:
            return self._json(422, {"error": str(e)})
        return self._json(200, self.store.results(request_id))

    def do_POST(self):
        route = urlparse(self.path).path.rstrip("/")
        m = re.fullmatch(r"/api/quote-requests/([^/]+)/(prices|choice)", route)
        if m:
            return self._quote_action(m.group(1), m.group(2))
        if route == "/api/license-scan":
            return self._license_scan()
        if route == "/api/vin-scan":
            return self._vin_scan()
        if route == "/api/plate-scan":
            return self._vin_scan(kind="plate")
        if route != "/api/quote-requests":
            return self._json(404, {"error": "Not found"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return self._json(400, {"error": "Bad Content-Length"})
        if length <= 0:
            return self._json(400, {"error": "Empty request"})
        if length > MAX_BODY_BYTES:
            return self._json(413, {"error": "Upload too large (45 MB max)"})
        body = self.rfile.read(length)
        ctype = self.headers.get("Content-Type", "")
        try:
            if ctype.startswith("multipart/form-data"):
                fields, files = parse_multipart(ctype, body)
                raw = json.loads(fields.get("data", "{}"))
            elif ctype.startswith("application/json"):
                raw, files = json.loads(body), {}
            else:
                return self._json(415, {"error": "Send multipart/form-data or JSON"})
        except (ValueError, UnicodeDecodeError):
            return self._json(400, {"error": "Could not read the form data"})

        try:
            record = normalize(raw)
            record["agency"] = dict(AGENCY)
            stored = self.store.create(record, files)
        except ValidationError as e:
            return self._json(422, {"error": "Please fix the highlighted fields",
                                    "fields": e.errors})
        except PhotoError as e:
            return self._json(422, {"error": str(e)})
        return self._json(201, {"id": stored["id"], "status": stored["status"]})


    def _license_scan(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = -1
        if not 0 < length <= 2 * MAX_PHOTO_BYTES + 65536:
            return self._json(413 if length > 0 else 400, {"error": "Bad upload size"})
        ctype = self.headers.get("Content-Type", "")
        if not ctype.startswith("multipart/form-data"):
            return self._json(415, {"error": "Send multipart/form-data"})
        try:
            fields, files = parse_multipart(ctype, self.rfile.read(length))
        except ValueError:
            return self._json(400, {"error": "Could not read the upload"})
        front_mime = "image/jpeg"
        for key in ("front", "back"):
            if key in files:
                kind = sniff_image(files[key])
                if not kind:
                    return self._json(422, {"error": f"The {key} photo is not an image"})
                if key == "front":
                    front_mime = kind[1]
        result = license.scan(barcode_text=fields.get("barcode", "")[:4000],
                              back=files.get("back"), front=files.get("front"),
                              front_mime=front_mime)
        return self._json(200, result)


    def _vin_scan(self, kind="vin"):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = -1
        if not 0 < length <= MAX_PHOTO_BYTES + 65536:
            return self._json(413 if length > 0 else 400, {"error": "Bad upload size"})
        ctype = self.headers.get("Content-Type", "")
        if not ctype.startswith("multipart/form-data"):
            return self._json(415, {"error": "Send multipart/form-data"})
        try:
            fields, files = parse_multipart(ctype, self.rfile.read(length))
        except ValueError:
            return self._json(400, {"error": "Could not read the upload"})
        photo, mime = files.get("photo"), "image/jpeg"
        if photo:
            sniffed = sniff_image(photo)
            if not sniffed:
                return self._json(422, {"error": f"The {'plate' if kind == 'plate' else 'VIN'} photo is not an image"})
            mime = sniffed[1]
        if kind == "plate":
            return self._json(200, plate.scan(photo=photo, mime=mime))
        return self._json(200, vin.scan(barcode_text=fields.get("barcode", "")[:500],
                                        photo=photo, mime=mime))


def render_notice(md):
    """Tiny Markdown-to-HTML for the privacy notice (headings, lists, bold)."""
    out, in_list = [], False
    for line in md.splitlines():
        text = html.escape(line.strip())
        text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
        if text.startswith("- "):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{text[2:]}</li>")
            continue
        if in_list:
            out.append("</ul>")
            in_list = False
        if text.startswith("## "):
            out.append(f"<h2>{text[3:]}</h2>")
        elif text.startswith("# "):
            out.append(f"<h1>{text[2:]}</h1>")
        elif text:
            out.append(f"<p>{text}</p>")
    if in_list:
        out.append("</ul>")
    return ("<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<title>Privacy notice</title><style>body{font:16px/1.5 -apple-system,Segoe UI,"
            "Roboto,sans-serif;max-width:680px;margin:0 auto;padding:20px;color:#1F2328}"
            "h1{font-size:24px}h2{font-size:19px;margin-top:24px}</style></head><body>"
            + "\n".join(out) + "</body></html>")


def purge_loop(store, every_seconds=6 * 3600):
    while True:
        try:
            purged = store.purge_photos()
            if purged:
                print(f"Deleted photos for {len(purged)} request(s) past the retention period")
        except Exception as e:  # keep the server running
            print(f"Photo purge failed: {e}")
        time.sleep(every_seconds)


class ThreadingServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def photo_reading_status():
    """One line for the Terminal: can this window read license, VIN and plate photos?"""
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return "Photo reading: OFF. The anthropic package isn't installed (pip install anthropic)."
    if not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")):
        return ("Photo reading: probably OFF. No ANTHROPIC_API_KEY is set in this Terminal window. "
                "Stop with Ctrl+C, enter the key, and start again.")
    return "Photo reading: ON (API key found in this window)."


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--host", default="127.0.0.1",
                    help="use 0.0.0.0 to open the form from a phone on the same Wi-Fi")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--data-dir", default=None)
    args = ap.parse_args()

    Handler.store = QuoteStore(args.data_dir)
    server = ThreadingServer((args.host, args.port), Handler)
    threading.Thread(target=purge_loop, args=(Handler.store,), daemon=True).start()
    print(f"Quote intake running at http://{args.host}:{args.port}")
    print(f"Saving requests to {Handler.store.data_dir}")
    print(photo_reading_status())
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
