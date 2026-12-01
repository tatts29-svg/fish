import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from consumable_annual import build
from consumable_usage import SOURCE
from stock_categories import consumable_category


def snapshot(key, start, end, rows, status="complete"):
    period = dict(id=key, label=key, start=start, end=end, as_at="2026-11-28", status=status, source=SOURCE)
    return period, dict(**period, kind="sales", rows=rows)


def item(sku, name, amount, unit=""):
    return dict(sku=sku, name=name, issued=amount, unit=unit)


class AnnualConsumableIssues(unittest.TestCase):
    def test_approved_closeouts_and_historical_assortment(self):
        first, first_file = snapshot("A", "2022-12-30", "2023-01-02", [
            item("old", "Legacy name", 0), item("retired", "MMG GOGGLES,CLEAR", 7),
            item("box", "MMG GOGGLES,SMOKE", 2, "box")])
        second, second_file = snapshot("B", "2022-04-10", "2022-04-28", [
            item("old", "Legacy name", 6), item("current", "MMG GOGGLES,340", 1)])
        partial, partial_file = snapshot("C", "2024-09-10", "2024-09-11", [item("old", "Legacy name", 50)], "partial")
        usage = {"rows":[{"sku":"new","history":[dict(id=x,source_sku="old",qualified=True) for x in ("A","B")]}],
                 "history":[first,second,partial], "product_sources":[first_file, second_file, partial_file,
                     dict(first_file, kind="transactions", rows=[item("old", "Legacy name", 500)])]}
        out = build(usage, [{"sku":"new","category":"Verified family","usage_index":0}], consumable_category)
        self.assertEqual([(p["year"],p["complete"]) for p in out["periods"]], [(2022,True),(2022,True),(2024,False)])
        self.assertEqual(out["total"], {"":[7,7,None], "box":[2,None,None]})
        self.assertEqual(out["categories"]["Verified family"][""], [0,6,None])
        self.assertEqual(out["categories"]["Eye and face protection"], {"":[7,1,None], "box":[2,None,None]})

    def test_unknown_quantity_category_and_unit_are_not_imputed(self):
        snapshots = [snapshot("a","2022-01-01","2022-01-02", [
            item("g","GOGGLES",2),item("u","u",1)]),
            snapshot("b","2023-01-01","2023-01-02", [item("g","GOGGLES",None)]),
            snapshot("c","2024-01-01","2024-01-02", [item("g","GOGGLES",3),item("g2","GOGGLES",2,None)])]
        usage = {"history":[x[0] for x in snapshots], "product_sources":[x[1] for x in snapshots], "rows":[]}
        out = build(usage, [], consumable_category)
        self.assertEqual(out["total"][""],[3,None,None])
        self.assertEqual(out["categories"]["Eye and face protection"][""],[None,None,None])

    def test_conflicting_or_nonmatching_primary_export_is_not_accepted(self):
        period, source = snapshot("a","2022-01-01","2022-01-02",[item("g","GOGGLES",0)])
        for sources in ([dict(source, as_at="2026-10-28")], [source,dict(source,rows=[item("g","GOGGLES",1)])]):
            with self.subTest(sources=sources):
                out = build({"rows":[],"history":[period],"product_sources":sources}, [], consumable_category)
                self.assertFalse(out["periods"][0]["complete"])
                self.assertEqual(out["total"], {})
