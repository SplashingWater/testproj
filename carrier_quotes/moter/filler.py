"""Enter a request on MOTER's quote pages and read back three prices.

Needs the `playwright` package. It fills Basic Info, Vehicles and Drivers once,
then prices each coverage option on the same quote. It stops at the Quote page
and never opens Additional Info or Payment.

run() uses the practice copy on this computer unless it is called with
live=True, and then it accepts MOTER's customer quote site and nothing else.
A live run opens a window and leaves one click, Continue on Basic Info, to a
person, because that click agrees to calls and texts from MOTER.
"""

import os
import re
import time
from datetime import datetime
from decimal import Decimal
from urllib.parse import urlparse

from .plan import NeedsReview, build

# Pictures of the page where a live run stopped. They can show a customer's
# details, so they stay in the user's home folder.
PROBLEM_DIR = os.path.expanduser("~/.quote_intake/moter-problems")
LOCAL_HOSTS = {"127.0.0.1", "localhost"}
LIVE_URL = "https://quote.moterinsurance.com/"
STEP_TIMEOUT_MS = 30_000
# MOTER took 10 to 15 seconds to price each option.
PRICE_TIMEOUT_MS = 60_000
# MOTER saves each coverage as it changes and then redraws the page from what it
# saved, so a second change made too soon can be undone. No traffic for this
# long means it has finished.
QUIET_MS = 700
# How often to open the main driver's page before giving up on a blank one.
OPEN_TRIES = 5
# How long MOTER gets to find cars it already has on record.
RECORDS_WAIT_MS = 5_000
# How long a live run waits for the person at the computer.
PERSON_TIMEOUT_MS = 10 * 60_000


class WrongSite(Exception):
    pass


class StepFailed(Exception):
    """A page didn't look or behave as expected. Nothing is guessed past it."""


def check_url(url, live):
    if live and url != LIVE_URL:
        raise WrongSite(f"A live run only opens {LIVE_URL}")
    if not live and urlparse(url).hostname not in LOCAL_HOSTS:
        raise WrongSite("A practice run only opens the practice copy on this computer")


def check_seen(record):
    """A live run needs the customer's consent, and only uses pages someone has seen."""
    unseen = []
    if record["contact"].get("moter_contact_consent") is not True:
        unseen.append("The customer hasn't agreed that MOTER may call or text them")
    if len(record["drivers"]) > 1:
        unseen.append("MOTER's page for a second driver hasn't been checked yet")
    if len(record["vehicles"]) > 1:
        unseen.append("MOTER's pages for a second car haven't been checked yet")
    if (record.get("other_claims") or {}).get("any"):
        unseen.append("MOTER's questions after a claim haven't all been checked yet")
    if unseen:
        raise NeedsReview(unseen)


def parse_price(text):
    """Return (price, months) from the quote page, or raise if unclear."""
    found = set(re.findall(r"Total (\d+)-month Premium\s*\$\s*(\d[\d,]*)\s*(\.\d{2})", text))
    if len(found) != 1:
        raise StepFailed(f"Quote: expected one total price, found {len(found)}")
    months, amount, cents = found.pop()
    price = Decimal(amount.replace(",", "") + cents)
    if price <= 0:
        raise StepFailed("Quote: the price is zero")
    return price, int(months)


def parse_quote_number(text):
    found = set(re.findall(r"Quote (?:#|number):\s*(\d{5,})", text))
    if len(found) != 1:
        raise StepFailed("Could not read one clear quote number on the page")
    return found.pop()


def _what_was_missing(error):
    """Name the box or button Playwright was waiting for, if it says."""
    wanted = re.search(r"waiting for (.+)", str(error))
    return wanted.group(1).strip()[:200] if wanted else type(error).__name__


def _save_picture(page):
    """Keep a picture of the page a live run stopped on. Return its path, or None."""
    try:
        os.makedirs(PROBLEM_DIR, mode=0o700, exist_ok=True)
        path = os.path.join(PROBLEM_DIR, f"{datetime.now():%Y-%m-%d-%H%M%S}.png")
        page.screenshot(path=path, full_page=True)
        os.chmod(path, 0o600)
        return path
    except Exception:
        return None  # The window may already be closed; the reason still gets reported.


def _shown(control):
    """What a dropdown shows. MOTER builds some as buttons and some as inputs."""
    return control.evaluate("e => e.value || e.innerText || ''")


