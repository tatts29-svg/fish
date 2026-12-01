import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mmg_overview_evidence import build


def movement(key, name, holder, company, issued, returned):
    day, _, at = issued.partition("T")
    end_day, _, end_at = returned.partition("T")
    return dict(event_key=key, item="ASSET-" + key, name=name, company=company, employer=company,
                hirer=holder, hirer_id="id:" + holder, start=day, start_time=at,
                end=end_day, end_time=end_at)


class OverviewEvidence(unittest.TestCase):
    def setUp(self):
        self.moves = [movement("m1", "Pump", "Ada Reed", "First Co", "2026-07-01T23:55", "2026-07-02T00:10"),
                      movement("m2", "Fan", "Ada Reed", "First Co", "2026-07-02T09:00", "2026-07-02T10:20"),
                      movement("m3", "Fan", "Lee Field", "Other Co", "2026-07-02T12:00", "2026-07-02T13:00"),
                      movement("m4", "Fan", "Lee Field", "Other Co", "2026-07-03T07:00", ""),
                      movement("m5", "Pump", "Store Account", "Other Co", "2026-07-03T07:30", "2026-07-03T22:00"),
                      movement("m6", "Drill", "Lee Field", "Other Co", "2026-06-30T06:30", "2026-07-01T06:30")]
        self.facts = dict(schema=1, project="MMG Dugald River Mine", schedule="Example schedule",
                          shift_opening_date="2026-07-01", transactions_asat="2026-07-03T12:00",
                          asat="2026-07-03T12:00", period_start="2026-06-30T00:00:00",
                          period_end="2026-07-04T04:59:59", draws=[], movements=self.moves,
                          hires=[dict(self.moves[3], date="2026-07-03", time="07:00")])

    def test_returned_companies_and_role_scoped_workers(self):
        client = build(self.facts, str.title)
        staff = build(self.facts, str.title, all_workers=True)
        self.assertEqual(client["companies"], [{"company": "First Co", "same": 1, "eligible": 2},
                                               {"company": "Other Co", "same": 1, "eligible": 1}])
        self.assertEqual(staff["companies"], client["companies"])
        self.assertEqual(client["returns_from"], "2026-07-01T00:00:00")
        self.assertEqual(client["returns_through"], "2026-07-03T12:00:59")
        self.assertEqual(client["worker_scope"], "current_holders")
        self.assertEqual(staff["worker_scope"], "all_workers")
        self.assertEqual(client["workers"], [dict(company="Other Co", name="Lee Field", active_days=3)])
        self.assertEqual(staff["workers"], [dict(company="First Co", name="Ada Reed", active_days=2),
                                            *client["workers"]])
        for private in ("event_key", "hirer_id", "id:Lee", "ASSET-m4", "Store Account"):
            self.assertNotIn(private, json.dumps(staff))

    def test_ranked_issues_use_reconciled_units_and_only_covered_issue_dates(self):
        self.facts["shift_movement_archive"] = dict(
            version=1, schedule=self.facts["schedule"], as_at="2026-07-03T12:00:00",
            windows=[["2026-06-30T00:00:00", "2026-07-03T12:00:01"]],
            rentals={"m1": ["2026-07-01T23:55:00", "2026-07-02T00:10:00", 1],
                     "m2": ["2026-07-02T09:00:00", "2026-07-02T10:20:00", 1],
                     "m4": ["2026-07-03T07:00:00", "", 2], "m6": ["2026-06-30T06:30:00", "", 1]})
        result = build(self.facts, str.title)
        self.assertEqual(result["tools"], [{"name": "Fan", "count": 3}, {"name": "Pump", "count": 1}])
        self.assertEqual(result["tools_through"], "2026-07-03T12:00:00")
        del self.moves[0]
        self.assertNotIn("tools", build(self.facts, str.title))

