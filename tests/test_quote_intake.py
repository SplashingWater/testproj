import io
import json
import os
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import uuid
from datetime import date, timedelta

from quote_intake import license, schema, server
from quote_intake.storage import QuoteStore

TODAY = date(2026, 12, 6)
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 200
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 200

AAMVA = ("@\n\x1e\rANSI 636014090102DL00410279ZC03200024DLDAQD1234562\nDCSSAMPLE\nDDEN\n"
         "DACJOHN\nDDFN\nDADNONE\nDBD01152020\nDBB06201990\nDBA06202028\nDBC1\nDAU069 IN\n"
         "DAG123 MAIN STREET\nDAISACRAMENTO\nDAJCA\nDAK958220000  \nDCGUSA\n")


def valid(**over):
    r = {
        "family_household": True,
        "contact": {"email": "Pat@Example.com", "phone": "(916) 555-0100"},
        "address": {"street": "123 Main St", "city": "Sacramento", "state": "ca",
                    "zip": "95822", "own_or_rent": "own", "years_at_address": "3"},
        "drivers": [{"first_name": "Pat", "last_name": "Lee", "date_of_birth": "1990-06-20",
                     "marital_status": "single", "license_number": "d123 4562",
                     "license_state": "CA", "clean_record": True,
                     "license_valid_3yr": True, "sr22_required": False, "gender": "female"}],
        "vehicles": [{"year": "2021", "make": "Toyota", "model": "Camry",
                      "plate_number": "8abc123", "plate_state": "CA", "vin": "1HGCM82633A004352", "ownership": "own", "tenure": "3_4_years",
                      "primary_use": "commute"}],
        "prior_insurance": {"currently_insured": True, "carrier": "GEICO",
                            "years_with_carrier": "4", "bodily_injury_limits": "50/100"},
        "coverage": {
                     "effective_date": (TODAY + timedelta(days=1)).isoformat()},
        "consent": True,
    }
    r.update(over)
    return r


