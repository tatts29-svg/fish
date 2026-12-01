from collections import Counter
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mmg_schedule_history import schedule_register
from shut_costs import MMG_SCHEDULE


class SiteIQScheduleRegister(unittest.TestCase):
    def test_listings_and_october_2025_invoice_yield_twelve_distinct_schedules(self):
        rows = schedule_register()
        self.assertEqual([r["id"] for r in rows], [35, 37, 39, 78, 101, 146, 196, 216, 225, 254, 268, 287])
        self.assertEqual(Counter(r["year"] for r in rows), {2021: 1, 2022: 2, 2023: 2, 2024: 2, 2025: 2, 2026: 3})
        self.assertEqual(len({r["period_id"] for r in rows}), 12)
        self.assertEqual(len({r["schedule"] for r in rows}), 12)
        self.assertEqual([r["id"] for r in rows if r["status"] == "Active"], [287])
        self.assertEqual([r["id"] for r in rows if r["status"] == "Completed"], [39])
        self.assertEqual(sum(r["status"] == "Ended" for r in rows), 9)
        dates = {r["id"]: r["period_id"] for r in rows}
        self.assertEqual((dates[35], dates[78], dates[254], dates[268], dates[287]),
                         ("nov-2021", "jun-jul-2023", "feb-mar-2026", "july-2026", "nov-dec-2026"))
        self.assertEqual(rows[-1]["schedule"], MMG_SCHEDULE)
        self.assertEqual(rows[0]["schedule"], "OUTM2103 NOVEMBER 2021 SHUTDOWN")
        self.assertEqual(dates[225], "oct-2025")
        self.assertIsNone(next(row["status"] for row in rows if row["id"] == 225))

    def test_anonymous_billing_summaries_use_distinct_codes_and_local_periods(self):
        rows = schedule_register()
        refs = {r["id"]: r["billing"] for r in rows if "billing" in r}
        self.assertEqual(len(refs), 11)
        self.assertNotIn(287, refs)
        self.assertEqual(len({bill["reference"] for bill in refs.values()}), 11)
        for siteiq_id, bill in refs.items():
            self.assertEqual(set(bill), {"reference", "start", "end", "item_codes", "variants"})
            self.assertRegex(bill["reference"], rf"^24-{siteiq_id}-ZINI8488/\d+$")
            self.assertLess(bill["start"], bill["end"])
            self.assertGreaterEqual(bill["item_codes"], bill["variants"])
        self.assertEqual(refs[225], {"reference":"24-225-ZINI8488/3", "start":"2025-10-14T05:00",
                                    "end":"2025-10-24T04:59", "item_codes":516, "variants":420})
        observations = {r["id"]:r["stock_observation"] for r in rows if "stock_observation" in r}
        self.assertEqual(observations, {39:{"source":"MMG Online Report – October 2022, On-Hire Data",
                                           "on":68,"variants":48,"as_at":None}})
