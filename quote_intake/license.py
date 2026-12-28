"""Read driver details from a driver license.

Two sources, tried in order:

1. The PDF417 barcode on the back. Every US (and Canadian) license encodes the
   holder's name, date of birth, sex, address and license number in it using
   the AAMVA standard, so this is exact when it can be read. The browser
   decodes the barcode where it can (BarcodeDetector) and sends us the text;
   if the optional `zxingcpp` package is installed we also try on the server.
2. An AI read of the front photo with Claude, if the optional `anthropic`
   package is installed and credentials are configured.

Everything returned is a suggestion: the form shows it for the user to check.
"""

import base64
import json
import sys
import re
from datetime import date

# ─── AAMVA barcode parsing ────────────────────────────────────────────────────

# Sex as recorded on the card (AAMVA DBC: 1 male, 2 female, 9 not specified).
# Some carriers require it on the application. California bars it as a
# rating factor, so it is collected only to pass on, never to price.
_SEX = {"1": "male", "2": "female", "M": "male", "F": "female"}

def _aamva_date(text, country):
    digits = re.sub(r"\D", "", text or "")
    if len(digits) != 8:
        return ""
    # US cards use MMDDCCYY; Canadian cards use CCYYMMDD.
    if country == "CAN":
        y, m, d = digits[:4], digits[4:6], digits[6:8]
    else:
        y, m, d = digits[4:8], digits[:2], digits[2:4]
    try:
        return date(int(y), int(m), int(d)).isoformat()
    except ValueError:
        return ""


# Issuer Identification Numbers from the AAMVA header. Only CA and its
# neighbours for now; other states fall back to the address state.
_IIN = {"636014": "CA", "636016": "AZ", "636049": "NV", "636029": "OR"}


def _issuer_state(text):
    m = re.search(r"ANSI ?(\d{6})", text)
    return _IIN.get(m.group(1), "") if m else ""


def parse_aamva(text):
    """Parse decoded PDF417 text from a license. Returns a dict or None."""
    if not text or "ANSI" not in text and "AAMVA" not in text:
        return None
    # Elements are 3-letter codes starting with D, one per line, after the
    # header. The first element shares a line with the "DL"/"ID" subfile type.
    start = re.search(r"(?:DL|ID)(?=D[A-Z]{2})", text[text.find("ANSI"):] if "ANSI" in text else text)
    body = (text[text.find("ANSI"):] if "ANSI" in text else text)[start.end():] if start else text
    elems = {}
    for line in re.split(r"[\r\n\x1e]+", body):
        m = re.match(r"^\s*(D[A-Z]{2})(.*)$", line)
        if m and m.group(1) not in elems:
            elems[m.group(1)] = m.group(2).strip()
    if "DAQ" not in elems:
        return None

    first = elems.get("DAC") or ""
    middle = elems.get("DAD") or ""
    last = elems.get("DCS") or ""
    if not first and elems.get("DCT"):  # older versions: "FIRST,MIDDLE" or "FIRST MIDDLE"
        parts = re.split(r"[ ,]+", elems["DCT"], maxsplit=1)
        first, middle = parts[0], (parts[1] if len(parts) > 1 else middle)
    if not last and elems.get("DAA"):  # version 1: "LAST,FIRST,MIDDLE"
        parts = [p.strip() for p in elems["DAA"].split(",")]
        last = parts[0]
        first = first or (parts[1] if len(parts) > 1 else "")
        middle = middle or (parts[2] if len(parts) > 2 else "")
    if middle.upper() in ("NONE", "UNAVL"):
        middle = ""

    country = (elems.get("DCG") or "USA").upper()
    zip_code = re.sub(r"\D", "", elems.get("DAK", ""))
    zip_code = zip_code[:5] + ("-" + zip_code[5:9] if len(zip_code) >= 9
                               and zip_code[5:9] != "0000" else "")

    out = {
        "first_name": first.title(),
        "middle_name": middle.title(),
        "last_name": last.title(),
        "date_of_birth": _aamva_date(elems.get("DBB"), country),
        "gender": _SEX.get((elems.get("DBC") or "")[:1].upper(), ""),
        "license_number": re.sub(r"\s", "", elems["DAQ"]).upper(),
        "license_state": _issuer_state(text) or (elems.get("DAJ") or "").upper()[:2],
        "license_issued": _aamva_date(elems.get("DBD"), country),
        "license_expires": _aamva_date(elems.get("DBA"), country),
        "address": {
            "street": " ".join(filter(None, [elems.get("DAG"), elems.get("DAH")])).title(),
            "city": (elems.get("DAI") or "").title(),
            "state": (elems.get("DAJ") or "").upper()[:2],
            "zip": zip_code,
        },
    }
    return out


def decode_barcode_image(image_bytes):
    """Decode a PDF417 barcode from an image, if zxingcpp + Pillow exist."""
    try:
        import io

        import zxingcpp
        from PIL import Image
    except ImportError:
        return None
    try:
        img = Image.open(io.BytesIO(image_bytes))
        img.load()
    except Exception:
        return None
    for result in zxingcpp.read_barcodes(img, formats=zxingcpp.BarcodeFormat.PDF417):
        if result.text:
            return result.text
    return None


# ─── AI read of the front of the card ─────────────────────────────────────────