class _Page:
    """Small helpers over MOTER's form controls. Every entry is read back."""

    def __init__(self, page):
        self.page = page
        self.where = "Start"
        self.busy = set()
        page.on("request", lambda r: r.resource_type in ("xhr", "fetch") and self.busy.add(r))
        for done in ("requestfinished", "requestfailed"):
            page.on(done, lambda r: self.busy.discard(r))

    @staticmethod
    def _name(label):
        # MOTER prefixes required labels with "* " and adds the chosen value
        # to a dropdown button's name.
        # Playwright can't parse a bare "/" inside a pattern.
        return re.compile(r"^\*?\s*" + re.escape(label).replace("/", r"\/"), re.I)

    def fail(self, what):
        raise StepFailed(f"{self.where}: {what}")

    def at(self, heading, where=None, timeout=None):
        self.where = where or self.where
        self.page.get_by_role("heading", name=heading).first.wait_for(timeout=timeout)

    def text(self, label, value, scope=None):
        box = (scope or self.page).get_by_role("textbox", name=self._name(label)).first
        box.fill(value)
        box.press("Tab")
        strip = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
        if strip(box.input_value()) != strip(value):
            self.fail(f"\"{label}\" didn't keep what was entered")

    def date(self, label, value, scope=None):
        """Type MM/DD/YYYY into MOTER's date box.

        The box holds separate month, day and year parts. It ignores text put
        in all at once, moves on by itself after the last digit of a part, and
        can show the finished date as "Dec 13, 1987".
        """
        box = (scope or self.page).get_by_role("textbox", name=self._name(label)).first
        box.focus()
        for _ in range(3):
            box.press("ArrowLeft")
        for part in value.split("/"):
            box.press("Delete")
            box.press_sequentially(part, delay=30)
        box.press("Tab")
        shown = box.input_value()
        for style in ("%m/%d/%Y", "%b %d, %Y"):
            try:
                if datetime.strptime(shown, style) == datetime.strptime(value, "%m/%d/%Y"):
                    return
            except ValueError:
                pass
        self.fail(f"\"{label}\" didn't keep what was entered")

    def choose(self, label, choice, scope=None, role="button"):
        root = scope or self.page
        control = root.get_by_role(role, name=self._name(label)).first
        if role == "combobox":
            # These have a tiny search box that stays empty; the block around
            # it is what opens the list and shows the choice.
            control = control.locator("xpath=../..")
        # MOTER renames a dropdown while it's open, so hold on to this one.
        control = control.element_handle()
        control.click()
        option = self.page.get_by_role("option", name=choice, exact=True)
        try:
            option.first.wait_for()
        except Exception:
            self.fail(f"\"{label}\" has no choice \"{choice}\"")
        option.first.click()
        option.first.wait_for(state="hidden")
        # An open or focused dropdown goes by its value instead of its label.
        self.page.evaluate("document.activeElement?.blur()")
        if choice not in _shown(control):
            self.fail(f"\"{label}\" didn't keep \"{choice}\"")

    def radio(self, question, choice, scope=None):
        # Matched on visible text: one of MOTER's groups has a broken name.
        group = (scope or self.page).get_by_role("radiogroup").filter(has_text=question).first
        button = group.get_by_role("radio", name=choice, exact=True)
        if not button.is_checked():
            button.evaluate("e => e.click()")  # MOTER draws its own button over the real one.
        if not button.is_checked():
            self.fail(f"\"{question}\" didn't keep \"{choice}\"")

    def coverage(self, name, amount, amount_label, car=0):
        """Tick or untick a coverage, then pick its amount if it has one."""
        box = self.page.get_by_role("checkbox", name=name, exact=True).nth(car)
        if amount is None and not box.count():
            return  # MOTER only shows some extras once Collision and Comprehensive are on.
        if box.is_checked() != (amount is not None):
            box.set_checked(amount is not None)
            self.settle()
        if amount:
            # Collision and Comprehensive both call theirs "Deductible", so
            # look only in the smallest block that holds this tick box.
            label = self.page.get_by_role("button", name=self._name(amount_label))
            card = box.locator("xpath=ancestor::div").filter(has=label).last
            self.choose(amount_label, amount, scope=card)
            self.settle()

    def settle(self):
        """Wait until MOTER stops loading or saving. Entries are read back anyway."""
        deadline = time.monotonic() + STEP_TIMEOUT_MS / 1000
        quiet_since = time.monotonic()
        while time.monotonic() < deadline:
            self.page.wait_for_timeout(min(100, QUIET_MS))
            if self.busy:
                quiet_since = time.monotonic()
            elif time.monotonic() - quiet_since >= QUIET_MS / 1000:
                return

    def click(self, name):
        # The Quote page can have two Back buttons that do the same thing.
        self.page.get_by_role("button", name=name, exact=True).first.click()


