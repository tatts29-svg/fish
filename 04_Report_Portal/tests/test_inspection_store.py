import datetime as dt
from io import BytesIO
import json
import tempfile
import unittest
import uuid
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import inspection_store as store
import server
from test_swms import PortalHTTPCase


def current():
    return {"as_at": "2026-11-28T07:15", "stock_lines": [{"source_ref": "SLING-SKU", "barcode": "SKU099",
            "category": "lifting", "subtype":"Endless sling", "description":"Sling 1t", "available": 2}],
            "assets": [{"id": "rental:native1", "source_ref": "NATIVE1", "physical_ref": "SD0001/002",
                        "owner": "MMG", "category": "electrical", "scope": "Mains", "description": "Portable light"}]}


def inspection(**fields):
    return {"request_id": str(uuid.uuid4()), "asset_id": "rental:native1", "inspected_on": "2026-11-22",
            "inspector": "Test Inspector", "result": "pass", "due_on": "2026-12-28", **fields}


def enrollment(**fields):
    return {"request_id": str(uuid.uuid4()), "category": "lifting", "description": "Round sling",
            "physical_ref": "SL-001", "source_ref": "SLING-SKU", "owner": "MMG", **fields}


class InspectionStore(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(folder)
        self.projection = current()
        self.enterContext(patch.object(store, "_catalogue", return_value=self.projection))
        self.enterContext(patch.object(store, "_now",
            return_value=dt.datetime(2026, 11, 29, 15, 30, tzinfo=store.QUEENSLAND)))

    def test_annual_tag_guide_follows_the_site_day_independently_of_the_stock_pull(self):
        with patch.object(store, "_now", return_value=dt.datetime(2026, 12, 1, 0, 1, tzinfo=store.QUEENSLAND)):
            catalogue = store.view(self.root)
        self.assertEqual(catalogue["site_date"], "2026-12-01")
        self.assertTrue(catalogue["as_at"].startswith("2026-11"))
        periods = catalogue["tag_periods"]
        self.assertEqual(sorted(m for period in periods for m in period["months"]), list(range(1, 13)))
        self.assertEqual([p["name"] for p in periods if 12 in p["months"]], ["Red"])
        self.assertEqual([p["name"] for p in periods if 11 in p["months"]], ["Yellow"])

    def test_latest_is_by_inspection_date_and_history_survives_catalogue_replacement(self):
        key = "rental:native1"
        initial = store.view(self.root, key)["asset"]
        self.assertEqual((initial["status"], initial["inspection_count"], initial["latest"]), ("unrecorded", 0, None))
        store.submit(self.root, "inspection", inspection(physical_ref="SD12", serial="001", due_on="2026-11-29"))
        store.submit(self.root, "inspection", inspection(inspected_on="2026-11-01", physical_ref="SD-old", result="fail"))
        self.assertEqual(store.view(self.root)["assets"][0]["status"], "due")
        self.projection["assets"].clear()
        history = store.view(self.root, key)
        self.assertEqual(history["asset"]["serial"], "001")
        self.assertEqual(history["asset"]["physical_ref"], "SD12")
        self.assertFalse(history["asset"]["in_inventory"])
        self.assertEqual(history["asset"]["description"], "Portable light")
        self.assertEqual([h["result"] for h in history["history"]], ["pass", "fail"])
        self.assertEqual(history["asset"]["inspection_count"], 2)
        self.projection["assets"] = current()["assets"]
        rebuilt = store.view(self.root)["assets"]
        self.assertEqual(len(rebuilt), 1)
        self.assertTrue(rebuilt[0]["in_inventory"])
        self.assertEqual(rebuilt[0]["latest"]["due_on"], "2026-11-29")

    def test_concurrent_retries_and_physical_mark_collisions(self):
        data = enrollment(serial="023")
        with ThreadPoolExecutor(max_workers=4) as pool:
            entries = list(pool.map(lambda _: store.submit(self.root, "asset", data), range(6)))
        self.assertEqual(len({r["asset_id"] for r in entries}), 1)
        new_id = entries[0]["asset_id"]
        self.assertNotEqual(new_id, data["physical_ref"])
        self.assertEqual(store.view(self.root, new_id)["history"], [])
        for body in (enrollment(physical_ref="sl-001"), dict(data, description="Other device"),
                     enrollment(physical_ref="SD0001/002")):
            with self.assertRaises(store.RegisterError) as failure:
                store.submit(self.root, "asset", body)
            self.assertEqual(failure.exception.status, 409)
        with self.assertRaises(store.RegisterError):
            store.submit(self.root, "asset", enrollment(physical_ref="SKU099"))
        row = inspection(asset_id=new_id, physical_ref="SL-001", result="withdrawn")
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda _: store.submit(self.root, "inspection", row), range(8)))
        saved = store.view(self.root, new_id)
        self.assertEqual((saved["asset"]["inspection_count"], saved["asset"]["status"]), (1, "withdrawn"))
        self.assertEqual(saved["history"][0]["request_id"], row["request_id"])
        with self.assertRaises(store.RegisterError):
            store.submit(self.root, "inspection", inspection(asset_id=new_id, physical_ref="SD0001/002"))
        self.assertEqual(len(store.view(self.root, new_id)["history"]), 1)

    def test_saved_records_survive_a_temporarily_unavailable_inventory(self):
        key = store.submit(self.root, "asset", enrollment())["asset_id"]
        entry = inspection(asset_id=key, result="fail")
        store.submit(self.root, "inspection", entry)
        with patch.object(store, "_catalogue", side_effect=store.RegisterError("Missing inventory", 503)):
            listed = store.view(self.root)
            self.assertIn("saved register", listed["catalogue_notice"])
            self.assertEqual([a["id"] for a in listed["assets"]], [key])
            self.assertEqual(store.view(self.root, key)["history"][0]["result"], "fail")
            self.assertEqual(store.submit(self.root, "inspection", entry)["asset_id"], key)
            with self.assertRaises(store.RegisterError):
                store.submit(self.root, "asset", enrollment(physical_ref="NEW-123"))

    def test_coates_asset_number_remains_primary_even_with_an_older_saved_scan(self):
        asset = dict(id="rental:1225360", source_ref="1225360", physical_ref="1225360",
                     owner="Coates", barcode="COA~5428210", category="electrical", scope="Mains", description="Power lead")
        self.projection["assets"].append(asset)
        for mark in ("COA~5428210", "COA-5428210", "another-number"):
            with self.subTest(mark=mark), self.assertRaisesRegex(store.RegisterError, "1225360"):
                store.submit(self.root, "inspection", inspection(asset_id=asset["id"], physical_ref=mark))
        for mark in ("COA~5428210", "COA-5428210"):
            with self.assertRaisesRegex(store.RegisterError, "Coates asset number"):
                store.submit(self.root, "asset", enrollment(owner="COATES", physical_ref=mark))
        with self.assertRaisesRegex(store.RegisterError, "scan barcode"):
            store.submit(self.root, "asset", enrollment(owner="Another owner", physical_ref="COA~5428210"))
        store.submit(self.root, "inspection", inspection(asset_id=asset["id"], physical_ref="1225360", serial="S-001"))
        with closing(store._connect(self.root)) as db, db:
            db.execute("UPDATE inspection_assets SET physical_ref='COA~5428210' WHERE id=?", (asset["id"],))
            event = db.execute("SELECT payload FROM inspection_events WHERE asset_id=?", (asset["id"],)).fetchone()
            old = dict(json.loads(event["payload"]), physical_ref="COA~5428210")
            db.execute("UPDATE inspection_events SET payload=? WHERE asset_id=?", (json.dumps(old), asset["id"]))
        for clear in (False, True):
            if clear:
                self.projection["assets"].clear()
            report = store.view(self.root, asset["id"])
            saved = report["asset"]
            self.assertEqual((saved["physical_ref"], saved["barcode"], saved["serial"]), ("1225360", "COA~5428210", "S-001"))
            self.assertEqual(report["history"][0]["originally_entered_mark"], "COA~5428210")
            self.assertEqual(saved["latest"]["physical_ref"], "1225360")

    def test_serial_correction_does_not_create_an_inspection_and_survives_a_backdated_report(self):
        key = self.projection["assets"][0]["id"]
        self.projection["assets"][0]["serial"] = "workbook-32"
        update = {"request_id": str(uuid.uuid4()), "asset_id": key,
                  "previous_serial": "workbook-32", "serial": "00071-ABC"}
        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(lambda _: store.submit(self.root, "serial", update), range(3)))
        self.assertEqual(results, [{"asset_id": key}] * 3)
        same_value = dict(update, request_id=str(uuid.uuid4()))
        self.assertEqual(store.submit(self.root, "serial", same_value), {"asset_id": key})
        saved = store.view(self.root, key)
        self.assertEqual((saved["history"], saved["asset"]["serial"]), ([], "00071-ABC"))
        self.assertEqual(len(saved["serial_changes"]), 1)
        stale = dict(update, request_id=str(uuid.uuid4()), serial="stale")
        with self.assertRaises(store.RegisterError) as error:
            store.submit(self.root, "serial", stale)
        self.assertEqual(error.exception.status, 409)
        store.submit(self.root, "inspection", inspection(serial="old", physical_ref="SD009"))
        self.projection["assets"].clear()
        saved = store.view(self.root, key)
        self.assertEqual((saved["asset"]["serial"], saved["asset"]["physical_ref"]), ("00071-ABC", "SD009"))
        self.assertEqual(saved["history"][0]["serial"], "old")
        self.assertEqual(saved["serial_changes"][0]["previous_serial"], "workbook-32")
        for changes in ({"serial": "  "}, {"serial": "bo\ngus"}, {"asset_id": ""}, {"asset_id": "unknown"}):
            with self.subTest(changes=changes), self.assertRaises(store.RegisterError):
                store.submit(self.root, "serial", {**update, **changes, "request_id": str(uuid.uuid4())})

    def test_manual_rigging_declaration_uses_original_enrolment_date_and_keeps_failed_inspection(self):
        role = {"company": "Coates", "inspector": "Example Inspector", "month": "2026-11",
                "category": "lifting", "label": "Coates compliant"}
        self.projection["coates_declarations"] = {"lifting": role}
        key = store.submit(self.root, "asset", enrollment(owner="COATES"))["asset_id"]
        with patch.object(store, "_now", return_value=dt.datetime(2027, 1, 2, 7, 30, tzinfo=store.QUEENSLAND)):
            store.submit(self.root, "inspection", inspection(asset_id=key, result="fail"))
            later = store.submit(self.root, "asset", enrollment(owner="Coates", physical_ref="SL-111"))["asset_id"]
            self.assertIsNone(store.view(self.root, later)["asset"]["coates_declaration"])
        item = store.view(self.root, key)["asset"]
        self.assertEqual((item["coates_declaration"], item["status"], item["inspection_count"]), (role, "failed", 1))

    def test_battery_packs_keep_physical_marks_and_preserve_previously_entered_record(self):
        existing = self.projection["assets"][0]
        key = existing["id"]
        legacy = inspection(serial="OLD-DATA", physical_ref="SD-MARK", tag="T1")
        store.submit(self.root, "inspection", legacy)
        previous_edit = {"request_id": str(uuid.uuid4()), "asset_id": key, "previous_serial": "OLD-DATA",
                         "serial": "ORIGINAL-EDIT"}
        store.submit(self.root, "serial", previous_edit)
        workbook_fields = {"serial": "WORKBOOK-OLD", "make": "Example"}
        existing.update(description="Motorola radio battery", scope="Battery pack", subtype="Radio batteries",
                        registers=["electrical", "radio", "battery"], workbook_evidence=workbook_fields)
        for offline in (False, True):
            if offline:
                # Simulate an earlier ledger snapshot saved before packs had a separate register.
                with closing(store._connect(self.root)) as db, db:
                    snapshot = dict(existing, serial="OLD-DATA", source="Rental Stock")
                    db.execute("UPDATE inspection_assets SET snapshot=? WHERE id=?", (json.dumps(snapshot), key))
                self.projection["assets"].clear()
            report = store.view(self.root, key)
            row = report["asset"]
            self.assertFalse(row["serial_applicable"])
            self.assertEqual((row["physical_ref"], row["serial"], row["latest"]["serial"]), ("SD-MARK", "", ""))
            self.assertIn("radio_battery", row["registers"])
            self.assertNotIn("serial", row["workbook_evidence"])
            self.assertEqual(report["history"][0]["serial"], "OLD-DATA")
            self.assertEqual(workbook_fields["serial"], "WORKBOOK-OLD")
            self.assertEqual(store.submit(self.root, "inspection", legacy)["asset_id"], key)
            self.assertEqual(store.submit(self.root, "serial", previous_edit)["asset_id"], key)
            self.assertEqual([change["serial"] for change in report["serial_changes"]], ["ORIGINAL-EDIT"])
            new_serial = {"request_id": str(uuid.uuid4()), "asset_id": key, "serial": "X", "previous_serial": ""}
            for kind, payload in (("serial", new_serial), ("inspection", inspection(serial="X"))):
                with self.assertRaisesRegex(store.RegisterError, "tracked by its asset number"):
                    store.submit(self.root, kind, payload)
            self.assertEqual(store.view(self.root, key)["asset"]["inspection_count"], 1)
        store.submit(self.root, "inspection", inspection(tag="T2"))
        self.assertEqual(store.view(self.root, key)["asset"]["inspection_count"], 2)

    def test_pack_enrolment_rejects_serial_and_eligible_tools_and_radios_accept_it(self):
        cases = [("radio_battery", "PMNN", False), ("battery", "Milwaukee battery pack", False),
                 ("other", "Motorola radio battery", False), ("radio", "Motorola radio", True),
                 ("battery", "Cordless drill", True), ("electrical", "Radio battery charger 240V", True)]
        for i, (category, description, allowed) in enumerate(cases):
            payload = enrollment(category=category, description=description,
                                 physical_ref=f"REF-{i}", source_ref="", serial="000TEST")
            with self.subTest(description=description):
                if not allowed:
                    with self.assertRaisesRegex(store.RegisterError, "tracked by its asset number"):
                        store.submit(self.root, "asset", payload)
                    payload["serial"] = ""
                key = store.submit(self.root, "asset", payload)["asset_id"]
                saved = store.view(self.root, key)["asset"]
                self.assertEqual((saved["serial_applicable"], saved["serial"]), (allowed, payload["serial"]))
                self.assertEqual(saved["physical_ref"], f"REF-{i}")

    def test_legacy_other_is_excluded_from_lists_but_keeps_its_exact_inspection_history(self):
        key = self.projection["assets"][0]["id"]
        original = inspection(result="fail", notes="Recorded condition")
        store.submit(self.root, "inspection", original)
        with closing(store._connect(self.root)) as db, db:
            row = self.projection["assets"][0]
            snapshot = dict(row, description="Cable hook - plastic", category="other",
                            scope="Unpowered accessory", registers=["other"], serial_applicable=True)
            db.execute("UPDATE inspection_assets SET snapshot=? WHERE id=?", (json.dumps(snapshot), key))
        self.projection["assets"].clear()
        self.projection["stock_lines"].extend([
            {"description": "TAPE,INS,ELEC,BLK", "source_ref": "T001", "category": "other"},
            {"description": "CABLE,TIE,300MM", "source_ref": "T002", "category": "electrical"},
            {"description": "Endless round sling", "source_ref": "S001", "category": "other"}])
        listed = store.view(self.root)
        self.assertEqual(listed["assets"], [])
        self.assertEqual({r["source_ref"]: r["category"] for r in listed["stock_lines"]},
                         {"SLING-SKU": "lifting", "S001": "lifting"})
        saved = store.view(self.root, key)
        self.assertEqual((saved["asset"]["registers"], saved["history"][0]["result"]), ([], "fail"))
        self.assertEqual(store.submit(self.root, "inspection", original), {"asset_id": key})
        with self.assertRaises(store.RegisterError):
            store.submit(self.root, "inspection", inspection())
        with self.assertRaises(store.RegisterError):
            store.submit(self.root, "asset", enrollment(category="other", description="Cable hook - plastic"))

    def test_status_and_dates(self):
        for field, value in (("inspected_on", "2026-12-01"), ("inspected_on", "20261101"), ("inspector", " "),
                             ("due_on", "2026-11-18"), ("result", "unrecorded"), ("tag", 123)):
            with self.subTest(field=field), self.assertRaises(store.RegisterError):
                store.submit(self.root, "inspection", inspection(**{field: value}))
        for result, due, expected in (("pass", "", "passed"), ("pass", "2026-11-28", "overdue"),
                                      ("pass", "2026-11-29", "due"), ("pass", "2026-12-29", "due_soon"),
                                      ("pass", "2026-12-30", "passed"), ("fail", "2026-11-28", "failed")):
            store.submit(self.root, "inspection", inspection(result=result, due_on=due))
            self.assertEqual(store.view(self.root)["assets"][0]["status"], expected)