class SchemaTests(unittest.TestCase):
    def test_valid_request_is_cleaned(self):
        out = schema.normalize(valid(), today=TODAY)
        self.assertEqual(out["contact"]["email"], "pat@example.com")
        self.assertEqual(out["contact"]["phone"], "9165550100")
        self.assertEqual(out["address"]["state"], "CA")
        self.assertEqual(out["drivers"][0]["license_number"], "D1234562")
        self.assertEqual(out["drivers"][0]["relationship"], "self")
        self.assertEqual(out["drivers"][0]["license_read_from"], "typed")
        self.assertEqual(out["vehicles"][0]["plate_number"], "8ABC123")
        self.assertFalse(out["vehicles"][0]["anti_theft"])  # 2021 defaults to No
        v = dict(valid()["vehicles"][0], year="2024")
        self.assertTrue(schema.normalize(valid(vehicles=[v]), today=TODAY)["vehicles"][0]["anti_theft"])
        v = dict(valid()["vehicles"][0], year="2024", anti_theft="no")
        self.assertFalse(schema.normalize(valid(vehicles=[v]), today=TODAY)["vehicles"][0]["anti_theft"])
        self.assertEqual([o["package"] for o in out["coverage"]["options"]],
                         ["state_minimum", "standard", "premium"])
        self.assertEqual(out["coverage"]["options"][1]["bodily_injury"], "100/300")
        self.assertEqual(out["coverage"]["um_rejection_required"], ["state_minimum"])
        self.assertFalse(any(o["rental"] or o["roadside"] for o in out["coverage"]["options"]))
        sc = schema.normalize(valid(screening={"confirmed": True, "confirmed_at": "2026-12-28T17:30:00Z",
                                               "answers": [{"question": "Q?", "answer": "No"}]}), today=TODAY)["screening"]
        self.assertEqual((sc["confirmed"], sc["answers"][0]["answer"]), (True, "No"))

    def test_errors_are_keyed_by_field(self):
        bad = valid(drivers=[{"first_name": "", "date_of_birth": "2015-01-01"}], consent=False)
        with self.assertRaises(schema.ValidationError) as cm:
            schema.normalize(bad, today=TODAY)
        e = cm.exception.errors
        for key in ("drivers.0.first_name", "drivers.0.date_of_birth",
                    "drivers.0.license_number", "consent"):
            self.assertIn(key, e)

    def test_vehicle_needs_vin_or_plate_and_vin_format(self):
        v = valid()["vehicles"][0]
        v.update(plate_number="", vin="")
        with self.assertRaises(schema.ValidationError) as cm:
            schema.normalize(valid(vehicles=[v]), today=TODAY)
        self.assertIn("vehicles.0.vin", cm.exception.errors)
        v.update(vin="1HGCM82633A00435O")  # contains O
        with self.assertRaises(schema.ValidationError):
            schema.normalize(valid(vehicles=[v]), today=TODAY)

    def test_financed_car_needs_physical_damage(self):
        v = dict(valid()["vehicles"][0], ownership="finance", lienholder="Ally Financial")
        out = schema.normalize(valid(vehicles=[v]), today=TODAY)
        smin = out["coverage"]["options"][0]
        self.assertFalse(smin["available"])
        self.assertIn("lender", smin["unavailable_reason"])
        self.assertEqual(out["coverage"]["um_rejection_required"], [])

    def test_financed_car_needs_lienholder(self):
        v = dict(valid()["vehicles"][0], ownership="lease")
        with self.assertRaises(schema.ValidationError) as cm:
            schema.normalize(valid(vehicles=[v]), today=TODAY)
        self.assertIn("vehicles.0.lienholder", cm.exception.errors)
        v["lienholder"] = "Toyota Financial Services"
        out = schema.normalize(valid(vehicles=[v]), today=TODAY)
        self.assertEqual(out["vehicles"][0]["lienholder"], "Toyota Financial Services")
        owned = dict(valid()["vehicles"][0], ownership="own", lienholder="Ally Financial")
        self.assertEqual(schema.normalize(valid(vehicles=[owned]), today=TODAY)["vehicles"][0]["lienholder"], "")

    def test_moter_contact_consent(self):
        c = schema.normalize(valid(), today=TODAY)["contact"]
        self.assertFalse(c["moter_contact_consent"])
        self.assertEqual(c["moter_contact_consent_text"], schema.MOTER_CONTACT_CONSENT_TEXT)
        raw = valid(); raw["contact"] = dict(raw["contact"], moter_contact_consent="yes")
        self.assertFalse(schema.normalize(raw, today=TODAY)["contact"]["moter_contact_consent"])
        raw["contact"].update(moter_contact_consent=True, moter_contact_consent_at="2026-12-29T20:00:00.000Z")
        c = schema.normalize(raw, today=TODAY)["contact"]
        self.assertTrue(c["moter_contact_consent"])
        self.assertEqual(c["moter_contact_consent_at"], "2026-12-29T20:00:00.000Z")
        raw["contact"]["moter_contact_consent_at"] = "<script>"
        self.assertEqual(schema.normalize(raw, today=TODAY)["contact"]["moter_contact_consent_at"], "")

    def test_moter_consent_wording_matches_form(self):
        html = open(os.path.join(os.path.dirname(schema.__file__), "static", "index.html")).read()
        self.assertIn(schema.MOTER_CONTACT_CONSENT_TEXT, html)

    def test_california_only(self):
        a = dict(valid()["address"], state="NV", zip="89101")
        with self.assertRaises(schema.ValidationError) as cm:
            schema.normalize(valid(address=a), today=TODAY)
        self.assertIn("address.state", cm.exception.errors)
        a = dict(valid()["address"], zip="10001")
        with self.assertRaises(schema.ValidationError) as cm:
            schema.normalize(valid(address=a), today=TODAY)
        self.assertIn("address.zip", cm.exception.errors)

    def test_ca_license_format_and_minimums(self):
        d = dict(valid()["drivers"][0], license_number="12345")
        with self.assertRaises(schema.ValidationError) as cm:
            schema.normalize(valid(drivers=[d]), today=TODAY)
        self.assertIn("drivers.0.license_number", cm.exception.errors)
        out = schema.normalize(valid(), today=TODAY)
        smin = out["coverage"]["options"][0]
        self.assertEqual((smin["bodily_injury"], smin["property_damage"]),
                         ("30/60", "15"))
        self.assertEqual(out["drivers"][0]["gender"], "female")
        self.assertEqual(out["drivers"][0]["license_type"], "operator_personal_auto")

    def test_household_rules(self):
        def errs(r):
            with self.assertRaises(schema.ValidationError) as cm:
                schema.normalize(r, today=TODAY)
            return cm.exception.errors
        self.assertIn("family_household", errs(valid(family_household=False)))
        r = valid(); r["drivers"][0]["marital_status"] = "married"
        self.assertIn("drivers", errs(r))
        spouse = dict(r["drivers"][0], first_name="Sam", relationship="spouse",
                      license_number="D7654321", date_of_birth="1991-02-03")
        r["drivers"].append(spouse)
        out = schema.normalize(r, today=TODAY)
        self.assertTrue(out["family_household"])
        r["drivers"][1]["relationship"] = "other"
        self.assertIn("drivers.1.relationship", errs(r))

    def test_weather_theft_glass_claims_dont_decline(self):
        claims = {"any": True, "items": [{"type": "theft_vandalism_fire", "when": "1_2yrs",
                                          "paid_over_1000": "yes"}]}
        out = schema.normalize(valid(other_claims=claims), today=TODAY)
        self.assertEqual(out["other_claims"]["items"][0]["type"], "theft_vandalism_fire")
        self.assertFalse(schema.normalize(valid(), today=TODAY)["other_claims"]["any"])
        bad = {"any": True, "items": [{"type": "accident", "when": "", "paid_over_1000": "yes"}]}
        with self.assertRaises(schema.ValidationError) as cm:
            schema.normalize(valid(other_claims=bad), today=TODAY)
        self.assertIn("claims.0.type", cm.exception.errors)
        self.assertIn("claims.0.when", cm.exception.errors)

    def test_vin_required(self):
        v = dict(valid()["vehicles"][0], vin="")
        with self.assertRaises(schema.ValidationError) as cm:
            schema.normalize(valid(vehicles=[v]), today=TODAY)
        self.assertIn("vehicles.0.vin", cm.exception.errors)

    def test_sr22_declines(self):
        for v, msg in ((True, "SR-22"), (None, "Please answer")):
            d = dict(valid()["drivers"][0], sr22_required=v)
            with self.assertRaises(schema.ValidationError) as cm:
                schema.normalize(valid(drivers=[d]), today=TODAY)
            self.assertIn(msg, cm.exception.errors["drivers.0.sr22_required"])
        self.assertFalse(schema.normalize(valid(), today=TODAY)["drivers"][0]["sr22_required"])

    def test_license_must_be_valid_3_years(self):
        d = dict(valid()["drivers"][0], license_valid_3yr=False)
        with self.assertRaises(schema.ValidationError) as cm:
            schema.normalize(valid(drivers=[d]), today=TODAY)
        self.assertIn("valid", cm.exception.errors["drivers.0.license_valid_3yr"])
        d = dict(valid()["drivers"][0], gender="")
        with self.assertRaises(schema.ValidationError) as cm:
            schema.normalize(valid(drivers=[d]), today=TODAY)
        self.assertIn("drivers.0.gender", cm.exception.errors)

    def test_clean_record_and_assumed_miles(self):
        out = schema.normalize(valid(), today=TODAY)
        self.assertEqual(out["vehicles"][0]["annual_miles"], 10000)
        v = dict(valid()["vehicles"][0], annual_miles="15000")
        self.assertEqual(schema.normalize(valid(vehicles=[v]), today=TODAY)["vehicles"][0]["annual_miles"], 15000)
        v = dict(valid()["vehicles"][0], annual_miles="6000")
        with self.assertRaises(schema.ValidationError) as cm:
            schema.normalize(valid(vehicles=[v]), today=TODAY)
        self.assertIn("vehicles.0.annual_miles", cm.exception.errors)
        self.assertTrue(out["drivers"][0]["clean_record"])
        d = dict(valid()["drivers"][0], clean_record=False)
        with self.assertRaises(schema.ValidationError) as cm:
            schema.normalize(valid(drivers=[d]), today=TODAY)
        self.assertIn("no accidents", cm.exception.errors["drivers.0.clean_record"])
        # born 1990-06-20, so 36 on TODAY
        self.assertEqual(out["drivers"][0]["age_first_licensed"], 16)
        self.assertEqual(out["drivers"][0]["years_licensed"], 20)
        d = dict(valid()["drivers"][0], age_first_licensed="25")
        self.assertEqual(schema.normalize(valid(drivers=[d]), today=TODAY)["drivers"][0]["years_licensed"], 11)
        for bad in ("15", "56", "40"):  # below 16, above 55, older than the driver
            d = dict(valid()["drivers"][0], age_first_licensed=bad)
            with self.assertRaises(schema.ValidationError) as cm:
                schema.normalize(valid(drivers=[d]), today=TODAY)
            self.assertIn("drivers.0.age_first_licensed", cm.exception.errors)

    def test_start_today_in_california(self):
        out = schema.normalize(valid(coverage={
                                               "effective_date": schema.california_today().isoformat()}))
        self.assertEqual(out["coverage"]["effective_date"], schema.california_today().isoformat())

    def test_effective_date_window(self):
        with self.assertRaises(schema.ValidationError) as cm:
            schema.normalize(valid(coverage={
                                             "effective_date": "2027-03-01"}), today=TODAY)
        self.assertIn("coverage.effective_date", cm.exception.errors)

    def test_license_scan_metadata_is_kept(self):
        out = schema.normalize(valid(license_scan=[{"source": "barcode",
                                                    "expires": "2028-06-20"}]), today=TODAY)
        self.assertEqual(out["drivers"][0]["license_read_from"], "barcode")
        self.assertEqual(out["drivers"][0]["license_expires"], "2028-06-20")