_FRONT_SCHEMA = {
    "type": "object",
    "properties": {
        "is_driver_license": {"type": "boolean"},
        "first_name": {"type": "string"},
        "middle_name": {"type": "string"},
        "last_name": {"type": "string"},
        "date_of_birth": {"type": "string", "description": "YYYY-MM-DD or empty"},
        "gender": {"type": "string", "enum": ["male", "female", ""],
                   "description": "The SEX field as printed (M or F), or empty"},
        "license_number": {"type": "string"},
        "license_state": {"type": "string", "description": "2-letter issuing state or empty"},
        "license_issued": {"type": "string", "description": "YYYY-MM-DD or empty"},
        "license_expires": {"type": "string", "description": "YYYY-MM-DD or empty"},
        "street": {"type": "string"},
        "city": {"type": "string"},
        "state": {"type": "string"},
        "zip": {"type": "string"},
        "unreadable_fields": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["is_driver_license", "first_name", "middle_name", "last_name",
                 "date_of_birth", "gender", "license_number", "license_state",
                 "license_issued", "license_expires", "street", "city", "state",
                 "zip", "unreadable_fields"],
    "additionalProperties": False,
}

_FRONT_PROMPT = (
    "This is a photo of the front of a US driver license, uploaded by its holder "
    "to get a car insurance quote. Read the printed fields exactly as shown. "
    "Use an empty string for any field you cannot read with confidence, and "
    "list those fields in unreadable_fields. Do not guess digits of the "
    "license number. If the image is not a driver license, set "
    "is_driver_license to false."
)

AI_MODEL = "claude-opus-5-5"
AI_MIMES = {"image/jpeg", "image/png", "image/webp"}


def ai_error_text(e):
    """A plain reason for a failed AI read (never includes the photo or key)."""
    name, msg = type(e).__name__, str(e)
    if name == "AuthenticationError" or "api_key" in msg or "API key" in msg or "auth" in msg.lower():
        return "no working Anthropic API key in the window that started the server"
    if name in ("APIConnectionError", "APITimeoutError"):
        return "couldn't reach the Anthropic API (internet connection)"
    if name == "NotFoundError":
        return "the AI model wasn't found for this API key"
    if name == "PermissionDeniedError":
        return "this API key isn't allowed to use the model"
    if name == "RateLimitError":
        return "API usage limit reached (check credits)"
    return name


def ai_available():
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return False
    return True


def read_front_with_ai(image_bytes, mime):
    """Ask Claude to read the front of the card. Returns a dict or None."""
    if mime not in AI_MIMES:
        return None
    try:
        import anthropic
    except ImportError:
        return None
    client = anthropic.Anthropic()
    response = client.beta.messages.create(
        model=AI_MODEL,
        max_tokens=4000,
        output_config={"effort": "low",
                       "format": {"type": "json_schema", "schema": _FRONT_SCHEMA}},
        # If the main model declines, the API retries on a fallback model.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": mime,
                                         "data": base64.standard_b64encode(image_bytes).decode()}},
            {"type": "text", "text": _FRONT_PROMPT},
        ]}],
    )
    if response.stop_reason in ("refusal", "max_tokens"):
        return None
    text = next((b.text for b in response.content if b.type == "text"), "")
    data = json.loads(text)
    if not data.get("is_driver_license"):
        return None
    return {
        "first_name": data["first_name"].title(),
        "middle_name": data["middle_name"].title(),
        "last_name": data["last_name"].title(),
        "date_of_birth": data["date_of_birth"],
        "gender": data["gender"],
        "license_number": re.sub(r"\s", "", data["license_number"]).upper(),
        "license_state": data["license_state"].upper()[:2],
        "license_issued": data["license_issued"],
        "license_expires": data["license_expires"],
        "address": {"street": data["street"].title(), "city": data["city"].title(),
                    "state": data["state"].upper()[:2], "zip": data["zip"]},
        "unreadable_fields": data["unreadable_fields"],
    }


# ─── Entry point used by the server ───────────────────────────────────────────

def scan(barcode_text="", back=None, front=None, front_mime="image/jpeg", today=None):
    """Return {"source", "fields", "warnings"}; fields is None if nothing read."""
    today = today or date.today()
    fields, source = None, None
    if barcode_text:
        fields, source = parse_aamva(barcode_text), "barcode"
    if not fields and back:
        text = decode_barcode_image(back)
        if text:
            fields, source = parse_aamva(text), "barcode"
    ai_error = None
    if not fields and front and not ai_available():
        ai_error = "the anthropic package isn't installed"
    elif not fields and front:
        try:
            fields, source = read_front_with_ai(front, front_mime), "photo_ai"
            if not fields:
                ai_error = "the photo couldn't be read"
        except Exception as e:  # credentials missing, network, bad JSON
            ai_error = ai_error_text(e)
    warnings = []
    if not fields:
        if ai_error:
            # Shown to the agency in the server window to tell setup problems apart.
            print(f"license-scan: automatic read failed: {ai_error}", file=sys.stderr)
        return {"source": None, "fields": None, "reason": ai_error or "",
                "warnings": ["We couldn't read the license. Please type the details."]}
    exp = fields.get("license_expires")
    if exp and exp < today.isoformat():
        warnings.append("This license looks expired. Carriers need a valid license.")
    if source == "photo_ai":
        warnings.append("Read from the photo. Please double-check every field.")
    return {"source": source, "fields": fields, "warnings": warnings}
