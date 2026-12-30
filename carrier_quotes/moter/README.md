# MOTER quotes at three coverage levels

Takes a quote request saved by `quote_intake`, enters it on MOTER's quote
pages, prices California minimum, Standard and Premium on the same quote, and
saves each price with MOTER's quote number (from the bottom of the page).

A practice run uses a copy of the pages on this computer. A live run uses
MOTER's customer site, https://quote.moterinsurance.com/, and nothing else.

## Try it

    pip install playwright && playwright install chromium
    python3 -m carrier_quotes.moter          # add --show to watch

This creates Bobby Dots, an invented customer, in `~/.quote_intake/practice`
and saves the prices as "SAMPLE - NOT A REAL PRICE". They can't be saved on a
customer's request.

## Live run

    python3 -m carrier_quotes.moter --live-test          # Bobby Dots, invented
    python3 -m carrier_quotes.moter --list               # saved requests and IDs
    python3 -m carrier_quotes.moter --live REQUEST_ID    # a real request

Start with `--live-test`. A window opens and fills in Basic Info.
**Someone at the computer then clicks Continue**, because that click agrees to
calls and texts from MOTER; only do it if the customer has agreed to that. The
rest runs by itself and stops at the Quote page. The prices go on the
customer's results page. Each run starts a new quote at MOTER.

For now a live run takes one driver, one car and no claims, because the other
pages haven't been checked on the real site.

If a live run stops, it prints why and saves a picture of the page in
`~/.quote_intake/moter-problems`. The picture can show a customer's details.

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

## Still to do

1. Check everything in `plan.UNVERIFIED` against the real pages, then loosen
   `filler.check_seen`.
2. Ask customers in the form whether MOTER may call or text them.
3. Move to MOTER's partner site once the agency has a sign-in.
