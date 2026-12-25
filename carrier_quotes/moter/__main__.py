"""Practice run: price Bobby Dots, an invented customer, on the practice copy.

    python3 -m carrier_quotes.moter

It creates its own request in a separate practice folder and saves the sample
prices there. There is deliberately no command that takes a real request: a
sample price must never land on a customer's page.
"""

import argparse
import os

from quote_intake.schema import california_today, normalize
from quote_intake.storage import QuoteStore

from . import filler, practice_site

PRACTICE_DIR = os.path.expanduser("~/.quote_intake/practice")
SAMPLE_CARRIER = "SAMPLE - NOT A REAL PRICE"


def bobby_dots():
    return normalize({
        "family_household": True, "consent": True,
        "contact": {"email": "bobby.dots@example.com", "phone": "8055550100"},
        "address": {"street": "123 Main St", "city": "Westlake Village", "state": "CA",
                    "zip": "91361", "own_or_rent": "own"},
        "drivers": [{"first_name": "Bobby", "last_name": "Dots", "date_of_birth": "1987-12-13",
                     "marital_status": "single", "gender": "male", "license_number": "X0000000",
                     "license_state": "CA", "clean_record": True, "license_valid_3yr": True,
                     "sr22_required": False}],
        # A published sample VIN, not a customer's car.
        "vehicles": [{"year": 2003, "make": "Honda", "model": "Accord", "vin": "1HGCM82633A004352",
                      "ownership": "own", "tenure": "5_plus_years", "primary_use": "commute"}],
        "prior_insurance": {"currently_insured": False},
        "coverage": {"effective_date": california_today().isoformat()},
    })


def practice(data_dir, headless=True):
    """Run once and return (store, request_id)."""
    record = bobby_dots()
    with practice_site.serve() as url:
        results = filler.run(record, url, headless=headless)
    quoted = {k: r for k, r in results.items() if r["status"] == "quoted"}
    terms = {r["term_months"] for r in quoted.values()}
    if len(terms) != 1:
        raise filler.StepFailed("Quote: the options came back with different policy lengths")
    store = QuoteStore(data_dir)
    request_id = store.create(record, {})["id"]
    store.set_prices(request_id, SAMPLE_CARRIER, terms.pop(),
                     {k: r["price"] for k, r in quoted.items()},
                     {k: r["quote_number"] for k, r in quoted.items()})
    return store, request_id


def main():
    ap = argparse.ArgumentParser(description="Practice run with an invented customer")
    ap.add_argument("--data-dir", default=PRACTICE_DIR)
    ap.add_argument("--show", action="store_true", help="open a browser window and watch")
    args = ap.parse_args()
    store, request_id = practice(args.data_dir, headless=not args.show)
    quote = store.get(request_id)["quotes"][0]
    print(quote["carrier"])
    for package, price in quote["prices"].items():
        print(f"  {package}: ${price:,.2f} for {quote['term_months']} months, "
              f"quote number {quote['quote_numbers'][package]}")
    print(f"See it in the app: python3 -m quote_intake.server --data-dir {args.data_dir}")
    print(f"then open http://127.0.0.1:8780/quote/{request_id}")


if __name__ == "__main__":
    main()
