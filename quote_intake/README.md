# Quote intake (California personal auto)

Phone-friendly form that collects what a carrier needs for a personal auto
quote and saves it as one quote request record. Separate from
`project_manager.py`. Standard library only; optional extras below.

## Run

    python3 -m quote_intake.server --host 0.0.0.0 --port 8780

Open `http://<your-computer-ip>:8780` on a phone on the same Wi-Fi. Requests
are saved under `~/.quote_intake/requests/<id>/` (record.json + photos,
owner-only permissions). Override with `--data-dir` or `QUOTE_DATA_DIR`.

Tests: `python3 -m unittest tests.test_quote_intake`

## Flow

0. **Quick questions** (Min, 2026-12-28): four questions with fixed answers
   shown as ticked boxes (family Yes; accidents/tickets/DUI No; license
   problems No; SR-22 No), then "I confirm all above answers are true" with
   Confirm / Deny. Only Confirm sets the driver answers; Deny stops the quote
   with the agency phone number. The wording and confirmation time are saved
   as `screening` on the request.
1. **Drivers**: driver details fold and start folded (Min, 2026-12-29). The
   title reads "Primary Named Insured: First Last" (or "Driver 2: ..."), with
   "Gender: ...;  DOB: MM/DD/YYYY;  License: CA A1234567" under it. Details
   read from the license photo can't be edited (remove the photo to change
   them); age first licensed stays editable. Photo of the front of each driver's license (Min,
   2026-12-28). Two places show at the top ("Your license" and "Second
   driver's license (if any)"); "Add more driver's license" adds another
   place each time (up to 6). Only a photo creates a driver; empty places can
   be removed. The front is read with the AI read (needs the API key); if it
   can't be read, the customer types the details. "No photo? Add a driver by
   typing" adds a driver without a photo. Removing a photo clears the details
   read from it (not ones the customer changed) and removes a driver that has
   no typed details; a read still running for it is ignored. The read fills name, date of birth, license number and state,
   and the main driver's address. The user checks and edits, then answers
   what the card doesn't hold: marital status, age first licensed (pre-filled
   at 16, can be raised up to 55; years licensed is worked out from it), and whether
   they had any accidents, tickets or DUIs in 3 years (agency rule: clean
   records only, so "yes" stops the quote with a polite message).
2. **Vehicles**: plate photo and VIN sticker photo (the VIN is read from its
   barcode, or by AI, and checked with the VIN check digit), plate or VIN, year/make/model,
   how long they've had it (estimated from the model year,
   under a year = 6-12 months; editable), use (defaults to commute), annual
   anti-theft device (Yes for model year 2023+, else No; customer can change), miles
   (pre-filled at 10,000; can be raised, not lowered; agency rule).
   Household: licenses first, then marital status below the drivers. It
   starts on Single with one driver and Married with two (second driver set
   as spouse); the customer can change it. Married or registered domestic
   partner requires the spouse's license. Up front: are all drivers family
   living together ("No" stops the quote). With 3+ drivers the customer picks
   each one's relationship to the primary insured, pre-filled from birth
   dates (16+ years younger = child, older = parent). No "other" relationship.
   Up front, an SR-22 (financial responsibility filing) "Yes" stops the quote.
   Vehicles: VIN photo first (required; typing allowed), then plate photo.
   The plate number and state are read from the plate photo with the AI
   read (needs the API key). Year, make and model come from the VIN via
   NHTSA's free vPIC decoder (`GET /api/vin-decode/<vin>`, only the VIN is
   sent); a mismatch with what the customer typed is flagged, not overwritten.
   A "Where do I find the VIN?" guide shows the door-frame sticker and the
   windshield corner, with photo tips.
   The step opens with only the VIN guide and photo places for Car 1 and
   Car 2 (Min, 2026-12-29). A car's details appear once it has a photo
   (no typing-only option, Min 2026-12-29). An empty Car 2 is skipped.
   Each car's title (Min, 2026-12-29) names the car on one wrapping line:
   "1. 2023 Tesla Model 3  5YJ3E1EA0PF573272  CA-9GOY821". Values read from
   the photos or the VIN lookup can't be edited; removing the photo clears
   them and shows the boxes again. Anything not read stays a box to type in.
   Under each car's title, "Owned" (ticked to start), "Financed" and
   "Leased" checkboxes (Min, 2026-12-29; only one can be ticked). Either opens one lienholder
   box that stays visible when the car is folded. The lienholder comes
   from a list of 100 large U.S. auto lenders (or the customer types one).
   Unchecked cars are sent as owned.
   Weather, theft and glass claims are not asked (Min, 2026-12-28); the
   request is sent with none.
