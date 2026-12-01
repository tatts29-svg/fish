import sys
import unittest
from datetime import datetime
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from worker_shifts import annotate, last_issue_evidence, pickup_shift_at, unconfirmed


class WorkerShifts(unittest.TestCase):
    def setUp(self):
        self.facts = dict(asat="2026-11-29T10:00", transactions_asat="2026-11-29T09:00",
                          rental_pulled_at="2026-11-29T10:00:00", shift_opening_date="2026-11-20",
                          transaction_periods=[dict(start="2026-11-20T00:00:00", end="2026-11-29T09:00:00")])

    def test_site_pickup_window_boundaries_and_midnight(self):
        for clock, day, shift in [
            ("00:00:00", "28", "night"), ("05:29:59", "28", "night"),
            ("05:30:00", "29", "day"), ("17:29:59", "29", "day"),
            ("17:30:00", "29", "night"), ("23:59:59", "29", "night")]:
            self.assertEqual(pickup_shift_at(datetime.fromisoformat("2026-11-29T"+clock)), ("2026-11-"+day, shift))

    def test_many_assets_across_midnight_count_as_one_shift(self):
        hires = [dict(date="2026-11-25", time="18:12") for _ in range(12)]
        moves = [dict(start="2026-11-26", start_time="03:00:02", end="2026-11-26", end_time="05:59")]
        s = last_issue_evidence(self.facts, hires, moves)
        self.assertEqual((s['source'], s['shift'], s['issued_at'], s['shift_date'], s['sample']),
                         ('last_issue','night','2026-11-26T03:00:02','2026-11-25',1))

    def test_rolling_six_shifts_and_latest_must_support_the_pattern(self):
        hires = [dict(date=f"2026-11-{day}", time=clock) for day, clock in
                 [(20,"03:00"),(21,"08:00"),(22,"08:00"),(23,"20:00"),(24,"20:00"),(25,"20:00"),(26,"20:00"),(27,"20:00")]]
        s = last_issue_evidence(self.facts, hires, [])
        self.assertEqual((s['source'],s['sample'],s['day_shifts'],s['night_shifts'],s['shift']),('pattern',6,1,5,'night'))
        s = last_issue_evidence(self.facts, hires, [dict(start="2026-11-28", start_time="08:00", end="2026-11-28")])
        self.assertEqual((s['source'],s['day_shifts'],s['night_shifts'],s['shift']),('last_issue',1,5,'day'))

    def test_insufficient_or_uncertain_observations_have_no_pattern(self):
        hires = [dict(date=f"2026-11-{day}", time="07:00") for day in [23,24]]
        self.assertEqual(last_issue_evidence(self.facts, hires, [])['source'],'last_issue')
        s = last_issue_evidence(self.facts, hires, [dict(start="2026-11-22",start_time="05:00")])
        self.assertEqual(s['source'],'last_issue')
        self.assertEqual(last_issue_evidence(self.facts, hires, [dict(start="2026-11-22",start_time="07:12")])['source'],'pattern')
        s = last_issue_evidence(self.facts, [dict(date="2026-11-19",time="11:00"),dict(date="2026-11-28",time=""),
                                             dict(date="2026-11-29",time="10:00",issue_clock="10:00:10")],
                                [dict(start="2026-11-29",start_time="09:01",end="2026-11-29")])
        self.assertEqual(s,unconfirmed())

    def test_exact_threshold_includes_three_of_four_only_if_latest_agrees(self):
        def result(times):
            hires=[dict(date=f"2026-11-{n}", time=clock) for n, clock in enumerate(times, 20)]
            return last_issue_evidence(self.facts, hires, [])
        self.assertEqual(result(["18:00","08:00","08:00","08:00"])['source'], 'pattern')
        self.assertEqual(result(["08:00","08:00","08:00","18:00"])['source'], 'last_issue')
        self.assertEqual(result(["08:00","18:00","18:00","08:00"])['source'], 'last_issue')

    def test_ambiguous_holders_stay_unconfirmed_other_employers_remain_separate(self):
        base=dict(company="Acme",employer="ACME LTD",hirer="Alex Brown",hirer_id="A",date="2026-11-28",time="02:00")
        other=dict(base,company="Other",employer="OTHER LTD",hirer_id="C",time="08:00")
        facts=dict(self.facts,hires=[base.copy(),other],movements=[dict(base,start="2026-11-28",start_time="17:14",hirer_id="B")],draws=[])
        annotate(facts, str.title)
        self.assertEqual(facts['hires'][0]['shift_evidence'],unconfirmed())
        self.assertEqual(other['shift_evidence']['shift'],'day')
