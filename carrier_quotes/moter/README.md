# MOTER quotes at three coverage levels

Takes a quote request saved by `quote_intake`, enters it on MOTER's quote
pages, prices California minimum, Standard and Premium on the same quote, and
saves each price with MOTER's quote number (from the bottom of the page).

**It only runs on the practice copy.** `filler.run()` refuses any address that
isn't this computer, because MOTER hasn't given written permission.

## Try it

    pip install playwright && playwright install chromium
    python3 -m carrier_quotes.moter          # add --show to watch

This creates Bobby Dots, an invented customer, in `~/.quote_intake/practice`
and saves the prices as "SAMPLE - NOT A REAL PRICE". No command prices a real
request yet, so a sample price can't reach a customer.

Tests: `python3 -m unittest tests.test_moter_quotes`

MOTER keeps one quote number and only the last coverages entered. If a customer
picks a different option, enter that option again before going further. MOTER
calls the price "an initial estimate" that can change after Additional Info.

## When it stops

- `NeedsReview`: MOTER has no truthful choice for an answer (rideshare use,
  separated, cars kept away from the license address, a claim with several
  drivers). A person decides; the software never picks the nearest answer.
- `StepFailed`: a page didn't respond as expected, an entry didn't stick, the
  VIN is for a different car, or the price or quote number wasn't clear.

It never enters a Social Security number and never goes past the Quote page.

## Before any live use

1. MOTER's written permission, and confirmation that the agency is paid.
2. Check everything in `plan.UNVERIFIED` against the real pages. "Add another
   driver" in the practice copy is a guess.
3. The customer's own consent to MOTER's calls and texts. Clicking Continue on
   Basic Info agrees to them.
4. Then change the address check in `filler.py`, in its own reviewed change,
   and drop `"sample": True` only for real prices.