def _basic(p, basic, live):
    p.at("Primary Named Insured Info", "Basic Info", timeout=PERSON_TIMEOUT_MS if live else None)
    for label, value in basic.items():
        if label == "State":
            p.choose(label, value, role="combobox")
        elif label in ("Date of Birth", "Effective Date"):
            p.date(label, value)
        elif value:
            p.text(label, value)
    if live:
        print("Basic Info is filled in. Check it in the window, then click Continue there. That "
              "agrees to calls and texts from MOTER, as the customer did in the form.", flush=True)
        p.at("Select the Vehicle(s)", "Basic Info, waiting for someone to click Continue",
             timeout=PERSON_TIMEOUT_MS)
    else:
        p.click("Continue")


def _vehicles(p, vehicles):
    p.at("Select the Vehicle(s)", "Vehicles")
    # The list looks empty until MOTER finishes searching its records.
    p.page.wait_for_timeout(RECORDS_WAIT_MS)
    p.settle()
    if not p.page.get_by_role("button", name="Add your first vehicle", exact=True).count():
        p.fail("MOTER already lists cars for this customer, so a person needs to choose which to insure")
    p.click("Add your first vehicle")
    for i, v in enumerate(vehicles):
        p.at("Add your first vehicle" if i == 0 else "Add a Vehicle", f"Vehicles, car {i + 1}")
        p.text("Enter VIN", v["vin"])
        # Year starts as "YYYY". MOTER swaps in a locked box once it knows the VIN.
        year = p.page.locator("input[readonly]").and_(
            p.page.get_by_role("textbox", name=p._name("Year"))).first
        try:
            year.wait_for()
        except Exception:
            p.fail("MOTER didn't recognize the VIN")
        make = p.page.get_by_role("textbox", name=p._name("Make")).first.input_value()
        if year.input_value() != v["year"] or make.lower() != v["make"].lower():
            p.fail(f"the VIN belongs to a {year.input_value()} {make}, "
                   f"but the customer entered a {v['year']} {v['make']}")
        p.choose("Vehicle Usage", v["Vehicle Usage"])
        p.text("Annual Mileage", v["Annual Mileage"])
        p.choose("Vehicle Ownership", v["Vehicle Ownership"])
        p.choose("How long have you had this vehicle?", v["How long have you had this vehicle?"])
        p.radio("Is this vehicle parked at", "Yes")
        p.radio("Anti-theft Device?", v["Anti-theft Device?"])
        p.click("Save")
        p.at("Select the Vehicle(s)", "Vehicles")
        if i + 1 < len(vehicles):
            p.click("Add another vehicle")
    p.click("Next: Drivers")


def _open_main_driver(p, first_name):
    """MOTER loads the customer's name and birth date after it shows the driver
    list. Opened too soon, the details page leaves them blank and its Save
    button does nothing, so go back and open it again."""
    where = "Drivers, driver 1"
    for _ in range(OPEN_TRIES):
        p.settle()
        p.click("Enter Details")
        p.at("Driving History", where)
        shown = p.page.get_by_role("textbox", name=p._name("First Name")).first.input_value().strip()
        if shown:
            if shown.lower() != first_name.strip().lower():
                p.fail("MOTER opened a different driver than the customer")
            return
        p.click("Cancel")
        p.at("Select the Driver(s)", where)
    p.fail("MOTER didn't load the customer's name and birth date")


def _drivers(p, drivers):
    p.at("Select the Driver(s)", "Drivers")
    for i, d in enumerate(drivers):
        if i == 0:
            _open_main_driver(p, d["first"])
        else:
            p.click("Add another driver")
            p.at("Driving History", f"Drivers, driver {i + 1}")
            p.text("First Name", d["first"])
            p.text("Last Name", d["last"])
            p.date("Date of Birth", d["dob"])
            p.choose("Relationship to", d["relationship"])
        p.radio("Gender", d["Gender"])
        p.choose("Marital Status", d["Marital Status"])
        # The Social Security number is optional on MOTER and never collected.
        p.choose("License State", d["License State"], role="combobox")
        p.text("License Number", d["License Number"])
        p.text("Age First Licensed", d["Age First Licensed"])
        p.choose("License Type", "Operator-Personal Auto")
        p.choose("License Status", "Valid")
        p.radio("License expired, suspended, or revoked", "No")
        p.radio("Accidents, claims, violations", "Yes" if d["claims"] else "No")
        for claim in d["claims"]:
            p.page.get_by_role("button", name="Add", exact=True).first.click()
            box = p.page.get_by_role("dialog")
            p.choose("Describe Incident", claim["what"], scope=box)
            p.choose("When did this happen?", claim["when"], scope=box)
            p.radio("Did your insurance pay over $1,000?", claim["paid"], scope=box)
            box.get_by_role("button", name="Save", exact=True).click()
            box.wait_for(state="hidden")
        p.click("Save")
        p.at("Select the Driver(s)")
        p.settle()  # MOTER is still saving after it shows the list again.
    p.click("Next: Coverages")


