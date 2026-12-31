import contextlib
import importlib.util
import io
import os
import tempfile
import unittest
from datetime import date
from unittest import mock

from carrier_quotes.moter import __main__ as command, filler, practice_site
from carrier_quotes.moter.plan import NeedsReview, build
from quote_intake import schema
from tests.test_quote_intake import valid

TODAY = date(2026, 12, 6)
HAS_BROWSER = importlib.util.find_spec("playwright") is not None


def record(**over):
    """Bobby Dots, the invented practice customer."""
    raw = valid(**over)
    raw["drivers"][0].update(first_name="Bobby", last_name="Dots", gender="male")
    if "vehicles" not in over:
        raw["vehicles"][0].update(year="2003", make="Honda", model="Accord", tenure="5_plus_years")
    raw["contact"] = dict(raw["contact"], moter_contact_consent=True)
    return schema.normalize(raw, today=TODAY)


def spouse():
    return dict(valid()["drivers"][0], first_name="Dana", last_name="Dots",
                marital_status="married", relationship="spouse", license_number="D7654321")


class PlanTests(unittest.TestCase):
    def test_three_options_from_the_agency_presets(self):
        plan = build(record())
        self.assertEqual(list(plan["options"]), ["state_minimum", "standard", "premium"])
        low, mid, top = plan["options"].values()
        self.assertEqual(low["limits"], {"Bodily Injury": "$30,000/$60,000", "Property Damage": "$15,000"})
        self.assertEqual(set(low["optional"].values()) | set(low["per_car"].values()), {None})
        self.assertEqual(mid["optional"]["Uninsured Motorist/Underinsured Motorist"], "$100,000/$300,000")
        self.assertEqual(top["per_car"]["Comprehensive"], "$250")
        self.assertEqual(top["per_car"]["Collision"], "$500")
        for option in (mid, top):  # Min: never quote rental or other extras.
            for extra in ("Rental Reimbursement", "Roadside Assistance", "Collision Deductible Waiver"):
                self.assertIsNone(option["per_car"][extra])

    def test_financed_car_skips_the_minimum(self):
        car = dict(valid()["vehicles"][0], ownership="finance", lienholder="Ally Financial")
        plan = build(record(vehicles=[car]))
        self.assertEqual(list(plan["options"]), ["standard", "premium"])
        self.assertIn("state_minimum", plan["skipped"])

    def test_answers_moter_cannot_hold_go_to_a_person(self):
        for change in (lambda r: r["vehicles"][0].update(primary_use="rideshare"),
                       lambda r: r["drivers"][0].update(marital_status="separated"),
                       lambda r: r["address"].update(garaging_same_as_license=False),
                       lambda r: r["drivers"][0].update(clean_record=False)):
            r = record()
            change(r)
            with self.assertRaises(NeedsReview):
                build(r)


