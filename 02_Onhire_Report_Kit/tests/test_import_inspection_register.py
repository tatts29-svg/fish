import datetime as dt
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from openpyxl import Workbook

from import_inspection_register import SHEETS, plan, read_rows


class InspectionImport(TestCase):
    headers = ("Equipment description", "Physical asset ID / engraving", "Serial number", "Inspection date",
               "Result", "Next due", "Inspector", "Test tag / certificate no.", "Action / notes", "Owner",
               "SiteIQ item number", "Product / stock code", "Location checked", "Test type / readings")
    baseline = {"Equipment description":"Corded drill", "Owner":"Coates", "Physical asset ID / engraving":"00003",
                "SiteIQ item number":"00003", "Product / stock code":"DRILL"}
    details = {"Inspection date":dt.date(2026, 1, 8), "Next due":"09/02/2026", "Inspector":"A Driver",
               "Result":"Pass", "Test type / readings":"Instrument A, reading 2"}
    catalogue = {"assets":[dict(id="rental:00003", category="electrical", source_ref="00003", physical_ref="00003")],
                 "stock_lines":[dict(source_ref="SLG-01", barcode="SLG-SKU")]}

    def rows(self, values, title="Electrical", headers=None):
        with TemporaryDirectory() as folder:
            p = Path(folder) / "sheet.xlsx"
            b = Workbook(); b.remove(b.active)
            headers = headers or self.headers
            for name in SHEETS:
                s = b.create_sheet(name)
                for i, h in enumerate(headers, 1):
                    s.cell(4, i, h)
                if name == title:
                    for record in values:
                        s.append([record.get(h) for h in headers])
            b.save(p);b.close()
            return read_rows(p)

    def test_empty_and_incomplete_workbook(self):
        self.assertEqual(self.rows([self.baseline]), [])
        with self.assertRaisesRegex(ValueError, "Electrical row 5"):
            self.rows([dict(self.baseline, Result="Fail")])
        with self.assertRaisesRegex(ValueError, "duplicate inspection"):
            self.rows([{**self.baseline, **self.details}]*2)

    def test_match_record_keep_details_and_skip_previous(self):
        rows = self.rows([{**self.baseline, **self.details}])
        additions, events = plan(rows, self.catalogue, lambda _:[])
        self.assertEqual(additions, {})
        event = events[0][1]
        self.assertEqual((event["asset_id"],event["due_on"],event["result"]), ("rental:00003","2026-02-09","pass"))
        self.assertIn("Instrument A, reading 2",event["notes"])
        self.assertEqual(plan(rows,self.catalogue,lambda _:[event]), ({}, []))
        with self.assertRaisesRegex(ValueError, "different inspection already exists"):
            plan(rows,self.catalogue,lambda _:[dict(event,result="fail")])

    def test_coates_asset_number_from_both_workbook_editions(self):
        item, scan = "1225360", "COA~5428210"
        old = {**self.baseline, **self.details, "SiteIQ item number":item, "Physical asset ID / engraving":scan}
        updated = dict(old, **{"Physical asset ID / engraving":item, "Scan barcode":scan})
        headers = self.headers[:2] + ("Scan barcode",) + self.headers[2:]
        records = self.rows([old])
        self.assertEqual(records, self.rows([updated], headers=headers))
        self.assertEqual(records, self.rows([dict(old, **{"Physical asset ID / engraving":"COA-5428210"})]))
        catalog = {"assets":[dict(id="rental:"+item, category="electrical", owner="Coates",
                                  physical_ref=scan, source_ref=item)]}
        adds, events = plan(records, catalog, lambda _:[])
        self.assertFalse(adds)
        self.assertEqual(events[0][1]["physical_ref"], item)
        self.assertEqual(plan(records,catalog,lambda _:[dict(events[0][1],physical_ref=scan)]), ({}, []))

    def test_unique_sling_mark_matches_after_partial_apply(self):
        data = {**self.details, "Equipment description":"Sling", "Physical asset ID / engraving":"tag-0007",
                "Product / stock code":"SLG-01", "Owner":"MMG"}
        rows = self.rows([data],"Lifting")
        adds,events = plan(rows,self.catalogue,lambda _:[])
        asset_id, upload = next(iter(adds.items()))
        register = {**self.catalogue, "assets":[dict(upload,id=asset_id)]}
        retry = plan(rows,register,lambda _:[])
        self.assertEqual(retry, ({},events))
        rows = self.rows([{**data,"Physical asset ID / engraving":"SLG-SKU"}],"Lifting")
        with self.assertRaisesRegex(ValueError,"stock product"):
            plan(rows,self.catalogue,lambda _:[])

    def test_uncertain_match_blocks_batch_before_writes(self):
        rows = self.rows([{**self.details,**self.baseline,"SiteIQ item number":"transposed"}])
        with self.assertRaisesRegex(ValueError,"could not uniquely match"):
            plan(rows,self.catalogue,lambda _:[])
