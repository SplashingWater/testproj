"""Read a license plate number and state from a photo.

Plates have no barcode, so this uses the same optional Claude photo read as
the license front and the VIN. Without an API key (or the `anthropic`
package) it returns nothing and the customer types the plate.
"""

import base64
import json
import re

from . import license

PLATE_RE = re.compile(r"^[A-Z0-9]{1,8}$")
STATE_RE = re.compile(r"^[A-Z]{2}$")

_PROMPT = (
    "This is a photo of a US vehicle license plate. Read the plate number "
    "exactly as printed (letters and digits only, no spaces or dashes) and "
    "the issuing state as a two-letter code. If any character is not clearly "
    "readable, set all_clear to false: do not guess. If there is no plate, "
    "set found to false."
)
_SCHEMA = {
    "type": "object",
    "properties": {
        "found": {"type": "boolean"},
        "all_clear": {"type": "boolean"},
        "plate": {"type": "string"},
        "state": {"type": "string"},
    },
    "required": ["found", "all_clear", "plate", "state"],
    "additionalProperties": False,
}


def read_with_ai(image_bytes, mime):
    """Return (plate, state, all_clear), or ("", "", False)."""
    if mime not in license.AI_MIMES:
        return "", "", False
    try:
        import anthropic
    except ImportError:
        return "", "", False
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
        return "", "", False
    data = json.loads(next((b.text for b in response.content if b.type == "text"), "{}"))
    return parse_result(data)


def parse_result(data):
    if not data.get("found"):
        return "", "", False
    plate = re.sub(r"[\s-]", "", str(data.get("plate", ""))).upper()
    state = str(data.get("state", "")).strip().upper()
    if not PLATE_RE.match(plate):
        return "", "", False
    return plate, state if STATE_RE.match(state) else "", bool(data.get("all_clear"))


def scan(photo=None, mime="image/jpeg"):
    """Return {"source", "plate", "state", "warnings"}; plate is "" if not read."""
    if photo and license.ai_available():
        try:
            plate, state, clear = read_with_ai(photo, mime)
        except Exception:
            plate, state, clear = "", "", False
        if plate and clear:
            return {"source": "photo_ai", "plate": plate, "state": state,
                    "warnings": ["Read from the photo. Please check it against the plate."]}
        if plate:
            # Part of it was unclear: don't fill a guess in.
            return {"source": None, "plate": "", "state": "",
                    "warnings": ["Part of the plate was hard to read. Please type it in, or retake the photo."]}
    if photo and not license.ai_available():
        return {"source": None, "plate": "", "state": "",
                "warnings": ["Please type the plate number below."]}
    return {"source": None, "plate": "", "state": "",
            "warnings": ["We couldn't read the plate. Try a closer, straight-on photo, or type it in."]}