class SafetyTests(unittest.TestCase):
    def test_practice_and_live_runs_stay_on_their_own_site(self):
        for url in ("http://quote.moterinsurance.com/", "https://quote.moterinsurance.com.example.com/",
                    "https://agent.moterinsurance.com/", "http://127.0.0.1/"):
            with self.assertRaises(filler.WrongSite):
                filler.run(record(), url, live=True)
        for url in ("https://quote.moterinsurance.com/", "https://agent.moterinsurance.com/",
                    "http://127.0.0.1.example.com/", "http://localhost@moterinsurance.com/"):
            with self.assertRaises(filler.WrongSite):
                filler.run(record(), url)

    def test_live_run_refuses_pages_nobody_has_checked(self):
        two_cars = [dict(valid()["vehicles"][0]), dict(valid()["vehicles"][0], vin="1M8GDM9AXKP042788")]
        claim = {"any": True, "items": [{"type": "glass", "when": "1_2yrs", "paid_over_1000": "no"}]}
        main = dict(valid()["drivers"][0], marital_status="married")
        for rec in (record(vehicles=two_cars), record(other_claims=claim),
                    record(drivers=[main, spouse()])):
            with self.assertRaises(NeedsReview):
                filler.run(rec, filler.LIVE_URL, live=True)

    def test_live_run_needs_consent_to_calls_and_texts(self):
        said_no, before_the_question = record(), record()
        said_no["contact"]["moter_contact_consent"] = False
        del before_the_question["contact"]["moter_contact_consent"]
        for rec in (said_no, before_the_question):
            with self.assertRaisesRegex(NeedsReview, "call or text"):
                filler.run(rec, filler.LIVE_URL, live=True)

    def test_sample_prices_cannot_be_saved_as_real(self):
        sample = {"standard": {"status": "quoted", "sample": True, "price": "1.00",
                               "term_months": 6, "quote_number": "9000001"}}
        with self.assertRaises(ValueError):
            command.save(None, "qr_x", command.CARRIER, sample)

    def test_list_says_which_requests_can_run(self):
        main = dict(valid()["drivers"][0], marital_status="married")
        with tempfile.TemporaryDirectory() as folder:
            store = command.QuoteStore(folder)
            ready = store.create(command.bobby_dots(), {})["id"]
            store.create(record(drivers=[main, spouse()]), {})
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                command.show_requests(store)
        self.assertIn(f"{ready}  Bobby Dots, 2003 Honda Accord\n    Ready", out.getvalue())
        self.assertIn("Can't be run yet: MOTER's page for a second driver", out.getvalue())

    def test_price_must_be_clear(self):
        self.assertEqual(str(filler.parse_price("Total 6-month Premium\n$1,668.88\nFee $52.00")[0]), "1668.88")
        for text in ("Total 6-month Premium\nPrice unavailable", "Total 6-month Premium\n$0.00", "$500.00",
                     "Total 6-month Premium\n$5.00\nTotal 12-month Premium\n$9.00"):
            with self.assertRaises(filler.StepFailed):
                filler.parse_price(text)

    def test_a_timeout_names_what_was_missing(self):
        error = Exception('Locator.click: Timeout 1ms exceeded.\nCall log:\n  - waiting for get_by_role("button", name="Save")\n')
        self.assertEqual(filler._what_was_missing(error), 'get_by_role("button", name="Save")')
        self.assertEqual(filler._what_was_missing(Exception("closed")), "Exception")

    def test_quote_number_from_the_footer(self):
        self.assertEqual(filler.parse_quote_number("Quote number: 5003892\nQuote #:\n5003892"), "5003892")
        with self.assertRaises(filler.StepFailed):
            filler.parse_quote_number("Quote #:")
        with self.assertRaises(filler.StepFailed):
            filler.parse_quote_number("Quote number: 5003892\nQuote #: 5003893")