class LicenseTests(unittest.TestCase):
    def test_parse_aamva(self):
        f = license.parse_aamva(AAMVA)
        self.assertEqual((f["first_name"], f["middle_name"], f["last_name"]), ("John", "", "Sample"))
        self.assertEqual(f["date_of_birth"], "1990-06-20")
        self.assertEqual(f["gender"], "male")
        self.assertEqual(f["license_number"], "D1234562")
        self.assertEqual(f["license_state"], "CA")
        self.assertEqual(f["license_expires"], "2028-06-20")
        self.assertEqual(f["address"], {"street": "123 Main Street", "city": "Sacramento",
                                        "state": "CA", "zip": "95822"})

    def test_parse_aamva_v1_full_name_and_zip4(self):
        text = ("@\n\x1e\rANSI 6360100101DL00290190DLDAQS12345678\nDAASMITH,JANE,Q\n"
                "DBB19850102\nDAG1 ELM ST\nDAIMIAMI\nDAJFL\nDAK331011234\nDBC2\n")
        f = license.parse_aamva(text)
        self.assertEqual((f["first_name"], f["middle_name"], f["last_name"]), ("Jane", "Q", "Smith"))
        self.assertEqual(f["address"]["zip"], "33101-1234")

    def test_not_a_license(self):
        self.assertIsNone(license.parse_aamva("hello world"))
        self.assertIsNone(license.parse_aamva(""))

    def test_scan_flags_expired_license(self):
        r = license.scan(barcode_text=AAMVA, today=date(2029, 1, 1))
        self.assertEqual(r["source"], "barcode")
        self.assertTrue(any("expired" in w for w in r["warnings"]))

    def test_scan_nothing_readable(self):
        r = license.scan(barcode_text="", back=JPEG)
        self.assertIsNone(r["fields"])