class InspectionAccess(PortalHTTPCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(store, "_catalogue", return_value=current()))

    def test_authorized_excel_download_contains_current_record_and_saved_inspection(self):
        from openpyxl import load_workbook

        url = "/inspections/register.xlsx"
        self.assertEqual(self.request("GET", url)[0], 401)
        store.submit(self.root, "inspection", inspection(inspector="Workbook Inspector"))
        cookie = {"Cookie": "s=" + server._session("client")}
        status, headers, content = self.request("GET", url, headers=cookie)
        self.assertEqual(status, 200)
        self.assertIn("spreadsheetml", headers["Content-Type"])
        self.assertTrue(headers["Content-Disposition"].startswith("attachment;"))
        self.assertEqual(headers["Cache-Control"], "no-store")
        book = load_workbook(BytesIO(content), read_only=True, data_only=True)
        try:
            data = [v for sheet in book for row in sheet.values for v in row]
            self.assertIn("Workbook Inspector", data)
            self.assertIn("SD0001/002", data)
        finally:
            book.close()
        status, head, content = self.request("HEAD", url, headers=cookie)
        self.assertEqual((status, content), (200, b""))
        self.assertGreater(int(head["Content-Length"]), 1000)
        (self.root / "job/kit/JOB.txt").write_text("customer: Other")
        self.assertEqual(self.request("GET", url, headers=cookie)[0], 404)

    def test_serial_write_requires_edit_role_and_valid_portal_header(self):
        url = "/inspections/serial"
        payload = json.dumps({"request_id": str(uuid.uuid4()), "asset_id": "rental:native1",
                              "serial": "RAD-007", "previous_serial": ""})
        headers = {"Content-Type": "application/json", "X-Portal": "1"}
        self.assertEqual(self.request("POST", url, body=payload, headers=headers)[0], 401)
        self.assertEqual(self.request("POST", url, "client", payload, headers=headers)[0], 403)
        self.assertEqual(self.request("POST", url, "store", payload, headers={"Content-Type": "application/json"})[0], 403)
        self.assertEqual(self.request("POST", url, "store", payload, headers=headers)[0], 200)
        data = json.loads(self.request("GET", "/inspections/history?asset_id=rental%3Anative1", "client")[2])
        self.assertEqual((data["asset"]["serial"], data["asset"]["inspection_count"]), ("RAD-007", 0))

    def test_role_gates_history_and_retry(self):
        path = "/inspections/register"
        self.assertEqual(self.request("GET", path)[0], 401)
        headers = {"Content-Type": "application/json", "X-Portal": "1"}
        row = {"request_id": str(uuid.uuid4()), "asset_id": "rental:native1", "inspector": "Example",
               "inspected_on": "2026-01-01", "result": "pass"}
        for user, editable in (("client", False), ("store", True), ("testmanager", True)):
            cookie = {"Cookie": "s=" + server._session(user)}
            status, response, body = self.request("GET", path, headers=cookie)
            self.assertEqual((status, json.loads(body)["can_edit"]), (200, editable))
            self.assertEqual(response["Cache-Control"], "no-store")
            url = "/inspections/records"
            code, _, _ = self.request("POST", url, body=json.dumps(row), headers={**cookie, **headers})
            self.assertEqual(code, 200 if editable else 403)
        self.assertEqual(self.request("POST", url, "store", json.dumps(row),
                                     headers={"Content-Type": "application/json"})[0], 403)
        self.assertEqual(self.request("POST", url, "store", json.dumps(row), headers={"X-Portal": "1"})[0], 415)
        self.assertEqual(self.request("POST", url, "store", "{", headers=headers)[0], 400)
        self.assertEqual(self.request("GET", "/inspections/history", "store")[0], 400)
        self.assertEqual(self.request("GET", "/inspections/history?asset_id=unknown", "client")[0], 404)
        history = self.request("GET", "/inspections/history?asset_id=rental%3Anative1", "client")
        self.assertEqual((history[0], len(json.loads(history[2])["history"])), (200, 1))
        (self.root / "job/kit/JOB.txt").write_text("customer: Other")
        self.assertEqual(self.request("GET", path, "testmanager")[0], 404)
        self.assertEqual(self.request("POST", url, "testmanager", json.dumps(row), headers=headers)[0], 404)