@unittest.skipUnless(HAS_BROWSER, "needs the playwright package")
class PracticeRunTests(unittest.TestCase):
    def setUp(self):
        for name, value in (("QUIET_MS", 20), ("RECORDS_WAIT_MS", 100)):
            patch = mock.patch.object(filler, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def run_practice(self, rec, query=""):
        with practice_site.serve() as url, mock.patch.object(filler, "STEP_TIMEOUT_MS", 3000):
            return filler.run(rec, url + query)

    def test_three_prices_and_quote_number(self):
        out = self.run_practice(record())
        self.assertEqual([out[k]["price"] for k in ("state_minimum", "standard", "premium")],
                         ["401.25", "1503.75", "1724.25"])
        for r in out.values():
            self.assertEqual((r["quote_number"], r["term_months"], r["sample"]),
                             ("9000001", 6, True))

    def test_practice_command_saves_marked_samples(self):
        with tempfile.TemporaryDirectory() as folder:
            store, request_id = command.practice(folder)
            quote = store.get(request_id)["quotes"][0]
            self.assertEqual(quote["carrier"], command.SAMPLE_CARRIER)
            self.assertIn("NOT A REAL PRICE", quote["carrier"])
            self.assertEqual(quote["prices"]["standard"], 1503.75)
            self.assertEqual(set(quote["quote_numbers"].values()), {"9000001"})

    def test_live_run_leaves_continue_to_a_person(self):
        real, waits = filler._Page.at, []

        def person(page, heading, where=None, timeout=None):
            if where and "waiting for someone" in where:
                waits.append(page.page.get_by_role("heading", name=heading).count())
                page.click("Continue")
            real(page, heading, where, timeout)

        with tempfile.TemporaryDirectory() as folder, practice_site.serve() as url:
            store = command.QuoteStore(folder)
            request_id = store.create(record(), {})["id"]
            launch = "playwright.sync_api.BrowserType.launch"
            from playwright.sync_api import BrowserType
            hidden = BrowserType.launch
            with mock.patch.object(filler, "LIVE_URL", url), \
                    mock.patch.object(filler._Page, "at", person), \
                    mock.patch(launch, lambda self, headless: hidden(self, headless=True)):
                command.live(folder, request_id)
            self.assertEqual(waits, [0])  # still on Basic Info when the person clicks
            quote = store.get(request_id)["quotes"][0]
            self.assertEqual((quote["carrier"], quote["prices"]["standard"]), ("MOTER", 1503.75))

    def test_live_run_keeps_a_picture_when_it_stops(self):
        real = filler._Page.at

        def person(page, heading, where=None, timeout=None):
            if where and "waiting for someone" in where:
                page.click("Continue")
            real(page, heading, where, timeout)

        wrong_car = record()
        wrong_car["vehicles"][0]["make"] = "Toyota"
        from playwright.sync_api import BrowserType
        hidden = BrowserType.launch
        with tempfile.TemporaryDirectory() as folder, practice_site.serve() as url, \
                mock.patch.object(filler, "LIVE_URL", url), \
                mock.patch.object(filler, "PROBLEM_DIR", folder), \
                mock.patch.object(filler._Page, "at", person), \
                mock.patch("playwright.sync_api.BrowserType.launch",
                           lambda self, headless: hidden(self, headless=True)):
            with self.assertRaisesRegex(filler.StepFailed, "VIN belongs to.*picture of the page"):
                filler.run(wrong_car, url, live=True)
            self.assertEqual(len(os.listdir(folder)), 1)

    def test_family_two_cars_and_theft_claim(self):
        cars = [dict(valid()["vehicles"][0], year="2003", make="Honda", model="Accord"),
                dict(valid()["vehicles"][0], year="1989", make="MCI", model="Bus",
                     vin="1M8GDM9AXKP042788", ownership="lease", lienholder="BMW Financial Services")]
        main = dict(valid()["drivers"][0], marital_status="married")
        out = self.run_practice(record(vehicles=cars, drivers=[main, spouse()]))
        self.assertEqual(out["state_minimum"]["status"], "not_available")
        self.assertEqual(out["premium"]["status"], "quoted")
        claim = {"any": True, "items": [{"type": "theft_vandalism_fire", "when": "1_2yrs",
                                         "paid_over_1000": "yes"}]}
        self.assertEqual(self.run_practice(record(other_claims=claim))["standard"]["status"], "quoted")

    def test_stops_when_something_is_off(self):
        wrong_car = record()
        wrong_car["vehicles"][0]["make"] = "Toyota"
        for rec, query, words in ((record(), "?break=price", "price"),
                                  (record(), "?break=name", "didn't load the customer's name"),
                                  (record(), "?break=found", "already lists cars"),
                                  (record(), "?break=choice", "didn't keep|has no choice"),
                                  (wrong_car, "", "VIN belongs to")):
            r = rec
            if "choice" in query:
                r["vehicles"][0]["primary_use"] = "pleasure"
            with self.assertRaisesRegex(filler.StepFailed, words):
                self.run_practice(r, query)

    def test_stops_if_a_coverage_changes_after_entry(self):
        real = filler._Page.coverage

        def slip(page, name, amount, *rest):
            real(page, name, amount, *rest)
            if name == "Collision Deductible Waiver" and amount is None:
                page.page.get_by_role("checkbox", name="Medical Payments", exact=True).click()

        with mock.patch.object(filler._Page, "coverage", slip):
            with self.assertRaisesRegex(filler.StepFailed, "Medical Payments changed"):
                self.run_practice(record())


if __name__ == "__main__":
    unittest.main()