class VinTests(unittest.TestCase):
    GOOD = "1HGCM82633A004352"  # valid check digit

    def test_check_digit(self):
        from quote_intake import vin
        self.assertTrue(vin.check_digit_ok(self.GOOD))
        self.assertFalse(vin.check_digit_ok("1HGCM82634A004352"))
        self.assertFalse(vin.check_digit_ok("short"))

    def test_find_vin_in_barcode_text(self):
        from quote_intake import vin
        self.assertEqual(vin.find_vin("I" + self.GOOD), self.GOOD)  # Code 39 import prefix
        self.assertEqual(vin.find_vin("junk " + self.GOOD + " more"), self.GOOD)
        self.assertEqual(vin.find_vin("1HGCM82634A004352"), "")

    def test_scan(self):
        from quote_intake import vin
        r = vin.scan(barcode_text=self.GOOD)
        self.assertEqual((r["source"], r["vin"]), ("barcode", self.GOOD))
        self.assertEqual(vin.scan(barcode_text="", photo=JPEG)["vin"], "")

    def test_schema_checks_vin(self):
        v = dict(valid()["vehicles"][0], vin=self.GOOD, vin_read_from="barcode")
        out = schema.normalize(valid(vehicles=[v]), today=TODAY)
        self.assertEqual(out["vehicles"][0]["vin_read_from"], "barcode")
        v = dict(v, vin="1HGCM82634A004352")
        with self.assertRaises(schema.ValidationError) as cm:
            schema.normalize(valid(vehicles=[v]), today=TODAY)
        self.assertIn("vehicles.0.vin", cm.exception.errors)