class StoreVisitors(unittest.TestCase):
    def setUp(self):
        self.facts = dict(schedule="Example", shift_opening_date="2026-07-01", shift_closing_date="2026-07-03",
                          period_start="2026-06-28T00:00:00", period_end="2026-07-10T23:59:59",
                          transactions_asat="2026-07-09T12:00", asat="2026-07-09T12:00",
                          sales_asat="2026-07-09T12:00", movements=[], hires=[], draws=[], workers=[])

    def visit(self, person, company, day, *, native="", clock="10:00"):
        return dict(hirer=person, employer=company, company=company, hirer_id=native, date=day,
                    time=clock, quantity=1, returned=0, return_date="", return_time="")

    def count(self, manager=False):
        return build(self.facts, str.title, all_workers=manager)["distinct_store_users"]

    def test_one_worker_across_repeats_companies_sources_and_both_roles(self):
        move = movement("loan", "Pump", "Ada Reed", "First Co", "2026-07-01T09:00", "2026-07-01T10:00")
        move["hirer_id"] = "native-one"
        self.facts["movements"] = [move]
        self.facts["draws"] = [self.visit("Ada - Reed", "Next Co", "2026-07-02", native="native-one"),
                               self.visit("Ada Reed", "First Co", "2026-07-01"),
                               self.visit("Lea Todd", "Third Co", "2026-07-03", clock="")]
        self.facts["workers"] = [self.visit("Roster Only", "Next Co", "2026-07-02")]
        self.assertEqual(self.count(), 2)
        self.assertEqual(self.count(True), 2)
        self.assertEqual(build(self.facts, str.title)["workers"], [])

    def test_ambiguous_or_placeholder_names_do_not_add_people(self):
        self.facts["draws"] = [
            self.visit("Lee Field", "Alpha", "2026-07-02"),
            self.visit("Lee Field", "Bravo", "2026-07-02"),
            self.visit("Mona West", "Alpha", "2026-07-02", native="reused"),
            self.visit("Nell East", "Bravo", "2026-07-02", native="reused"),
            self.visit("Jay Fox", "First Co", "2026-07-02", native="duplicate-one"),
            self.visit("Jay Fox", "First Co", "2026-07-02", native="duplicate-two"),
            self.visit("Store Account", "Neutral Co", "2026-07-02"),
            self.visit("Anonymous", "Neutral Co", "2026-07-02"),
            self.visit("Anonymised Worker 201", "Neutral Co", "2026-07-02"),
            self.visit("Neutral Co", "Neutral Co", "2026-07-02"),
            self.visit("Neutral Co Free Issue", "Neutral Co", "2026-07-02"),
        ]
        self.assertIsNone(self.count())
        self.facts["draws"].append(self.visit("Kim Banks", "Neutral Co", "2026-07-02"))
        self.assertEqual(self.count(), 1)

    def test_date_only_is_valid_on_elapsed_in_scope_days(self):
        self.facts["sales_asat"] = "2026-07-03T12:00"
        self.facts["draws"] = [self.visit("Able Reed", "First", "2026-07-02", clock=""),
                               self.visit("Bea Hill", "First", "2026-07-03", clock=""),
                               self.visit("Cat Hoy", "First", "2026-07-03", clock="13:00"),
                               self.visit("Dan Ivy", "First", "2026-06-30"),
                               self.visit("Eve Doe", "First", "2026-07-04")]
        # A different source was pulled later than both the operation and the sales export.
        self.facts["movements"] = [movement("early", "Fan", "Zee May", "First",
                                             "2026-06-30T10:00", "2026-07-01T03:00"),
                                   movement("late", "Fan", "Ivo Hay", "First",
                                            "2026-07-04T10:00", "2026-07-04T13:00")]
        self.assertEqual(self.count(), 2)

    def test_no_activity_requires_store_wide_measurement_to_publish_zero(self):
        self.assertIsNone(self.count())
        span = [["2026-07-01T00:00:00", "2026-07-04T00:00:00"]]
        ledger = dict(version=1, schedule=self.facts["schedule"], as_at="2026-07-09T12:00:00",
                      windows=span, consumable_windows=span, rentals={}, consumable_lines={},
                      excluded=0, consumable_excluded=0, consumable_partial_source=False)
        self.facts["shift_movement_archive"] = ledger
        self.assertEqual(self.count(), 0)
        self.assertEqual(self.count(True), 0)
        ledger["consumable_windows"] = []
        self.assertIsNone(self.count())

    def test_native_namesakes_remain_separate_when_distinctly_identified(self):
        self.facts["draws"] = [self.visit("Lee Field", "Alpha", "2026-07-02", native="id-a"),
                               self.visit("Lee Field", "Bravo", "2026-07-02", native="id-b")]
        self.assertEqual(self.count(), 2)
