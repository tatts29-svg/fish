import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import inspection_store
import inspection_workbook_evidence as evidence


def workbook():
    return {"assets": {"rental:sample-1": {
        "category": "electrical", "description": "Portable light", "scope": "Mains", "owner": "Coates",
        "source_ref": "SAMPLE-1", "physical_ref": "SAMPLE-1", "barcode": "COA~EXAMPLE",
        "workbook_evidence": {"electrical_test_no": "Example 15", "serial": "0007", "inspection_month": "2026-11"}},
        "rental:sample-2": {"category": "height", "description": "Fall-arrest harness", "owner": "MMG",
                            "source_ref": "SAMPLE-2", "physical_ref": "", "workbook_evidence": {}}},
        "mmg_asset_ids": frozenset({"rental:sample-2", "rental:radio"}),
        "stock_lines": {"SLING-SKU": {"source_ref": "SLING-SKU", "category": "lifting", "owner": "MMG",
                                      "available": 2, "issued": 3, "wll_t": 1}}}


class WorkbookEvidence(unittest.TestCase):
    def test_workbook_only_assets_and_distinct_owner_declaration(self):
        with TemporaryDirectory() as folder, patch.object(evidence, "source", return_value=workbook()):
            report = inspection_store.view(Path(folder))
        assets = {asset["id"]: asset for asset in report["assets"]}
        self.assertEqual(len(assets), 2)
        light = assets["rental:sample-1"]
        self.assertEqual(light["barcode"], "COA~EXAMPLE")
        self.assertEqual(light["physical_ref"], "SAMPLE-1")
        self.assertEqual(light["serial"], "0007")
        self.assertEqual(light["workbook_evidence"]["electrical_test_no"], "Example 15")
        self.assertIsNone(light["owner_testing"])
        for asset in assets.values():
            self.assertIsNone(asset["latest"])
            self.assertFalse(asset["in_inventory"])
            self.assertEqual(asset["inspection_count"], 0)
        self.assertEqual(assets["rental:sample-2"]["owner_testing"], evidence.OWNER_TESTING)
        sling = report["stock_lines"][0]
        self.assertEqual((sling["workbook_available"], sling["workbook_issued"]), (2, 3))
        self.assertIsNone(sling["available"])
        self.assertEqual(sling["owner_testing"], evidence.OWNER_TESTING)
        self.assertIn("November equipment register", report["catalogue_notice"])

    def test_confirmed_provider_and_scope_do_not_create_individual_test_results(self):
        records = workbook()
        roles = records["coates_declarations"] = {
            category: {"category": category, "label": "Coates compliant", "month": "2026-11",
                       "company": "Coates", "inspector": "Example " + category}
            for category in ("electrical", "height", "lifting")}
        roles["electrical"]["test_no"] = "DEMO-1"
        records["coates_asset_ids"] = {"rental:sample-1"}
        rows = [{"id": "rental:" + name, "owner": owner, "category": category,
                 "scope": scope, "description": name} for name, owner, category, scope in (
                    ("power lead", "Coates", "electrical", "Mains"),
                    ("lifeline", "Coates", "height", "Personal fall protection"),
                    ("hoist", "Coates", "lifting", "Load lifting"),
                    ("cordless tool", "Coates", "electrical", "Battery powered"),
                    ("cable hook", "Coates", "electrical", "Unpowered accessory"),
                    ("MMG lead", "MMG", "electrical", "Mains"),
                    ("other lead", "Other", "electrical", "Mains"))]
        live = {"assets": rows, "stock_lines": [], "as_at": "2026-11-30"}
        result = evidence.attach(live, records)
        by_id = {asset["id"]: asset["coates_declaration"] for asset in result["assets"]}
        for name, category in (("power lead", "electrical"), ("lifeline", "height"), ("hoist", "lifting")):
            self.assertEqual(by_id["rental:" + name], roles[category])
        for name in ("cordless tool", "cable hook", "MMG lead", "other lead"):
            self.assertIsNone(by_id["rental:" + name])
        self.assertNotIn("test_no", by_id["rental:hoist"])
        self.assertEqual(result["coates_declarations"], roles)
        self.assertTrue(all(not line.get("coates_declaration") for line in result["stock_lines"]))
        live["as_at"] = "2027-02-01"
        # Only an asset explicitly included in November keeps that confirmation.
        item = records["assets"]["rental:sample-1"]
        item["workbook_evidence"]["inspection_company"] = "Coates"
        later = {a["id"]: a for a in evidence.attach(live, records)["assets"]}
        self.assertIsNone(later["rental:power lead"]["coates_declaration"])
        self.assertEqual(later["rental:sample-1"]["coates_declaration"], roles["electrical"])

    def test_archive_follows_known_item_and_newer_stock_wins_for_inventory(self):
        item = {"id": "rental:radio", "description": "Handheld radio", "owner": "MMG", "physical_ref": "SD/002"}
        fresh = {"id": "rental:new-2027", "owner": "MMG"}
        live = {"assets": [item, fresh], "as_at": "2027-01-02", "sales_as_at": "2027-01-02",
                "stock_lines": [{"source_ref": "SLING-SKU", "category": "lifting", "owner": "MMG", "available": 19}]}
        merged = evidence.attach(live, workbook())
        assets = {a["id"]: a for a in merged["assets"]}
        self.assertTrue(assets["rental:radio"]["in_inventory"])
        self.assertEqual(assets["rental:radio"]["owner_testing"], evidence.OWNER_TESTING)
        self.assertIsNone(assets["rental:new-2027"]["owner_testing"])
        line = merged["stock_lines"][0]
        self.assertEqual((line["available"], line["workbook_available"], line["wll_t"]), (19, 2, 1))


if __name__ == "__main__":
    unittest.main()