class VehicleDataTests(unittest.TestCase):
    def test_decode_and_plate_parse(self):
        from quote_intake import plate, vehicle_data
        sent = []
        def fake(vin):
            sent.append(vin)
            return {"Results": [{"ModelYear": "2003", "Make": "HONDA", "Model": "Accord"}]}
        self.assertEqual(vehicle_data.decode("1hgcm82633a004352", fetch=fake),
                         {"year": "2003", "make": "HONDA", "model": "Accord"})
        self.assertEqual(sent, ["1HGCM82633A004352"])  # only the VIN is sent
        self.assertIsNone(vehicle_data.decode("1HGCM82633A004353", fetch=fake))  # bad check digit
        self.assertIsNone(vehicle_data.decode("2HGCM82633A004352", fetch=lambda v: 1 / 0))
        self.assertEqual(plate.parse_result({"found": True, "all_clear": True, "plate": "8abc 123", "state": "ca"}),
                         ("8ABC123", "CA", True))
        self.assertEqual(plate.parse_result({"found": True, "all_clear": False, "plate": "8AB?123", "state": "CA"}),
                         ("", "", False))


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.store = QuoteStore(self.dir)

    def tearDown(self):
        shutil.rmtree(self.dir)

    def test_create_and_read_back(self):
        rec = schema.normalize(valid(), today=TODAY)
        stored = self.store.create(rec, {"license_front_0": JPEG, "plate_0": PNG})
        self.assertEqual(self.store.get(stored["id"])["drivers"][0]["license_front_photo"],
                         "license_front_0.jpg")
        self.assertEqual(stored["vehicles"][0]["plate_photo"], "plate_0.png")
        path = self.store.photo_path(stored["id"], "plate_0.png")
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
        self.assertEqual(len(self.store.list()), 1)

    def test_purge_photos_after_30_days(self):
        from datetime import datetime, timezone
        rec = schema.normalize(valid(), today=TODAY)
        old = self.store.create(rec, {"license_front_0": JPEG, "plate_0": JPEG, "vin_0": PNG})
        held = self.store.create(schema.normalize(valid(), today=TODAY), {"plate_0": JPEG})
        path = os.path.join(self.dir, held["id"], "record.json")
        data = json.load(open(path))
        data["photo_hold"] = True
        json.dump(data, open(path, "w"))
        created = datetime.fromisoformat(old["created_at"])
        self.assertEqual(self.store.purge_photos(now=created + timedelta(days=29)), [])
        self.assertEqual(self.store.purge_photos(now=created + timedelta(days=31)), [old["id"]])
        after = self.store.get(old["id"])
        self.assertEqual(after["photos"], [])
        self.assertNotIn("plate_photo", after["vehicles"][0])
        self.assertNotIn("vin_photo", after["vehicles"][0])
        self.assertEqual(sorted(os.listdir(os.path.join(self.dir, old["id"]))), ["record.json"])
        self.assertEqual(len(self.store.get(held["id"])["photos"]), 1)

    def test_rejects_bad_photos(self):
        rec = schema.normalize(valid(), today=TODAY)
        from quote_intake.storage import PhotoError
        with self.assertRaises(PhotoError):
            self.store.create(rec, {"plate_0": b"not an image"})
        with self.assertRaises(PhotoError):
            self.store.create(rec, {"plate_3": JPEG})  # no 4th vehicle
        with self.assertRaises(PhotoError):
            self.store.create(rec, {"../../etc": JPEG})
        self.assertEqual(os.listdir(self.dir), [])

    def test_rejects_path_tricks(self):
        with self.assertRaises(KeyError):
            self.store.get("../../etc/passwd")
        with self.assertRaises(KeyError):
            self.store.photo_path("qr_0000000000000000", "../record.json")


