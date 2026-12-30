"""Shape and validation of a quote request record.

A quote request is one JSON document holding everything a carrier quote form
is likely to ask for: contact, garaging address, drivers, vehicles, prior
insurance and coverage choices. Photos are stored next to the record and
referenced by file name.

Lines marked GUESS are assumptions about what carriers need; revisit them once
we map real carrier quote forms.
"""

import re
from datetime import date, datetime

from .vin import check_digit_ok as vin_check_digit_ok
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

US_STATES = {
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "DC", "FL", "GA", "HI", "ID",
    "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS", "MO",
    "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA",
    "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY",
}

# Agency rule (Min, 2026-12-06): mileage is pre-filled at 10,000 a year; the
# driver can raise it but not lower it.
DEFAULT_ANNUAL_MILES = MIN_ANNUAL_MILES = 10000

# Agency rule (Min, 2026-12-13): licensed at 16 unless the driver says later;
# never above 55.
DEFAULT_AGE_FIRST_LICENSED, MAX_AGE_FIRST_LICENSED = 16, 55

# California only for now. Widen this set when we add states.
SUPPORTED_STATES = {"CA"}
# CA minimum liability since 2025-01-01 (SB 1107): 30/60/15.
CA_MIN_BI, CA_MIN_PD = "30/60", "15"
CA_ZIP_RE = re.compile(r"^9[0-6]\d{3}(-\d{4})?$")
# CA driver license: one letter + 7 digits.
CA_DL_RE = re.compile(r"^[A-Z]\d{7}$")

# GUESS: most carriers cap online quotes around 4-6 drivers/vehicles.
MAX_DRIVERS = 6
MAX_VEHICLES = 6

# Family households only (Min, 2026-12-24), so no unrelated "other".
RELATIONSHIPS = {"self", "spouse", "child", "parent", "other_relative"}
MARITAL = {"single", "married", "divorced", "widowed", "separated", "domestic_partner"}
OWNERSHIP = {"own", "finance", "lease"}
USES = {"commute", "pleasure", "business", "rideshare"}
OWN_RENT = {"own", "rent", "other"}
ANTI_THEFT_FROM_YEAR = 2023
# MOTER's categories for non-accident claims and how long ago they happened.
CLAIM_TYPES = {"weather", "theft_vandalism_fire", "glass"}
CLAIM_WHEN = {"within_1yr", "1_2yrs", "2_3yrs"}

# Gender as on the license, Male/Female only (what MOTER accepts). Required by
# some carriers' applications; never used for price (barred in California).
GENDERS = {"male", "female"}
# Every driver's license must be valid and not expired, suspended or revoked
# in the last 3 years (Min, 2026-12-24); "no" declines the quote.
LICENSE_TYPE = "operator_personal_auto"

# "How long have you had this vehicle?" (MOTER's choices). The form estimates
# it from the model year (Min, 2026-12-24); the customer can correct it.
TENURE = {"lt_1_month", "1_5_months", "6_12_months", "1_2_years", "3_4_years",
          "5_plus_years", "unknown"}

# GUESS: limit menus follow the common split-limit tiers in $1,000s.
BI_LIMITS = {"30/60", "50/100", "100/300", "250/500", "500/500"}
PD_LIMITS = {"15", "25", "50", "100", "250"}
UM_LIMITS = {"none", "match_bi", "30/60", "50/100", "100/300"}
# Older CA policies may still show pre-2025 limits.
PRIOR_BI_LIMITS = BI_LIMITS | {"15/30", "25/50", "unknown"}
MEDPAY = {"none", "1000", "2500", "5000", "10000"}
DEDUCTIBLES = {"none", "250", "500", "1000", "2000"}
PACKAGES = {"state_minimum", "standard", "premium", "custom"}

QUOTE_PACKAGES = ("state_minimum", "standard", "premium")
PACKAGE_PRESETS = {
    "state_minimum": {"bodily_injury": CA_MIN_BI, "property_damage": CA_MIN_PD,
                      "uninsured_motorist": "none", "medical_payments": "none",
                      "comprehensive_deductible": "none", "collision_deductible": "none",
                      "rental": False, "roadside": False},
    "standard": {"bodily_injury": "100/300", "property_damage": "100",
                 "uninsured_motorist": "match_bi", "medical_payments": "5000",
                 "comprehensive_deductible": "500", "collision_deductible": "500",
                 # No rental or other extras (Min, 2026-12-25).
                 "rental": False, "roadside": False},
    "premium": {"bodily_injury": "250/500", "property_damage": "250",
                "uninsured_motorist": "match_bi", "medical_payments": "10000",
                "comprehensive_deductible": "250", "collision_deductible": "500",
                "rental": False, "roadside": False},
}

