import json
import sys
import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server  # Configures the same report-kit module path as the production import endpoint.
import historical_rental_stock as archive
from historical_stock_readings import ARCHIVE, report_snapshot_history


class HistoricalStockReadings(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.path = self.directory / "pull.xlsx"
        self.destination = self.directory / ARCHIVE
        self.schedule = "OUTM2303 - JUNE SHUTDOWN 2023"
        self.moment = "30/06/2023 01:48 PM"

    def workbook(self, kind, records, *, project="MMG Dugald River Mine", hirer="All", extra_filter=None):
        book = Workbook()
        ref = book.active
        ref.title = "REFERENCE_INFO"
        headers = ["PROJECT SCHEDULE", "REQUESTED_DATE/TIME (LOCAL TIME)", "REQUESTED_BY"]
        values = [self.schedule, self.moment, "Private requester"]
        if project:
            headers.append("PROJECT")
            values.append(project)
        if kind == "ON_HIRE":
            headers.append("HIRER")
            values.append(hirer)
        if extra_filter:
            headers.append("TOOLSTORE")
            values.append(extra_filter)
        ref.append(headers)
        ref.append(values)
        sheet = book.create_sheet(kind)
        sheet.append(["ITEM_NUMBER", "PRODUCT_VARIANT", "OWNER" if kind == "RENTAL_STOCK" else "ITEM_OWNER",
                      "ITEM_STATUS", "HIRER_NAME", "ITEM_BARCODE", "COMPANY_NAME"])
        for item, variant, owner, status in records:
            sheet.append([item, variant, owner, status, "Private worker", "Private barcode", "Private hirer"])
        book.save(self.path)
        book.close()

    def store(self):
        return archive.import_snapshot(self.path, self.directory)

    def projection(self):
        return report_snapshot_history(self.destination)["periods"][0]

    def test_independent_observations_and_corroboration(self):
        seen = [("private-item-number", "Small drill", "Coates", "On Hire")]
        available = [("second-private-item", "Small drill", "Coates", "Available for Hire"),
                     ("third-private-item", "Light", "MMG AUSTRALIA LIMITED", "Failed Baseplan")]
        self.workbook("ON_HIRE", seen)
        self.assertTrue(self.store()["changed"])
        first = self.projection()["observations"][0]
        self.assertEqual((first["fleet"], first["on"], first["available"]), (None, 1, None))
        self.workbook("RENTAL_STOCK", seen + available + seen)
        self.assertTrue(self.store()["changed"])
        self.assertFalse(self.store()["changed"])
        period = self.projection()
        self.assertEqual(len(period["observations"]), 1)
        row = period["observations"][0]
        self.assertEqual((row["agreement"], row["on"], row["fleet"], row["available"]), ("matched", 1, 3, 1))
        self.assertEqual(period["highest_observed"], {"as_at": row["as_at"], "on": 1, "fleet": 3})
        saved = self.destination.read_text()
        self.assertNotIn("private", saved.lower())
        self.assertNotIn("private", json.dumps(period).lower())
        self.assertNotIn("variants", row)
        private_source = json.loads(saved)["periods"][0]["observations"][0]["sources"]["RENTAL_STOCK"]
        self.assertEqual(private_source["duplicates"], 1)
        self.assertEqual(private_source["statuses"]["Failed Baseplan"], 1)
        self.assertFalse((self.directory/"hire-interval-history.json").exists())
        self.assertFalse((self.directory/"variant-history.json").exists())

    def test_header_only_inputs_and_distinct_pulls(self):
        self.workbook("RENTAL_STOCK", [])
        self.assertIsNone(self.store()["fleet"])
        self.assertIsNone(self.projection()["highest_observed"])
        self.assertTrue(self.projection()["observations"][0]["empty_rental"])
        self.moment = "30/06/2023 01:49 PM"
        self.workbook("ON_HIRE", [])
        self.assertEqual(self.store()["on"], 0)
        d = self.projection()
        self.assertEqual(len(d["observations"]), 2)
        self.assertEqual((d["highest_observed"]["on"],d["highest_observed"]["fleet"]), (0, None))
        self.assertIsNone(d["observations"][1]["agreement"])

    def test_conflicting_sources_are_visible_and_replay_does_not_overwrite(self):
        self.workbook("RENTAL_STOCK", [("item-1", "Small drill", "Coates", "On Hire")])
        self.store()
        initial = self.destination.read_bytes()
        self.workbook("RENTAL_STOCK", [("item-1", "Light", "Coates", "On Hire")])
        with self.assertRaisesRegex(ValueError, "disagree"):
            self.store()
        self.assertEqual(self.destination.read_bytes(), initial)
        self.workbook("ON_HIRE", [("item-1", "Other variant", "Coates", None)])
        self.store()
        row = self.projection()["observations"][0]
        self.assertEqual(row["agreement"], "disagrees")
        self.assertIsNone(row["on"])
        self.assertIsNone(self.projection()["highest_observed"])
        self.assertEqual(row["source_on"], {"RENTAL_STOCK": 1, "ON_HIRE": 1})

    def test_site_named_september_evidence_only_on_arrival(self):
        self.schedule = "OUTM2303 - September Shutdown 2023"
        self.moment = "15/09/2023 03:04 PM"
        self.workbook("ON_HIRE", [])
        self.assertEqual(self.store()["label"], "Sep 2023")
        self.assertEqual(self.projection()["schedule"], self.schedule)
        self.workbook("RENTAL_STOCK", [], project=None)
        with self.assertRaises(ValueError):
            self.store()
        self.moment = "03/11/2023 06:10 PM"
        self.workbook("ON_HIRE", [])
        with self.assertRaises(ValueError):
            self.store()

    def test_project_scope_and_usable_rows(self):
        for kind, kw in (("ON_HIRE", {"hirer":"Private selection"}), ("ON_HIRE", {"project":None}),
                         ("RENTAL_STOCK", {"project":"Another mine"}), ("RENTAL_STOCK", {"project":None}),
                         ("RENTAL_STOCK", {"extra_filter":"Selected"})):
            self.workbook(kind, [], **kw)
            with self.subTest(kind=kind, kw=kw), self.assertRaises(ValueError):
                self.store()
        for rows in ([("", "Light", "Coates", "On Hire")],
                     [("conflict", "Light", "Coates", "On Hire"), ("conflict", "Light", "Coates", "Available for Hire")]):
            self.workbook("RENTAL_STOCK", rows)
            with self.assertRaises(ValueError):
                self.store()
        self.moment = "30/06/2026 01:48 PM"
        self.workbook("ON_HIRE", [])
        with self.assertRaises(ValueError):
            self.store()
        self.schedule = "Current or unrelated schedule"
        self.workbook("RENTAL_STOCK", [])
        with self.assertRaises(ValueError):
            self.store()
        self.assertFalse(self.destination.exists())


if __name__ == "__main__":
    unittest.main()
