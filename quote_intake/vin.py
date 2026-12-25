"""Read a VIN from a photo of the door-jamb sticker or windshield plate.

Same order as the license: a barcode first (decoded in the browser, or on the
server if `zxingcpp` is installed), then an AI read with Claude if the
optional `anthropic` package and credentials are set up. Every result is
checked against the VIN check digit, which catches most misreads.
"""

import base64
import json
import re

from . import license

VIN_RE = re.compile(r"[A-HJ-NPR-Z0-9]{17}")

_TRANSLIT = {**{str(d): d for d in range(10)},
             **dict(zip("ABCDEFGH", range(1, 9))),
             **dict(zip("JKLMN", range(1, 6))), "P": 7, "R": 9,
             **dict(zip("STUVWXYZ", range(2, 10)))}
_WEIGHTS = [8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2]


def check_digit_ok(vin):
    """True if the 9th character matches the North American check digit."""
    if not VIN_RE.fullmatch(vin or ""):
        return False
    total = sum(_TRANSLIT[c] * w for c, w in zip(vin, _WEIGHTS))
    expected = "X" if total % 11 == 10 else str(total % 11)
    return vin[8] == expected


def find_vin(text):
    """Pull a valid VIN out of decoded barcode text, or return ""."""
    text = (text or "").upper()
    # Code 39 VIN barcodes on imports often start with an extra "I".
    candidates = VIN_RE.findall(text) + VIN_RE.findall(text.replace(" ", "").lstrip("I"))
    for c in candidates:
        if check_digit_ok(c):
            return c
    return ""


def decode_barcode_image(image_bytes):
    try:
        import io

        import zxingcpp
        from PIL import Image
    except ImportError:
        return ""
    try:
        img = Image.open(io.BytesIO(image_bytes))
        img.load()
    except Exception:
        return ""
    for result in zxingcpp.read_barcodes(img):
        vin = find_vin(result.text)
        if vin:
            return vin
    return ""


_SCHEMA = {
    "type": "object",
    "properties": {
        "found": {"type": "boolean"},
        "vin": {"type": "string", "description": "17 characters exactly as printed, or empty"},
    },
    "required": ["found", "vin"],
    "additionalProperties": False,
}
_PROMPT = (
    "This photo shows a car's VIN, on the driver door-jamb sticker or the "
    "plate at the base of the windshield. Read the 17-character Vehicle "
    "Identification Number exactly as printed. VINs never contain I, O or Q. "
    "If you cannot read all 17 characters with confidence, set found to false "
    "and vin to an empty string."
)


def read_with_ai(image_bytes, mime):
    if mime not in license.AI_MIMES:
        return ""
    try:
        import anthropic
    except ImportError:
        return ""
    client = anthropic.Anthropic()
    response = client.beta.messages.create(
        model=license.AI_MODEL,
        max_tokens=2000,
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": _SCHEMA}},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": mime,
                                         "data": base64.standard_b64encode(image_bytes).decode()}},
            {"type": "text", "text": _PROMPT},
        ]}],
    )
    if response.stop_reason in ("refusal", "max_tokens"):
        return ""
    data = json.loads(next((b.text for b in response.content if b.type == "text"), "{}"))
    vin = re.sub(r"[\s-]", "", data.get("vin", "")).upper()
    return vin if data.get("found") and check_digit_ok(vin) else ""


def scan(barcode_text="", photo=None, mime="image/jpeg"):
    """Return {"source", "vin", "warnings"}; vin is "" if nothing read."""
    vin = find_vin(barcode_text)
    if vin:
        return {"source": "barcode", "vin": vin, "warnings": []}
    if photo:
        vin = decode_barcode_image(photo)
        if vin:
            return {"source": "barcode", "vin": vin, "warnings": []}
        if license.ai_available():
            try:
                vin = read_with_ai(photo, mime)
            except Exception:
                vin = ""
            if vin:
                return {"source": "photo_ai", "vin": vin,
                        "warnings": ["Read from the photo. Please check it against the sticker."]}
    return {"source": None, "vin": "",
            "warnings": ["We couldn't read the VIN. Try a closer, sharper photo, or type it in."]}