# Shown beside the phone number; keep the same as #moterConsentText in index.html.
MOTER_CONTACT_CONSENT_TEXT = (
    "May MOTER Insurance call or text you at this number about offers related to this quote? They may use automatic dialing or a prerecorded or artificial voice, and calls may be recorded. You don't have to agree to buy insurance. Reply STOP to opt out. Message and data rates may apply.")

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
ZIP_RE = re.compile(r"^\d{5}(-\d{4})?$")
VIN_RE = re.compile(r"^[A-HJ-NPR-Z0-9]{17}$")
PLATE_RE = re.compile(r"^[A-Z0-9 \-]{1,8}$")


def california_today():
    """Today's date in California, so a same-day start date isn't rejected
    as past when the server clock runs on UTC (after 4 PM Pacific)."""
    try:
        return datetime.now(ZoneInfo("America/Los_Angeles")).date()
    except ZoneInfoNotFoundError:
        return date.today()


class ValidationError(Exception):
    def __init__(self, errors):
        super().__init__("; ".join(f"{k}: {v}" for k, v in errors.items()))
        self.errors = errors


def _s(value):
    return value.strip() if isinstance(value, str) else ""


def _parse_date(text):
    try:
        return date.fromisoformat(text)
    except (TypeError, ValueError):
        return None


class _Checker:
    def __init__(self):
        self.errors = {}

    def req(self, path, value, label="Required"):
        if not value:
            self.errors[path] = label
        return value

    def choice(self, path, value, allowed, required=True):
        if value == "" and not required:
            return value
        if value not in allowed:
            self.errors[path] = "Pick one of the options"
        return value

    def int_range(self, path, value, lo, hi, required=True):
        if value in (None, "") and not required:
            return None
        try:
            n = int(value)
        except (TypeError, ValueError):
            self.errors[path] = "Enter a number"
            return None
        if not lo <= n <= hi:
            self.errors[path] = f"Must be between {lo} and {hi}"
        return n