3. **Address & contact**: garaging address defaults to the main driver's
   license address and the user confirms it (or enters another CA address);
   email, phone.
4. **Current insurance**: optional details; "No" is never a dead end.
5. **Coverage**: CA minimum (30/60/15), Standard, Premium, or custom.
6. **Review & consent**, then submit.

Under the phone number, the customer answers Yes or No to whether MOTER may
call or text them (Min, 2026-12-29; nothing preselected). No doesn't stop the
form; it tells them to call us. Saved as `contact.moter_contact_consent` with
the time it was answered and the exact wording shown. Older requests without
it count as not agreed.

## California rules built in

- Garaging address must be in CA (CA ZIP check). `schema.SUPPORTED_STATES`.
- Gender is read from the license (Male/Female, customer confirms) only
  because some carriers' applications require it; it is never used for
  price (barred as a CA
  rating factor). Credit is not collected.
- CA minimum liability is 30/60/15 (since 2025-01-01).
- CA license numbers are checked as 1 letter + 7 digits.
- The agency name (default Candor Insurance Services, `AGENCY_NAME`) and CA license number (default 0M47039, override with
  `AGENCY_CA_LICENSE`) show on the form and are saved on
  every record (needed on written quotes and quote emails).

## Reading the license and VIN

The form sends only the front of each license, which `license.scan()` reads
with step 3 below. (`license.scan()` still accepts back/barcode input, which
the form no longer sends.) `vin.scan()` tries, in order:

1. Barcode text decoded in the browser (`BarcodeDetector`, Chrome on
   Android/desktop; not iOS Safari).
2. Server-side barcode decode if `zxing-cpp` and `Pillow` are installed.
3. AI read of the front with Claude (`claude-opus-5-5`) if the `anthropic`
   package is installed and credentials are set (`ant auth login` or
   `ANTHROPIC_API_KEY`). Uses structured output and server-side refusal
   fallback.

If none work, the user types the details.

## API

    POST /api/license-scan        multipart: barcode, back, front -> {source, fields, warnings}
    POST /api/vin-scan            multipart: barcode, photo -> {source, vin, warnings}
    POST /api/quote-requests      multipart: data (JSON) + license_front_N, license_back_N, plate_N, vin_N
    GET  /api/quote-requests      list
    GET  /api/quote-requests/<id> one record
    GET  /api/quote-requests/<id>/photos/<file>

There is no login yet: anyone who can reach the server can read requests.
Keep it on localhost or a private network until auth is added.

## Privacy notice

The short version of the privacy notice shows at the top of the first
screen, and the full notice is served at `/privacy` from
`static/privacy-notice.md` (a draft pending counsel review; effective
January 1, 2027). Keep it in step with the project's master copy. To match it, the server deletes license
and plate photos 30 days after the quote request unless the record has
`"photo_hold": true` (for when a carrier asks for a copy). Card numbers are
not collected by this form.

## Three quotes per request

Every request is priced at all three levels (California minimum, Standard,
Premium). California minimum is marked not available when a car is financed
or leased, and `coverage.um_rejection_required` lists options that need a
signed uninsured motorist rejection.

- `/agency`: staff page (needs `AGENCY_TOKEN` set on the server) to enter each
  carrier's price and quote number per option. The request list, full record
  and photos also need this token now.
- `/quote/<id>`: the customer's results page (prices, carrier quote numbers,
  agency license). The customer picks one there.
- Carrier automation saves prices with `QuoteStore.set_prices(request_id,
  carrier, term_months, prices, quote_numbers)` or
  `POST /api/quote-requests/<id>/prices` with
  `{"carrier", "term_months", "prices": {pkg: amount}, "quote_numbers": {pkg: "5003892"}}`
  and `Authorization: Bearer $AGENCY_TOKEN`.
