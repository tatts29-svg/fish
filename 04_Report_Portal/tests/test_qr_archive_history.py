import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook, load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import qr_reports
import qr_archive_history as archive
from upload_policy import MMG_PROJECT, MMG_SCHEDULE


class ArchivedTransactions(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.workbook = Workbook()
        ref = self.workbook.active
        ref.title = "REFERENCE_INFO"
        ref.append(["PROJECT SCHEDULE", "REPORT_PERIOD", *archive.FILTERS])
        ref.append(["Prior", "01/10/2025 05:00:00 - 31/10/2025 04:59:59", "", "", "", ""])
        self.tab = self.workbook.create_sheet("TRANSACTION_WITHOUT_CHARGES")
        self.header = ["PRODUCT_CATEGORY", "TRANSACTION_ID", "SKU/ITEM_NUMBER", "SKU/ITEM DESCRIPTION",
                       "TRAN_START_DATE", "TRAN_START_TIME", "TRAN_END_DATE", "TRAN_END_TIME",
                       "QUANTITY", "HIRER_NAME", "EMPLOYER_NAME", "LATEST_BARCODE", "RATE"]
        self.tab.append(self.header)
        self.rental = ["Rental", "tx-1", "asset", "Battery", "21/10/2025", "21:22",
                       "24/10/2025", "06:22", 1, "A Worker", "Raw employer", "EQUIPMENT-BARCODE", 99999]
        self.sale = ["Consumable", "tx-2", "sku", "Grease", "21/10/2025", "13:02",
                     "", "", 3, "A Worker", "Raw employer", "PRODUCT-BARCODE", 99999]
        self.tab.append(self.rental)
        self.tab.append(self.sale)

    def project(self, when=datetime(2026, 11, 29, 1, 4)):
        path = self.root / "book.xlsx"
        self.workbook.save(path)
        book = load_workbook(path, read_only=True, data_only=True)
        try:
            return archive.project_transactions(book, "Prior", when, str.title)
        finally:
            book.close()

    def test_raw_filters_scope_conflicts_and_twice_listed_movements(self):
        also = self.workbook.create_sheet("CUSTOMER_CONTRACTOR_EQUIP")
        also.append(self.header)
        also.append(self.rental)
        also.append(self.sale)
        facts = self.project()
        self.assertEqual((len(facts["movements"]), len(facts["draws"]), len(facts["workers"])), (1, 1, 1))
        self.assertEqual(facts["movements"][0]["end"], "2025-10-24")
        self.assertFalse(facts["asat"] or facts["sales_asat"])
        for hidden in ("99999", "EQUIPMENT-BARCODE", "PRODUCT-BARCODE", "tx-1", "tx-2"):
            self.assertNotIn(hidden, json.dumps(facts))
        also["J2"] = "Different worker"
        self.assertFalse(self.project()["movements"])
        self.workbook["REFERENCE_INFO"]["D2"] = "Selected contractor"
        self.assertIsNone(self.project())

    def test_private_archive_replay_protects_broader_or_newer_history(self):
        facts = self.project()
        self.assertTrue(archive.save(self.root, facts))
        self.assertFalse(archive.save(self.root, self.project()))
        self.assertFalse(archive.save(self.root, self.project(datetime(2026, 11, 28, 8))))
        self.assertFalse(archive.save(self.root, dict(facts, period_end="2025-10-18T04:59:59")))
        with self.assertRaisesRegex(ValueError, "disagrees"):
            archive.save(self.root, dict(facts, draws=[]))
        path, = (self.root / "qr_history").glob("*.json")
        self.assertEqual(len(path.stem), 64)
        self.assertEqual(json.loads(path.read_text()), facts)

    def test_company_and_personal_archive_visibility_at_normal_entry_points(self):
        self.tab.append([*self.sale[:1], "unrelated", *self.sale[2:9], "A Worker", "Other employer", "", 0])
        facts = self.project()
        archive.save(self.root, facts)
        person = dict(hirer="A Worker", employer="Raw employer", company="Raw Employer", hirer_id="")
        live = dict(schema=1, project=MMG_PROJECT, schedule=MMG_SCHEDULE, asat="2026-11-29T00:40",
                    sales_asat="", transactions_asat="", hires=[dict(person, item="today", name="Spanner", date="2026-11-28", time="11:00")],
                    draws=[], movements=[], workers=[person])
        (self.root / "qr-report-data.json").write_text(json.dumps(live))
        who = {"name": "A Worker", "hirer": "A Worker", "company": "Raw employer", "person_id": "verified", "barcode": "0035"}
        roster = self.root / "qr-identities.json"
        roster.write_text(json.dumps(dict(schedule=MMG_SCHEDULE, people=[who])))
        self.assertEqual(qr_reports.personal(self.root, "0035")["history"], [])
        options = qr_reports.companies(self.root)["companies"]
        self.assertEqual([o["name"] for o in options], ["Raw Employer"])
        chapter = qr_reports.company(self.root, options[0]["id"])["story"][1]
        self.assertEqual((chapter["issues"],chapter["returned"],chapter["consumable_units"]), (1,1,3))
        self.assertEqual(chapter["last_date"], "2025-10-24")
        self.assertIsNone(chapter["consumable_returns"])
        self.assertTrue(all(line["returned"] is None for line in chapter["consumables"]))
        self.assertTrue(all(day["consumable_returns"] is None for day in chapter["activity"]))
        self.assertIsNone(chapter["hire_count"])
        self.assertEqual(chapter["coverage"]["consumable_issues_asat"], "2026-11-29T01:04")
        self.assertFalse(chapter["coverage"]["sales_asat"])
        self.assertNotIn("Other employer", json.dumps(chapter))
        who["history"] = [{"schedule":"Prior","hirer":"A Worker","company":"Raw employer"}]
        roster.write_text(json.dumps(dict(schedule=MMG_SCHEDULE, people=[who])))
        story = qr_reports.personal(self.root, "0035")["history"]
        self.assertEqual([(s["schedule"],s["issues"],s["returned"]) for s in story], [("Prior",1,1)])
