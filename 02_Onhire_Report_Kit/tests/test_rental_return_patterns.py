import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rental_return_patterns import holder_summaries, period_summary, staff_report, summarise


def hire(start, end, **identity):
    day, _, clock = start.partition("T")
    ret_day, _, ret_clock = end.partition("T")
    return dict(start=day, start_time=clock, end=ret_day, end_time=ret_clock, **identity)


class ReturnPatterns(unittest.TestCase):
    period = {"period_start": "2026-11-24T05:00:00", "period_end": "2026-11-29T04:59:59",
              "transactions_asat": "2026-11-28T20:00"}

    def test_shifts_cross_midnight_and_change_at_0600_and_1800(self):
        rows = [hire("2026-11-25T22:40", "2026-11-26T05:59"),
                hire("2026-11-25T22:40", "2026-11-26T06:00"),
                hire("2026-11-26T17:59", "2026-11-26T18:00"),
                hire("2026-11-26T18:00", "2026-11-26T22:00"),
                hire("2026-11-26", "2026-11-26"),
                hire("2026-11-26T18:00", ""),
                hire("2026-11-27T18:00", "2026-11-26T22:00")]
        got = summarise(self.period, rows)
        self.assertEqual(got["calendar_day"], {"eligible": 5, "same": 3})
        self.assertEqual(got["shift"], {"eligible": 4, "same": 2})
        self.assertEqual((got["first_issue_date"], got["last_issue_date"]), ("2026-11-25", "2026-11-26"))
        self.assertEqual(got["by_issue_date"][0]["shift"], {"eligible": 2, "same": 1})

    def test_rankable_evidence_uses_exact_night_boundary_and_verified_due_dates(self):
        rows = [hire("2026-11-25T18:00", "2026-11-26T05:59:59", due="2026-11-26"),
                hire("2026-11-25T18:00", "2026-11-26T06:00", due="2026-11-25"),
                hire("2026-11-26", "2026-11-26", due="2026-11-24"),
                hire("2026-11-26", "2026-11-27", due=""),
                hire("2026-11-26T18:00", "", due="2026-11-26")]
        period = period_summary(dict(self.period, schedule="Test shutdown"), rows)
        self.assertEqual(period["shift"], {"same": 1, "eligible": 2})
        self.assertEqual(period["calendar_day"], {"same": 1, "eligible": 4})
        self.assertEqual(period["by_due"], {"same": 1, "eligible": 2})

    def test_shared_native_identity_with_another_name_prevents_personal_ranking(self):
        a = dict(company="A Ltd", employer="A LIMITED", hirer="Alex Green", hirer_id="100")
        b = dict(a, hirer="Pat Brown")
        facts = dict(self.period, schedule="Test shutdown", hires=[a], draws=[],
                     movements=[hire("2026-11-26T09:00", "2026-11-26T12:00", **a)], workers=[a, b])
        report = staff_report(facts, str.title)
        self.assertEqual(report["companies"][0]["current"]["shift"]["eligible"], 1)
        self.assertIsNone(report["companies"][0]["holders"][0]["current"])

    def test_contiguous_exports_are_one_window_but_gaps_and_post_pull_returns_are_excluded(self):
        day1 = {"start": "2026-11-25T05:00:00", "end": "2026-11-26T04:59:59"}
        day2 = {"start": "2026-11-26T05:00:00", "end": "2026-11-27T04:59:59"}
        day4 = {"start": "2026-11-28T05:00:00", "end": "2026-11-29T04:59:59"}
        data = dict(self.period, transaction_periods=[day4, day2, day1])
        rows = [hire("2026-11-25T22:40", "2026-11-26T05:01"),
                hire("2026-11-26T15:20", "2026-11-28T12:00"),
                hire("2026-11-28T15:20", "2026-11-28T21:00"),
                hire("2026-11-28", "2026-11-28")]
        self.assertEqual(summarise(data, rows)["shift"], {"eligible": 1, "same": 1})
        self.assertEqual(summarise(data, rows)["calendar_day"], {"eligible": 1, "same": 0})
        self.assertEqual(summarise(dict(self.period, transactions_asat=""), rows)["calendar_day"]["eligible"], 0)

    def test_staff_projection_scopes_current_holders_and_suppresses_conflicting_identity(self):
        a = dict(company="A Ltd", employer="A LIMITED", hirer="Alex - Smith", hirer_id="")
        b = dict(company="B Ltd", employer="B LIMITED", hirer="Alex Smith", hirer_id="B-1")
        person = lambda raw: raw.replace(" - ", " ").title()
        rows = [hire("2026-11-25T22:00", "2026-11-25T23:00", **dict(a, hirer="Alex Smith", hirer_id="A-1")),
                hire("2026-11-25T22:00", "2026-11-26T08:00", **b)]
        facts = dict(self.period, hires=[a], draws=[], movements=rows)
        results = holder_summaries(facts, person)
        self.assertEqual(len(results), 1)
        self.assertEqual((results[0]["holder"], results[0]["company"], results[0]["shift"]), ("Alex Smith", "A Ltd", {"eligible": 1, "same": 1}))
        self.assertNotIn("by_issue_date", results[0])
        self.assertNotIn("hirer_id", results[0])
        facts["draws"] = [dict(a, hirer_id="A-2")]
        self.assertEqual(holder_summaries(facts, person), [])
