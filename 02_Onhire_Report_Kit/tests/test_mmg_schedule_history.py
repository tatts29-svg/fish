from collections import Counter
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mmg_schedule_history import schedule_register
from shut_costs import MMG_SCHEDULE


class SiteIQScheduleRegister(unittest.TestCase):
    def test_overlapping_pages_yield_eleven_distinct_schedules(self):
        rows = schedule_register()
        self.assertEqual([r["id"] for r in rows], [35, 37, 39, 78, 101, 146, 196, 216, 254, 268, 287])
        self.assertEqual(Counter(r["year"] for r in rows), {2021: 1, 2022: 2, 2023: 2, 2024: 2, 2025: 1, 2026: 3})
        self.assertEqual(len({r["period_id"] for r in rows}), 11)
        self.assertEqual(len({r["schedule"] for r in rows}), 11)
        self.assertEqual([r["id"] for r in rows if r["status"] == "Active"], [287])
        self.assertEqual([r["id"] for r in rows if r["status"] == "Completed"], [39])
        self.assertEqual(sum(r["status"] == "Ended" for r in rows), 9)
        dates = {r["id"]: r["period_id"] for r in rows}
        self.assertEqual((dates[35], dates[78], dates[254], dates[268], dates[287]),
                         ("nov-2021", "jun-jul-2023", "feb-mar-2026", "july-2026", "nov-dec-2026"))
        self.assertEqual(rows[-1]["schedule"], MMG_SCHEDULE)
        self.assertEqual(rows[0]["schedule"], "OUTM2103 NOVEMBER 2021 SHUTDOWN")
        self.assertNotIn("oct-2025", dates.values())
