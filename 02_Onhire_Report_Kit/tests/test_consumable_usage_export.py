"""The client exports must preserve independent quantities, source gaps and period coverage."""

import tempfile
import sys
import unittest
import re
from pathlib import Path
from unittest.mock import patch

from openpyxl import load_workbook
from reportlab import rl_config
from reportlab.lib.colors import HexColor
from reportlab.lib.rl_accel import fp_str

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from design_credit import DESIGN_ID
from consumable_usage_export import INK, write_excel, write_exports
from stock_palette import PRINT_INKS


class ConsumableExportTests(unittest.TestCase):
    def test_stock_only_blanks_credits_and_overlapping_archives_remain_distinct(self):
        snapshot = {
            "project": "MMG Dugald River",
            "as_at": "2026-11-28T12:49:00+10:00",
            "status": "provisional",
            "history": [
                {"id": "jul-2026", "label": "July 2026", "status": "partial", "source": "Sales export"}
            ],
            "rows": [
                {
                    "name": "=Example stock",
                    "sku": "00123",
                    "unit": "",
                    "issued": 0,
                    "credited": 0,
                    "net": 0,
                    "available_for_mmg": 8,
                    "average_issued": None,
                    "average_shuts": 0,
                    "history": [
                        {
                            "id": "jul-2026",
                            "issued": 3,
                            "qualified": False,
                            "observations": [
                                {
                                    "source": "Retained observations",
                                    "issued": 1,
                                    "first_observed": "2026-07-03",
                                }
                            ],
                        }
                    ],
                },
                {
                    "name": "Item 2",
                    "sku": "00124",
                    "unit": "boxes",
                    "issued": 6.125,
                    "credited": 2,
                    "net": 4.125,
                    "available_for_mmg": None,
                    "average_issued": None,
                    "average_shuts": 0,
                    "average_net": None,
                    "net_shuts": 0,
                },
            ],
        }
        with tempfile.TemporaryDirectory() as directory, patch.object(rl_config, "pageCompression", 0):
            root = Path(directory)
            write_exports(snapshot, root)
            w = load_workbook(root / "consumables-usage.xlsx")
            self.addCleanup(w.close)
            self.assertEqual(w.properties.keywords, DESIGN_ID)
            self.assertEqual(w.properties.creator, "Andrew Fisher")
            self.assertIn("Created by Andrew Fisher", w.active["A2"].value)
            self.assertEqual(w.active.oddFooter.center.text, "Created by Andrew Fisher")
            self.assertEqual(w.active["A8"].data_type, "s")
            self.assertEqual(
                list(w.active.values)[7],
                ("=Example stock", "00123", "Not recorded", 8, 0, 0, None, None, None, 0),
            )
            self.assertEqual(
                list(w.active.values)[8], ("Item 2", "00124", "boxes", None, 6.125, 4.125, None, 0, None, 0)
            )
            self.assertEqual(list(w.active.values)[6][3:], (
                "Available to hand back to MMG", "Quantity issued", "Net usage this shutdown", "Average usage per shutdown",
                "Prior shuts with net usage", "Average issued per prior shut", "Prior shuts with gross issues",
            ))
            self.assertEqual(w.active.auto_filter.ref, "A7:J9")
            self.assertEqual(w.active["G9"].number_format, "#,##0.00;-#,##0.00;0.00")
            self.assertEqual(list(w["Historical issues"].values)[4][5:7], (3, "No"))
            self.assertEqual(list(w["Additional observations"].values)[4][7], 1)
            for cell, role in [("D8", "available"), ("E8", "issued"), ("F8", "net")]:
                self.assertEqual(w.active[cell].font.color.rgb[-6:], PRINT_INKS[role][1:])
            for cell in ("D9", "G8", "H8"):
                self.assertEqual(w.active[cell].font.color.rgb[-6:], INK)
            self.assertEqual(w["Historical issues"]["F5"].font.color.rgb[-6:], PRINT_INKS["issued"][1:])
            self.assertEqual(w["Additional observations"]["H5"].font.color.rgb[-6:], PRINT_INKS["issued"][1:])
            pdf = (root / "consumables-usage.pdf").read_bytes()
            self.assertIn(b"/Author (Andrew Fisher)", pdf)
            self.assertIn(b"/Keywords (" + DESIGN_ID.encode("ascii") + b")", pdf)
            self.assertIn(b"Created by Andrew Fisher", pdf)
            # Match the PDF fill and text within the same emitted paragraph.
            self.assertIn(b"Net usage", pdf)
            self.assertNotIn(b"Credited /", pdf)
            for amount, role in [(b"8", "available"), (b"6.125", "issued"), (b"0", "net"),
                                 (b"4.125", "net"), (rb"\227", None)]:
                ink = HexColor(PRINT_INKS[role] if role else "#" + INK)
                rgb = fp_str(*ink.rgb()).encode("ascii")
                self.assertRegex(pdf, re.escape(rgb) + rb" rg\s+BT[^\n]*\(" + re.escape(amount) + rb"\) Tj")
            for phrase in (
                b"Provisional",
                b"00123",
                b"00124",
                b"6.125",
                b"4.125",
                b"July 2026",
                b"No verified complete",
            ):
                self.assertIn(phrase, pdf)

    def test_previous_usage_has_its_own_average_denominator_and_known_zero(self):
        rows = [
            dict(name="Variant 1", net=12, average_issued=8.75, average_shuts=4,
                 average_net=3.25, net_shuts=2),
            dict(name="Variant 2", net=0, average_issued=1, average_shuts=3, average_net=0, net_shuts=1),
            dict(name="Legacy gross only", average_issued=7.5, average_shuts=2),
        ]
        with tempfile.TemporaryDirectory() as directory, patch.object(rl_config, "pageCompression", 0):
            root = Path(directory)
            write_exports({"rows": rows}, root)
            wb = load_workbook(root / "consumables-usage.xlsx")
            try:
                exported = list(wb.active.values)[7:]
                self.assertEqual([row[6:10] for row in exported], [
                    (3.25, 2, 8.75, 4), (0, 1, 1, 3), (None, None, 7.5, 2),
                ])
                self.assertEqual(wb.active["G8"].font.color.rgb[-6:], PRINT_INKS["average"][1:])
                self.assertEqual(wb.active["G9"].font.color.rgb[-6:], PRINT_INKS["average"][1:])
                self.assertEqual(wb.active["G10"].font.color.rgb[-6:], INK)
            finally:
                wb.close()
            pdf = (root / "consumables-usage.pdf").read_bytes()
            self.assertIn(b"(3.25) Tj", pdf)
            self.assertNotIn(b"(8.75) Tj", pdf)

    def test_no_rows_is_explicit_in_both_formats(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(rl_config, "pageCompression", 0):
            root = Path(directory)
            write_exports({"rows": [], "history": [], "status": "provisional"}, root)
            wb = load_workbook(root / "consumables-usage.xlsx")
            try:
                self.assertIn("No product records", wb.active["A8"].value)
                self.assertIn("No historical shutdown sources", wb["Source coverage"]["A5"].value)
            finally:
                wb.close()
            pdf = (root / "consumables-usage.pdf").read_bytes()
            self.assertIn(b"No product records", pdf)
            self.assertIn(b"No historical shutdown sources", pdf)

    def test_original_stock_codes_include_stock_only_lines_and_separate_sources(self):
        period = {"label": "May 2025", "start": "2025-04-27", "end": "2025-05-07",
                  "status": "partial", "as_at": "2026-11-29T00:13:00"}
        item = {"sku": "00027", "name": "=Discontinued product", "issued": 4, "issue_entries": 2}
        data = {"product_sources": [
            {**period, "kind": "sales", "source": "SiteIQ SALES_STOCK",
             "rows": [{**item, "credited": 1, "net": 3, "unit": "each"},
                      {"sku": "00028", "name": "Stock only", "issued": 0, "credited": 0,
                       "net": 0, "issue_entries": 0}]},
            {**period, "kind": "transactions", "source": "SiteIQ TRANSACTIONS", "rows": [item]},
        ]}
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "products.xlsx"
            write_excel(file, data)
            workbook = load_workbook(file)
            try:
                tab = workbook["Original stock codes"]
                self.assertIn("source audit", tab["A1"].value)
                self.assertEqual(tab["F4"].value, "Credited / issued back")
                records = list(tab.values)[4:]
                self.assertEqual([r[1] for r in records], ["00027", "00028", "00027"])
                self.assertEqual(records[0][4:9], (4, 1, 3, 2, "SiteIQ SALES_STOCK"))
                self.assertEqual(records[1][4:9], (0, 0, 0, 0, "SiteIQ SALES_STOCK"))
                self.assertEqual(records[2][3:9], (None, 4, None, None, 2, "SiteIQ TRANSACTIONS"))
                for cell, role in [("E5", "issued"), ("F5", "returned"), ("G5", "net")]:
                    self.assertEqual(tab[cell].font.color.rgb[-6:], PRINT_INKS[role][1:])
                self.assertEqual(tab["F7"].font.color.rgb[-6:], INK)
                self.assertEqual(records[0][9:], ("2025-04-27 to 2025-05-07", "29 Nov 2026 00:13 AEST"))
                self.assertEqual(tab["C5"].data_type, "s")
                self.assertEqual(tab.auto_filter.ref, "A4:K7")
            finally:
                workbook.close()

    def test_changed_codes_and_missing_evidence_in_historical_matches(self):
        records = [
            {"id": "may", "issued": 4, "match_method": "description", "source_sku": "00003",
             "source_name": "Filter 4 mm"},
            {"id": "apr", "issued": 0, "match_method": "barcode", "source_sku": "00004",
             "source_name": "4 mm filter"},
            {"id": "mar", "issued": 6},
            {"id": "feb", "issued": None},
        ]
        report = {"rows": [{"sku": "00600", "name": "Filter 4 mm", "history": records}]}
        with tempfile.TemporaryDirectory() as directory, patch.object(rl_config, "pageCompression", 0):
            write_exports(report, directory)
            path = Path(directory)
            w = load_workbook(path / "consumables-usage.xlsx")
            try:
                history = list(w["Historical issues"].values)
                self.assertIn("unique exact product description", history[2][0])
                self.assertEqual([r[7:] for r in history[4:]], [
                    ("00003", "Filter 4 mm", "Exact product description"),
                    ("00004", "4 mm filter", "Verified barcode"),
                    ("00600", None, "Same stock code"),
                    (None, None, None),
                ])
                self.assertEqual([r[5] for r in history[4:]], [4, 0, 6, None])
            finally:
                w.close()
            self.assertIn(b"product specifications and units", (path / "consumables-usage.pdf").read_bytes())


if __name__ == "__main__":
    unittest.main()
