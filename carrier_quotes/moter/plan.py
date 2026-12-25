"""Turn a saved quote request into the exact answers to enter on MOTER.

No browser here. Anything MOTER has no truthful answer for raises NeedsReview
before a page is opened, so a person can deal with it instead of the software
guessing on an insurance application.

Page labels come from a walkthrough of MOTER's customer quote site on
2026-12-24, Coverages included. The parts nobody has seen yet are listed in UNVERIFIED; check them
against the real pages before any live use.
"""

from datetime import date

UNVERIFIED = (
    "Add another driver: the form, and the relationship choices",
    "Follow-up questions for weather and glass claims",
    "Coverages page: how it looks with more than one car",
    "Quote page: where the price is and how it is written",
    "Going back from Quote to change coverages on the same quote",
    "How date boxes accept typed dates",
)

STATE_NAMES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois",
    "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
    "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan",
    "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana",
    "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey",
    "NM": "New Mexico", "NY": "New York", "NC": "North Carolina", "ND": "North Dakota",
    "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania",
    "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee",
    "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington",
    "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}
USE = {"commute": "Commute", "pleasure": "Pleasure", "business": "Business"}
OWNERSHIP = {"own": "Owned", "finance": "Financed", "lease": "Leased"}
TENURE = {
    "lt_1_month": "Less than 1 month", "1_5_months": "1-5 months", "6_12_months": "6-12 months",
    "1_2_years": "1-2 years", "3_4_years": "3-4 years", "5_plus_years": "5 or more years",
    "unknown": "Unknown",
}
MARITAL = {"single": "Single", "married": "Married", "widowed": "Widowed",
           "divorced": "Divorced", "domestic_partner": "Domestic partner"}
RENTAL = "$50/Day for 30 Days"
GENDER = {"male": "Male", "female": "Female"}
RELATIONSHIP = {"spouse": "Spouse", "child": "Child", "parent": "Parent",
                "other_relative": "Other relative"}
CLAIM = {"weather": "Acts of Nature/Weather Related",
         "theft_vandalism_fire": "Theft/Vandalism/Fire", "glass": "Windshield/Glass Only"}
CLAIM_WHEN = {"within_1yr": "Within the last year", "1_2yrs": "1-2 Years", "2_3yrs": "2-3 Years"}


class NeedsReview(Exception):
    """The request can't be entered truthfully without a person deciding."""

    def __init__(self, reasons):
        super().__init__("; ".join(reasons))
        self.reasons = list(reasons)


def us_date(iso):
    return date.fromisoformat(iso).strftime("%m/%d/%Y")


def dollars(thousands):
    return f"${int(thousands) * 1000:,}"


def coverage_answers(c):
    """The Coverages page answers for one saved option.

    "limits" are the two required dropdowns. In "optional", None leaves the box
    unticked, "" ticks it, and an amount ticks it and picks that amount.
    """

    def split(limits):
        return "/".join(dollars(x) for x in limits.split("/"))

    def amount(value):
        return None if value == "none" else f"${int(value):,}"

    um = c["bodily_injury"] if c["uninsured_motorist"] == "match_bi" else c["uninsured_motorist"]
    return {
        "limits": {"Bodily Injury": split(c["bodily_injury"]),
                   "Property Damage": dollars(c["property_damage"])},
        "optional": {
            "Medical Payments": amount(c["medical_payments"]),
            "Uninsured Motorist/Underinsured Motorist": None if um == "none" else split(um),
        },
        "per_car": {
            "Collision": amount(c["collision_deductible"]),
            "Comprehensive": amount(c["comprehensive_deductible"]),
            # Both are off in all three options today; $50 a day is MOTER's lower choice.
            "Rental Reimbursement": RENTAL if c["rental"] else None,
            "Roadside Assistance": "" if c["roadside"] else None,
            # Extras MOTER sells that aren't in any of our options.
            "Collision Deductible Waiver": None,
        },
    }


def build(record):
    """Return {"basic", "vehicles", "drivers", "options", "skipped"}."""
    problems = []

    def pick(table, key, what):
        if key not in table:
            problems.append(f"{what}: MOTER has no choice that matches \"{key}\"")
            return None
        return table[key]

    drivers, vehicles = record["drivers"], record["vehicles"]
    main, addr = drivers[0], record["address"]
    if addr.get("garaging_same_as_license") is False:
        problems.append("The cars are kept somewhere other than the license address, and the "
                        "request holds only one address")

    basic = {
        "First Name": main["first_name"], "Last Name": main["last_name"],
        "Date of Birth": us_date(main["date_of_birth"]),
        "Primary Email": record["contact"]["email"], "Phone Number": record["contact"]["phone"],
        "Address 1": addr["street"], "Address 2": addr.get("unit") or "",
        "Zip Code": addr["zip"], "City": addr["city"], "State": STATE_NAMES[addr["state"]],
        "Effective Date": us_date(record["coverage"]["effective_date"]),
    }

    out_vehicles = []
    for i, v in enumerate(vehicles, 1):
        out_vehicles.append({
            "vin": v["vin"], "year": str(v["year"]), "make": v["make"], "model": v["model"],
            "Vehicle Usage": pick(USE, v["primary_use"], f"Car {i} use"),
            "Annual Mileage": str(v["annual_miles"]),
            "Vehicle Ownership": pick(OWNERSHIP, v["ownership"], f"Car {i} ownership"),
            "How long have you had this vehicle?": pick(TENURE, v["tenure"], f"Car {i} time owned"),
            "Anti-theft Device?": "Yes" if v["anti_theft"] else "No",
        })

    claims = []
    other = record.get("other_claims") or {}
    if other.get("any"):
        if len(drivers) > 1:
            problems.append("There is a weather, theft or glass claim and more than one driver. "
                            "MOTER asks which driver it belongs to")
        for item in other["items"]:
            if item["paid_over_1000"] not in ("yes", "no"):
                problems.append("The customer doesn't know if insurance paid over $1,000 on a claim")
            claims.append({"what": CLAIM[item["type"]], "when": CLAIM_WHEN[item["when"]],
                           "paid": item["paid_over_1000"].capitalize()})

    out_drivers = []
    for i, d in enumerate(drivers):
        name = "Main driver" if i == 0 else f"Driver {i + 1}"
        # The form declines these; never carry one to a carrier as a clean answer.
        if not d["clean_record"] or not d["license_valid_3yr"] or d["sr22_required"]:
            problems.append(f"{name} doesn't pass the agency's screening questions")
        out_drivers.append({
            "first": d["first_name"], "last": d["last_name"], "dob": us_date(d["date_of_birth"]),
            "relationship": None if i == 0 else pick(RELATIONSHIP, d["relationship"],
                                                     f"{name} relationship"),
            "Gender": pick(GENDER, d["gender"], f"{name} gender"),
            "Marital Status": pick(MARITAL, d["marital_status"], f"{name} marital status"),
            "License State": STATE_NAMES[d["license_state"]],
            "License Number": d["license_number"],
            "Age First Licensed": str(d["age_first_licensed"]),
            "claims": claims if i == 0 else [],
        })

    if problems:
        raise NeedsReview(problems)

    options, skipped = {}, {}
    for option in record["coverage"]["options"]:
        if option["available"]:
            options[option["package"]] = coverage_answers(option)
        else:
            skipped[option["package"]] = option["unavailable_reason"]
    return {"basic": basic, "vehicles": out_vehicles, "drivers": out_drivers,
            "options": options, "skipped": skipped}