def multipart(fields, files):
    boundary = uuid.uuid4().hex
    buf = io.BytesIO()
    for k, v in fields.items():
        buf.write(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n'.encode())
        buf.write(v.encode() + b"\r\n")
    for k, v in files.items():
        buf.write(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"; '
                  f'filename="{k}.jpg"\r\nContent-Type: image/jpeg\r\n\r\n'.encode())
        buf.write(v + b"\r\n")
    buf.write(f"--{boundary}--\r\n".encode())
    return buf.getvalue(), f"multipart/form-data; boundary={boundary}"


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        os.environ["AGENCY_TOKEN"] = "test-token"
        server.Handler.store = QuoteStore(cls.dir)
        server.Handler.log_message = lambda *a: None
        cls.httpd = server.ThreadingServer(("127.0.0.1", 0), server.Handler)
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        shutil.rmtree(cls.dir)

    def post(self, path, fields, files):
        body, ctype = multipart(fields, files)
        req = urllib.request.Request(self.base + path, data=body,
                                     headers={"Content-Type": ctype}, method="POST")
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)

    def get(self, path, token="test-token"):
        req = urllib.request.Request(self.base + path,
                                     headers={"Authorization": f"Bearer {token}"} if token else {})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def post_json(self, path, obj, token=None):
        h = {"Content-Type": "application/json"}
        if token:
            h["Authorization"] = f"Bearer {token}"
        req = urllib.request.Request(self.base + path, data=json.dumps(obj).encode(),
                                     headers=h, method="POST")
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)

    def test_three_options_prices_and_choice(self):
        v = dict(valid()["vehicles"][0], ownership="lease", lienholder="Toyota Financial Services")
        data = valid(vehicles=[v], coverage={"effective_date": (date.today() + timedelta(days=3)).isoformat()})
        status, body = self.post("/api/quote-requests", {"data": json.dumps(data)}, {})
        self.assertEqual(status, 201, body)
        rid = body["id"]
        # Staff-only routes need the agency token.
        self.assertEqual(self.get("/api/quote-requests", token=None)[0], 403)
        self.assertEqual(self.get(f"/api/quote-requests/{rid}", token="wrong")[0], 403)
        prices = {"carrier": "MOTER", "term_months": 6,
                  "prices": {"state_minimum": "", "standard": "612.40", "premium": "$798"},
                  "quote_numbers": {"standard": "5003892", "premium": "5003893"}}
        self.assertEqual(self.post_json(f"/api/quote-requests/{rid}/prices", prices)[0], 403)
        status, res = self.post_json(f"/api/quote-requests/{rid}/prices", prices, token="test-token")
        self.assertEqual(status, 200, res)
        self.assertEqual(res["quotes"][0]["prices"],
                         {"state_minimum": None, "standard": 612.4, "premium": 798.0})
        # The public results view has prices but no personal details.
        status, raw = self.get(f"/api/quote-requests/{rid}/results", token=None)
        self.assertEqual(status, 200)
        self.assertNotIn(b"Pat", raw)
        self.assertNotIn(b"D1234562", raw)
        res = json.loads(raw)
        self.assertFalse(res["options"][0]["available"])
        self.assertEqual(res["agency"]["ca_license_number"], "0M47039")
        status, err = self.post_json(f"/api/quote-requests/{rid}/choice",
                                     {"package": "state_minimum", "carrier": "MOTER"})
        self.assertEqual(status, 422)
        status, res = self.post_json(f"/api/quote-requests/{rid}/choice",
                                     {"package": "standard", "carrier": "MOTER"})
        self.assertEqual((status, res["choice"]["price"]), (200, 612.4))
        self.assertEqual(res["quotes"][0]["quote_numbers"]["standard"], "5003892")
        self.assertEqual(res["choice"]["carrier_quote_number"], "5003892")
        bad = dict(prices, quote_numbers={"standard": "<script>"})
        self.assertEqual(self.post_json(f"/api/quote-requests/{rid}/prices", bad, token="test-token")[0], 422)
        self.assertEqual(self.get(f"/quote/{rid}", token=None)[0], 200)

    def test_form_page(self):
        with urllib.request.urlopen(self.base + "/") as r:
            self.assertIn(b"Car insurance quote", r.read())

    def test_vin_guide_images(self):
        with urllib.request.urlopen(self.base + "/img/vin-door.svg") as r:
            self.assertEqual(r.headers["Content-Type"], "image/svg+xml")
            self.assertIn(b"<svg", r.read(200))
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(self.base + "/img/index.html")
        self.assertEqual(cm.exception.code, 404)

    def test_privacy_notice_page(self):
        with urllib.request.urlopen(self.base + "/privacy") as r:
            page = r.read()
        self.assertIn(b"Candor Insurance Services privacy notice", page)
        self.assertIn(b"<h2>", page)

    def test_submit_round_trip(self):
        data = valid(coverage={"effective_date": (date.today() + timedelta(days=3)).isoformat()})
        status, body = self.post("/api/quote-requests", {"data": json.dumps(data)},
                                 {"license_front_0": JPEG, "license_back_0": JPEG, "plate_0": JPEG,
                                  "vin_0": JPEG})
        self.assertEqual(status, 201, body)
        status, raw = self.get(f"/api/quote-requests/{body['id']}")
        rec = json.loads(raw)
        self.assertEqual(len(rec["photos"]), 4)
        self.assertEqual(rec["vehicles"][0]["vin_photo"], "vin_0.jpg")
        self.assertEqual(rec["coverage"]["options"][2]["bodily_injury"], "250/500")
        self.assertEqual(self.get(f"/api/quote-requests/{body['id']}/photos/plate_0.jpg")[1], JPEG)

    def test_submit_validation_errors(self):
        status, body = self.post("/api/quote-requests", {"data": json.dumps({"consent": True})}, {})
        self.assertEqual(status, 422)
        self.assertIn("drivers", body["fields"])

    def test_plate_and_vin_decode_endpoints(self):
        status, body = self.post("/api/plate-scan", {}, {"photo": JPEG})
        self.assertEqual((status, body["plate"]), (200, ""))
        self.assertTrue(body["warnings"])
        status, raw = self.get("/api/vin-decode/NOTAVIN", token=None)
        self.assertEqual((status, json.loads(raw)), (200, {"vehicle": None}))

    def test_vin_scan_endpoint(self):
        status, body = self.post("/api/vin-scan", {"barcode": "I1HGCM82633A004352"}, {"photo": JPEG})
        self.assertEqual((status, body["vin"]), (200, "1HGCM82633A004352"))

    def test_license_scan_endpoint(self):
        status, body = self.post("/api/license-scan", {"barcode": AAMVA}, {"back": JPEG})
        self.assertEqual(status, 200)
        self.assertEqual(body["source"], "barcode")
        self.assertEqual(body["fields"]["last_name"], "Sample")
        status, body = self.post("/api/license-scan", {}, {"back": b"nope"})
        self.assertEqual(status, 422)


if __name__ == "__main__":
    unittest.main()
