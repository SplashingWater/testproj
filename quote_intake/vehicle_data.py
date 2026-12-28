"""Year, make and model from a VIN, using NHTSA's free vPIC decoder.

https://vpic.nhtsa.dot.gov/api/ needs no key. Only the VIN is sent: no
customer or agency details. A short timeout keeps a slow answer from
holding up the form; the customer can always type the details instead.
"""

import json
import ssl
import sys
import threading
import urllib.error
import urllib.request

from .vin import VIN_RE, check_digit_ok

VPIC_URL = "https://vpic.nhtsa.dot.gov/api/vehicles/DecodeVinValues/{vin}?format=json"
TIMEOUT_SECONDS = 5
_cache, _lock = {}, threading.Lock()


def parse_vpic(data):
    """Pull {year, make, model} out of a DecodeVinValues answer."""
    row = (data.get("Results") or [{}])[0]
    year = str(row.get("ModelYear") or "").strip()
    make = str(row.get("Make") or "").strip()
    model = str(row.get("Model") or "").strip()
    if not (year.isdigit() and len(year) == 4 and make):
        return None
    return {"year": year, "make": make, "model": model}


def decode(vin, fetch=None):
    """Return {"year", "make", "model"} or None. Never raises."""
    vin = (vin or "").strip().upper()
    if not (VIN_RE.fullmatch(vin) and check_digit_ok(vin)):
        return None
    with _lock:
        if vin in _cache:
            return _cache[vin]
    try:
        data = (fetch or _fetch)(vin)
        result = parse_vpic(data)
    except Exception as e:
        # Log only the kind of failure (never the VIN), e.g. a missing
        # root certificate (SSLCertVerificationError) vs. a timeout.
        print(f"vin-decode lookup failed: {type(e).__name__}", file=sys.stderr)
        return None
    if not result:
        print("vin-decode: no year/make for this VIN", file=sys.stderr)
    if result:
        with _lock:
            _cache[vin] = result
    return result


def _ssl_context():
    """Use certifi's root certificates when installed. The python.org
    installer for macOS doesn't set up system certificates by itself."""
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def _fetch(vin):
    req = urllib.request.Request(VPIC_URL.format(vin=vin),
                                 headers={"User-Agent": "quote-intake/1.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS, context=_ssl_context()) as r:
        return json.loads(r.read(1_000_000))