def normalize(raw, today=None):
    """Validate a submitted quote request and return a cleaned copy.

    Raises ValidationError with a {field_path: message} dict on bad input.
    """
    today = today or california_today()
    c = _Checker()
    raw = raw if isinstance(raw, dict) else {}

    # Contact
    rc = raw.get("contact") or {}
    contact = {
        "email": c.req("contact.email", _s(rc.get("email")).lower()),
        "phone": re.sub(r"\D", "", _s(rc.get("phone"))),
    }
    if contact["email"] and not EMAIL_RE.match(contact["email"]):
        c.errors["contact.email"] = "Enter a valid email"
    if len(contact["phone"]) == 11 and contact["phone"].startswith("1"):
        contact["phone"] = contact["phone"][1:]
    if len(contact["phone"]) != 10:
        c.errors["contact.phone"] = "Enter a 10-digit US phone number"
    # Min (2026-12-29): may MOTER call or text? Saved with when it was answered
    # and the exact wording shown. Anything but True counts as not agreed, and
    # No doesn't stop the request (the customer is told to call us).
    contact["moter_contact_consent"] = rc.get("moter_contact_consent") is True
    at = _s(rc.get("moter_contact_consent_at"))[:40]
    contact["moter_contact_consent_at"] = at if re.fullmatch(r"[0-9T:.\-+Z]+", at) else ""
    contact["moter_contact_consent_text"] = MOTER_CONTACT_CONSENT_TEXT

    # Garaging address
    ra = raw.get("address") or {}
    address = {
        "street": c.req("address.street", _s(ra.get("street"))),
        "unit": _s(ra.get("unit")),
        "city": c.req("address.city", _s(ra.get("city"))),
        "state": _s(ra.get("state")).upper() or "CA",
        "zip": _s(ra.get("zip")),
        "own_or_rent": c.choice("address.own_or_rent", _s(ra.get("own_or_rent")), OWN_RENT),
        "years_at_address": c.int_range("address.years_at_address",
                                        ra.get("years_at_address"), 0, 99, required=False),
        # Agency rule: garaging ZIP defaults to the main driver's license
        # address and the user confirms it. None = no license address read.
        "garaging_same_as_license": ra.get("garaging_same_as_license")
        if isinstance(ra.get("garaging_same_as_license"), bool) else None,
    }
    if address["state"] not in SUPPORTED_STATES:
        c.errors["address.state"] = "We can only quote cars kept in California right now"
    if not ZIP_RE.match(address["zip"]):
        c.errors["address.zip"] = "Enter a 5-digit ZIP"
    elif address["state"] == "CA" and not CA_ZIP_RE.match(address["zip"]):
        c.errors["address.zip"] = "That isn't a California ZIP"

    # Drivers
    rdrivers = raw.get("drivers") or []
    if not isinstance(rdrivers, list) or not rdrivers:
        c.errors["drivers"] = "Add at least one driver"
        rdrivers = []
    if len(rdrivers) > MAX_DRIVERS:
        c.errors["drivers"] = f"At most {MAX_DRIVERS} drivers"
    drivers = []
    for i, rd in enumerate(rdrivers[:MAX_DRIVERS]):
        rd = rd if isinstance(rd, dict) else {}
        p = f"drivers.{i}"
        d = {
            "first_name": c.req(f"{p}.first_name", _s(rd.get("first_name"))),
            "last_name": c.req(f"{p}.last_name", _s(rd.get("last_name"))),
            "date_of_birth": _s(rd.get("date_of_birth")),
            "marital_status": c.choice(f"{p}.marital_status", _s(rd.get("marital_status")), MARITAL),
            "gender": c.choice(f"{p}.gender", _s(rd.get("gender")), GENDERS),
            "license_type": LICENSE_TYPE,
            "license_valid_3yr": rd.get("license_valid_3yr") is True,
            "sr22_required": False,
            "relationship": c.choice(f"{p}.relationship",
                                     "self" if i == 0 else _s(rd.get("relationship")),
                                     RELATIONSHIPS),
            "license_number": c.req(f"{p}.license_number",
                                    re.sub(r"\s", "", _s(rd.get("license_number"))).upper()),
            "license_state": c.choice(f"{p}.license_state",
                                      _s(rd.get("license_state")).upper(), US_STATES),
            # Agency rule (Min, 2026-12-13): assume first licensed at 16; the
            # driver can raise it, up to 55. Years licensed (a Prop 103 rating
            # factor) is derived from it and the date of birth.
            "age_first_licensed": c.int_range(f"{p}.age_first_licensed",
                                              rd.get("age_first_licensed") or DEFAULT_AGE_FIRST_LICENSED,
                                              DEFAULT_AGE_FIRST_LICENSED, MAX_AGE_FIRST_LICENSED),
            "years_licensed": None,
            # Agency rule (Min, 2026-12-06): a driver who can't confirm no
            # accidents or violations is declined and can't proceed. GUESS: 3-year lookback, matching the
            # CA Good Driver Discount window (Ins. Code 1861.025).
            "clean_record": rd.get("clean_record") is True,
        }
        if d["license_state"] == "CA" and d["license_number"] and not CA_DL_RE.match(d["license_number"]):
            c.errors[f"{p}.license_number"] = "CA license numbers are 1 letter and 7 digits"
        # Agency rule (Min, 2026-12-25): no SR-22 filings.
        if rd.get("sr22_required") is not False:
            c.errors[f"{p}.sr22_required"] = (
                "We can't quote drivers who need an SR-22 filing right now"
                if rd.get("sr22_required") is True else "Please answer")
        if rd.get("license_valid_3yr") is not True:
            c.errors[f"{p}.license_valid_3yr"] = (
                "We can only quote drivers whose license has been valid for the last 3 years"
                if rd.get("license_valid_3yr") is False else "Please answer")
        if rd.get("clean_record") is not True:
            c.errors[f"{p}.clean_record"] = (
                "We can only quote drivers with no accidents or violations right now"
                if rd.get("clean_record") is False else "Please answer")
        dob = _parse_date(d["date_of_birth"])
        if not dob:
            c.errors[f"{p}.date_of_birth"] = "Enter a date of birth"
        else:
            age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
            if not 16 <= age <= 110:
                c.errors[f"{p}.date_of_birth"] = "Driver must be 16 or older"
            elif d["age_first_licensed"] is not None:
                if d["age_first_licensed"] > age:
                    c.errors[f"{p}.age_first_licensed"] = "Can't be older than the driver is now"
                else:
                    d["years_licensed"] = age - d["age_first_licensed"]
        drivers.append(d)

    # Household rules (Min, 2026-12-24): married or registered domestic
    # partners need the spouse's license too; only family households.
    if drivers:
        spouses = sum(1 for d in drivers[1:] if d["relationship"] == "spouse")
        if drivers[0]["marital_status"] in ("married", "domestic_partner") and spouses == 0:
            c.errors["drivers"] = "Please add your spouse or partner as a driver"
        if spouses > 1:
            c.errors["drivers"] = "Only one driver can be your spouse or partner"
    if raw.get("family_household") is not True:
        c.errors["family_household"] = (
            "We can only quote families who live together right now"
            if raw.get("family_household") is False else "Please answer")

    # What the license scan found, so carriers/reviewers know which fields
    # came off the card and which the user typed.
    scans = raw.get("license_scan") if isinstance(raw.get("license_scan"), list) else []
    for d, sc in zip(drivers, scans):
        sc = sc if isinstance(sc, dict) else {}
        src = _s(sc.get("source"))
        d["license_read_from"] = src if src in ("barcode", "photo_ai") else "typed"
        for k in ("issued", "expires"):
            v = _s(sc.get(k))
            d[f"license_{k}"] = v if _parse_date(v) else ""
    for d in drivers[len(scans):]:
        d.update({"license_read_from": "typed", "license_issued": "", "license_expires": ""})

    # Vehicles
    rvehicles = raw.get("vehicles") or []
    if not isinstance(rvehicles, list) or not rvehicles:
        c.errors["vehicles"] = "Add at least one vehicle"
        rvehicles = []
    if len(rvehicles) > MAX_VEHICLES:
        c.errors["vehicles"] = f"At most {MAX_VEHICLES} vehicles"
    vehicles = []
    for i, rv in enumerate(rvehicles[:MAX_VEHICLES]):
        rv = rv if isinstance(rv, dict) else {}
        p = f"vehicles.{i}"
        v = {
            "year": c.int_range(f"{p}.year", rv.get("year"), 1981, today.year + 2),
            "make": c.req(f"{p}.make", _s(rv.get("make"))),
            "model": c.req(f"{p}.model", _s(rv.get("model"))),
            "vin": re.sub(r"[\s-]", "", _s(rv.get("vin"))).upper(),
            "plate_number": re.sub(r"\s+", " ", _s(rv.get("plate_number"))).upper(),
            "plate_state": c.choice(f"{p}.plate_state", _s(rv.get("plate_state")).upper(),
                                    US_STATES, required=False),
            # Agency rule (Min, 2026-12-28): not asked on the form; blank means owned.
            "ownership": c.choice(f"{p}.ownership", _s(rv.get("ownership")) or "own", OWNERSHIP),
            # Min (2026-12-28): financed or leased cars name the lienholder.
            "lienholder": _s(rv.get("lienholder"))[:80],
            "tenure": c.choice(f"{p}.tenure", _s(rv.get("tenure")), TENURE),
            # Agency rule (Min, 2026-12-24): starts as Yes for model year 2023
            # or newer, No for older; the customer sees it and can change it.
            "anti_theft": c.choice(f"{p}.anti_theft", _s(rv.get("anti_theft")) or (
                "yes" if str(rv.get("year", "")).isdigit() and int(rv["year"]) >= ANTI_THEFT_FROM_YEAR
                else "no"), {"yes", "no"}) == "yes",
            "primary_use": c.choice(f"{p}.primary_use", _s(rv.get("primary_use")), USES),
            "annual_miles": c.int_range(f"{p}.annual_miles",
                                        rv.get("annual_miles") or DEFAULT_ANNUAL_MILES,
                                        MIN_ANNUAL_MILES, 100000),
        }
        if v["ownership"] == "own":
            v["lienholder"] = ""
        elif not v["lienholder"]:
            c.errors[f"{p}.lienholder"] = "Choose the loan or lease company"
        # VIN is optional for a quote (MOTER needs it before issuing), but if
        # given it must be a real VIN. The check digit catches most typos.
        src = _s(rv.get("vin_read_from"))
        v["vin_read_from"] = src if v["vin"] and src in ("barcode", "photo_ai") else (
            "typed" if v["vin"] else "")
        if v["vin"] and not VIN_RE.match(v["vin"]):
            c.errors[f"{p}.vin"] = "VIN is 17 letters/numbers (no I, O or Q)"
        elif v["vin"] and not vin_check_digit_ok(v["vin"]):
            c.errors[f"{p}.vin"] = "That VIN doesn't check out. Please compare it with the sticker"
        if v["plate_number"] and not PLATE_RE.match(v["plate_number"]):
            c.errors[f"{p}.plate_number"] = "Up to 8 letters, numbers or dashes"
        # Min (2026-12-25): every car needs its VIN, from the photo or typed.
        if not v["vin"]:
            c.errors[f"{p}.vin"] = "Take a photo of the VIN, or type it from your registration or insurance card"
        vehicles.append(v)

    # Weather, theft/vandalism/fire and glass claims, last 3 years. These do
    # not decline the quote (Min, 2026-12-24); they are passed to the carrier.
    roc = raw.get("other_claims") if isinstance(raw.get("other_claims"), dict) else {}
    other_claims = {"any": roc.get("any") is True, "items": []}

    # What the customer confirmed up front, word for word (Min, 2026-12-28).
    rs = raw.get("screening") if isinstance(raw.get("screening"), dict) else {}
    screening = {
        "confirmed": rs.get("confirmed") is True,
        "confirmed_at": _s(rs.get("confirmed_at"))[:40],
        "answers": [{"question": _s(a.get("question"))[:300], "answer": _s(a.get("answer"))[:40]}
                    for a in (rs.get("answers") or [])[:10] if isinstance(a, dict)],
    }
    if other_claims["any"]:
        items = roc.get("items") if isinstance(roc.get("items"), list) else []
        if not items:
            c.errors["other_claims.any"] = "Tell us about at least one claim, or choose No"
        for i, rc in enumerate(items[:5]):
            rc = rc if isinstance(rc, dict) else {}
            other_claims["items"].append({
                "type": c.choice(f"claims.{i}.type", _s(rc.get("type")), CLAIM_TYPES),
                "when": c.choice(f"claims.{i}.when", _s(rc.get("when")), CLAIM_WHEN),
                "paid_over_1000": c.choice(f"claims.{i}.paid_over_1000",
                                           _s(rc.get("paid_over_1000")), {"yes", "no", "unknown"}),
            })

    # Prior insurance
    rp = raw.get("prior_insurance") or {}
    insured = bool(rp.get("currently_insured"))
    prior = {"currently_insured": insured, "carrier": "", "years_with_carrier": None,
             "bodily_injury_limits": "", "expiration_date": "", "lapse_reason": ""}
    if insured:
        prior["carrier"] = c.req("prior_insurance.carrier", _s(rp.get("carrier")))
        prior["years_with_carrier"] = c.int_range("prior_insurance.years_with_carrier",
                                                  rp.get("years_with_carrier"), 0, 60)
        prior["bodily_injury_limits"] = c.choice("prior_insurance.bodily_injury_limits",
                                                 _s(rp.get("bodily_injury_limits")),
                                                 PRIOR_BI_LIMITS)
        prior["expiration_date"] = _s(rp.get("expiration_date"))
        if prior["expiration_date"] and not _parse_date(prior["expiration_date"]):
            c.errors["prior_insurance.expiration_date"] = "Enter a valid date"
    else:
        prior["lapse_reason"] = _s(rp.get("lapse_reason"))

    # Coverage. Agency rule (Min, 2026-12-25): every request is quoted at all
    # three levels and the customer picks after seeing prices. No custom level.
    rcov = raw.get("coverage") or {}
    financed = any(v["ownership"] in ("finance", "lease") for v in vehicles)
    options = []
    for pkg in QUOTE_PACKAGES:
        o = {"package": pkg, **PACKAGE_PRESETS[pkg], "available": True, "unavailable_reason": ""}
        if financed and "none" in (o["comprehensive_deductible"], o["collision_deductible"]):
            # Lenders require physical damage coverage on financed/leased cars.
            o["available"] = False
            o["unavailable_reason"] = "Not available for financed or leased cars: your lender requires comprehensive and collision"
        options.append(o)
    eff = _s(rcov.get("effective_date"))
    eff_d = _parse_date(eff)
    if not eff_d:
        c.errors["coverage.effective_date"] = "Pick a start date"
    elif not 0 <= (eff_d - today).days <= 60:
        # GUESS: carriers typically allow binding 0-60 days out.
        c.errors["coverage.effective_date"] = "Start date must be within the next 60 days"
    coverage = {
        "effective_date": eff,
        "quote_all_options": True,
        "options": options,
        # California requires a signed rejection of uninsured motorist
        # coverage (Ins. Code 11580.2) for any option without it.
        "um_rejection_required": [o["package"] for o in options
                                  if o["available"] and o["uninsured_motorist"] == "none"],
    }

    consent = bool(raw.get("consent"))
    if not consent:
        c.errors["consent"] = "Please agree so we can request quotes"

    if c.errors:
        raise ValidationError(c.errors)

    return {
        "contact": contact,
        "address": address,
        "drivers": drivers,
        "vehicles": vehicles,
        "other_claims": other_claims,
        "screening": screening,
        "family_household": True,
        "prior_insurance": prior,
        "coverage": coverage,
        "consent": consent,
    }
