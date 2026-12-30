"""Price a quote request at three coverage levels on MOTER.

    python3 -m carrier_quotes.moter                       practice run
    python3 -m carrier_quotes.moter --live-test           MOTER's site, invented customer
    python3 -m carrier_quotes.moter --list                saved requests and their IDs
    python3 -m carrier_quotes.moter --live REQUEST_ID     MOTER's site, that customer

MOTER agreed to invented test customers on its site, so --live-test enters
Bobby Dots there. A practice run uses an invented customer, Bobby Dots, and keeps its sample
prices in a separate folder. A live run takes one saved request and puts the
real prices on that customer's results page. The two never mix: a sample price
can't land on a customer's page.
"""

import argparse
import os
import sys

from quote_intake.schema import california_today, normalize
from quote_intake.storage import QuoteStore

from . import filler, practice_site
from .plan import NeedsReview, build

PRACTICE_DIR = os.path.expanduser("~/.quote_intake/practice")
SAMPLE_CARRIER = "SAMPLE - NOT A REAL PRICE"
CARRIER = "MOTER"


def bobby_dots():
    return normalize({
        "family_household": True, "consent": True,
        "contact": {"email": "bobby.dots@example.com", "phone": "8055550100",
                    "moter_contact_consent": True},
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
    store = QuoteStore(data_dir)
    request_id = store.create(record, {})["id"]
    save(store, request_id, SAMPLE_CARRIER, results)
    return store, request_id


def live(data_dir, request_id):
    """Price one saved request on MOTER's customer site and save the prices."""
    store = QuoteStore(data_dir)
    results = filler.run(store.get(request_id), filler.LIVE_URL, live=True)
    save(store, request_id, CARRIER, results)
    return store


def show_requests(store):
    """Print each saved request, newest first, and whether a live run can take it."""
    rows = store.list()
    if not rows:
        print("There are no saved requests yet.")
    for row in rows:
        record = store.get(row["id"])
        main_driver = record["drivers"][0]
        cars = ", ".join(f"{v['year']} {v['make']} {v['model']}" for v in record["vehicles"])
        print(f"{row['id']}  {main_driver['first_name']} {main_driver['last_name']}, {cars}")
        try:
            filler.check_seen(record)
            build(record)
            print("    Ready for a live run")
        except NeedsReview as e:
            print(f"    Can't be run yet: {e}")


def save(store, request_id, carrier, results):
    quoted = {k: r for k, r in results.items() if r["status"] == "quoted"}
    if any(r["sample"] != (carrier == SAMPLE_CARRIER) for r in quoted.values()):
        raise ValueError("Sample prices and real prices can't be mixed")
    terms = {r["term_months"] for r in quoted.values()}
    if len(terms) != 1:
        raise filler.StepFailed("Quote: the options came back with different policy lengths")
    store.set_prices(request_id, carrier, terms.pop(),
                     {k: r["price"] for k, r in quoted.items()},
                     {k: r["quote_number"] for k, r in quoted.items()})


def main():
    ap = argparse.ArgumentParser(description="Price a request at three levels on MOTER")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--live", metavar="REQUEST_ID", help="price this saved request on MOTER's site")
    mode.add_argument("--live-test", action="store_true",
                      help="price Bobby Dots, an invented customer, on MOTER's site")
    mode.add_argument("--list", action="store_true", help="show saved requests and their IDs")
    ap.add_argument("--data-dir", help="where requests are saved")
    ap.add_argument("--show", action="store_true", help="practice run: open a window and watch")
    args = ap.parse_args()
    data_dir = args.data_dir or (None if args.live or args.live_test or args.list else PRACTICE_DIR)
    if args.list:
        return show_requests(QuoteStore(data_dir))
    try:
        if args.live or args.live_test:
            request_id = args.live or QuoteStore(data_dir).create(bobby_dots(), {})["id"]
            carrier = CARRIER
            store = live(data_dir, request_id)
        else:
            carrier = SAMPLE_CARRIER
            store, request_id = practice(data_dir, headless=not args.show)
    except KeyError:
        sys.exit(f"There is no saved request called {args.live}")
    except (NeedsReview, filler.StepFailed) as e:
        sys.exit(f"Stopped, and no prices were saved. {e}")
    quote = next(q for q in store.get(request_id)["quotes"] if q["carrier"] == carrier)
    print(quote["carrier"])
    for package, price in quote["prices"].items():
        print(f"  {package}: " + ("not available" if price is None else
              f"${price:,.2f} for {quote['term_months']} months, "
              f"quote number {quote['quote_numbers'][package]}"))
    folder = f" --data-dir {data_dir}" if data_dir else ""
    print(f"See it in the app: python3 -m quote_intake.server{folder}")
    print(f"then open http://127.0.0.1:8780/quote/{request_id}")


if __name__ == "__main__":
    main()