AMOUNT_LABELS = {
    "Medical Payments": "Medical Payments Limit",
    "Uninsured Motorist/Underinsured Motorist": "UM/UIM Limit",
    "Collision": "Deductible",
    "Comprehensive": "Deductible",
    "Rental Reimbursement": "Rental Reimbursement Limit",
}


def _check_coverages(p, answers, cars):
    """Look at the whole page again before asking for a price.

    One choice can quietly change another on MOTER: a new bodily injury limit
    clears other limits, and unticking Collision unticks Comprehensive.
    """
    for name, limit in answers["limits"].items():
        if limit not in _shown(p.page.get_by_role("button", name=p._name(f"{name} Limit")).first):
            p.fail(f"{name} changed after it was entered")
    wanted = [(name, amount, 0) for name, amount in answers["optional"].items()]
    wanted += [(name, amount, car) for car in range(cars)
               for name, amount in answers["per_car"].items()]
    for name, amount, car in wanted:
        box = p.page.get_by_role("checkbox", name=name, exact=True).nth(car)
        on = bool(box.count()) and box.is_checked()
        if on != (amount is not None):
            p.fail(f"{name} changed after it was entered")
        if amount:
            label = p.page.get_by_role("button", name=p._name(AMOUNT_LABELS[name]))
            card = box.locator("xpath=ancestor::div").filter(has=label).last
            if amount not in _shown(card.get_by_role("button", name=p._name(AMOUNT_LABELS[name])).first):
                p.fail(f"{name} amount changed after it was entered")


def _price_option(p, answers, cars):
    p.at("Policy Coverages", "Coverages")
    p.settle()
    # Bodily injury goes first: MOTER changes the other limits' choices to match it.
    for name, limit in answers["limits"].items():
        p.choose(f"{name} Limit", limit)
        p.settle()
    for name, amount in answers["optional"].items():
        p.coverage(name, amount, AMOUNT_LABELS.get(name))
    for car in range(cars):
        for name, amount in answers["per_car"].items():
            p.coverage(name, amount, AMOUNT_LABELS.get(name), car)
        package = p.page.get_by_role("radiogroup").filter(
            has_text="Do you want OEM Total Care Package?").nth(car)
        if package.count():
            no = package.get_by_role("radio", name="No", exact=True)
            if not no.is_checked():
                no.evaluate("e => e.click()")
                p.settle()
    _check_coverages(p, answers, cars)
    p.click("Next: Quote")
    p.at("Your Quote Is Ready", "Quote", timeout=PRICE_TIMEOUT_MS)
    body = p.page.locator("body").inner_text()
    price, months = parse_price(body)
    return {"price": str(price), "term_months": months, "quote_number": parse_quote_number(body)}


def run(record, url, headless=True, live=False):
    """Return {package: {"status": "quoted" | "not_available", ...}}.

    Practice results have "sample": True. Sample prices must never be shown to
    a customer as real.
    """
    check_url(url, live)
    if live:
        check_seen(record)
    plan = build(record)
    try:
        from playwright.sync_api import Error as PlaywrightError, sync_playwright
    except ImportError as e:
        raise StepFailed("The playwright package isn't installed. Run: "
                         "python -m pip install playwright") from e

    results = {k: {"status": "not_available", "reason": why} for k, why in plan["skipped"].items()}
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(headless=headless and not live)
        except PlaywrightError as e:
            raise StepFailed("The browser window couldn't open. Try: "
                             "python -m playwright install chromium") from e
        try:
            page = browser.new_page()
            page.set_default_timeout(STEP_TIMEOUT_MS)
            # Practice runs can't reach anything but this computer, even if a
            # page links or redirects somewhere else.
            if not live:
                page.route("**/*", lambda route: route.continue_()
                           if urlparse(route.request.url).hostname in LOCAL_HOSTS else route.abort())
            p = _Page(page)
            page.goto(url)
            p.settle()  # MOTER keeps loading after the form shows; typing too soon can be lost.
            try:
                _basic(p, plan["basic"], live)
                _vehicles(p, plan["vehicles"])
                _drivers(p, plan["drivers"])
                for n, (package, answers) in enumerate(plan["options"].items()):
                    if n:
                        p.click("Back")
                    results[package] = {"status": "quoted", "sample": not live,
                                        **_price_option(p, answers, len(plan["vehicles"]))}
            except (PlaywrightError, StepFailed) as e:
                why = str(e) if isinstance(e, StepFailed) else (
                    f"{p.where}: the page didn't respond as expected ({_what_was_missing(e)})")
                picture = _save_picture(page) if live else None
                raise StepFailed(why + (f". A picture of the page is in {picture}"
                                        if picture else "")) from e
        finally:
            browser.close()
    return results
