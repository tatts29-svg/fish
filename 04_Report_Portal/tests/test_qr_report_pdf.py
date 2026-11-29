"""Scoped PDF generation must preserve item detail across A4 page breaks."""
import re
import sys
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from reportlab import rl_config

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from qr_report_pdf import render_pdf


def row(index):
    return {"item": f"ITEM-{index:04}", "date": "2026-11-26", "time": "08:45"}


def projection(count):
    return {"kind": "company", "name": "Creek & Valley", "company": "Creek & Valley",
            "asat": "2026-11-28T05:39", "hire_count": count,
            "hires": [{"name": "Impact socket", "count": count, "items": [row(i) for i in range(count)]}] if count else []}


class ScopedPdfTests(unittest.TestCase):
    def test_worker_shift_label_is_consistent_across_record_sources(self):
        from qr_report_pdf import worker_shift_label
        for source in ('roster', 'pattern', 'last_issue'):
            for shift in ('day', 'night'):
                with self.subTest(source=source, shift=shift):
                    self.assertEqual(worker_shift_label(dict(source=source, shift=shift)), shift.title() + ' shift')
        self.assertEqual(worker_shift_label(dict(source='unconfirmed', shift=None)), 'Shift unconfirmed')

    def test_both_qr_reports_and_pdfs_share_stock_palette(self):
        from qr_palette import PRINT_INKS, STOCK_PALETTE_CSS
        from qr_report_pdf import ISSUED, PEAK, RETURNED
        from qr_views import page

        for scope in ("company", "personal"):
            self.assertIn(STOCK_PALETTE_CSS, page(scope))
        for role, ink in (("peak", PEAK), ("issued", ISSUED), ("returned", RETURNED)):
            self.assertEqual(ink.hexval()[2:].lower(), PRINT_INKS[role][1:].lower())

    def test_earned_stars_use_coates_orange_including_half_stars(self):
        from io import BytesIO
        from reportlab.pdfgen.canvas import Canvas
        from qr_report_pdf import ReturnStars

        for score, filled, clips in ((None, 0, 0), (1, 1, 0), (2.5, 3, 1), (5, 5, 0)):
            with self.subTest(score=score):
                canvas = Canvas(BytesIO(), pageCompression=0)
                ReturnStars(score, "Same-shift returns", "Rating", "Helvetica").drawOn(canvas, 0, 0)
                stream = canvas.getCurrentPageContent()
                self.assertEqual(stream.count(" l h\nS\n"), 5)
                # ReportLab's RGB command for the brand swatch, #F26222.
                self.assertEqual(stream.count(".94902 .384314 .133333 rg"), filled)
                self.assertEqual(len(re.findall(r"re W\*? n", stream)), clips)

    def output(self, report, *, returns_only=False):
        # Built-in PDF fonts keep these fixture text streams readable without adding a PDF parser dependency.
        with patch.object(rl_config, "pageCompression", 0):
            pdf = render_pdf(report, returns_only=returns_only)
        self.assertTrue(pdf.startswith(b"%PDF-"))
        self.assertRegex(pdf, rb"/MediaBox\s*\[\s*0\s+0\s+595\.27\d*\s+841\.88\d*\s*\]")
        return pdf

    def test_small_return_sample_is_explained_after_the_current_assets(self):
        report = projection(2)
        report.update(coverage={"period_start": "2026-11-24", "period_end": "2026-11-28"},
                      return_rating={"rating_eligible": 2, "same_shift": 2, "eligible": 2, "same_day": 1,
                                     "due_dates_available": False, "due_assessed": 0, "returned_by_due": 0})
        pdf = self.output(report)
        self.assertIn(b"2 assets still out", pdf)
        self.assertLess(pdf.index(b"ITEM-0001"), pdf.index(b"Both completed hires came back"))
        self.assertIn(b"SiteIQ recorded no due dates", pdf)
        self.assertNotIn(b"100%", pdf)

    def test_company_only_allowlisted_fields_are_exported(self):
        r = projection(2)
        r["another_company"] = "PRIVATE OTHER COMPANY"
        r["hires"][0]["items"][0]["hirer"] = "PRIVATE WORKER"
        r["hires"][0]["items"][0]["holder"] = "Scoped Holder"
        pdf = self.output(r)
        for field in [b"Company on-hire report", b"Creek & Valley", b"Impact socket", b"ITEM-0000", b"ITEM-0001",
                      b"Scoped Holder", b"Unconfirmed", b"26 Nov 2026", b"08:45", b"28 Nov 2026 05:39 AEST", b"Page 1", b"Designed by Andrew Fisher"]:
            self.assertIn(field, pdf)
        self.assertNotIn(b"PRIVATE", pdf)
        self.assertNotIn(b"Return activity", pdf)
        self.assertIn(b"Company holding these assets: Creek & Valley", pdf)
        self.assertIn(b"ask your crew to return unneeded gear", pdf)
        self.assertIn(b"a correction or a fresh copy", pdf)

    def test_completed_return_timing_and_issue_dates_appear_in_shared_report(self):
        report = projection(1)
        report["return_patterns"] = {
            "as_at": "2026-11-28T05:39",
            "shift": {"same": 2, "eligible": 3}, "calendar_day": {"same": 3, "eligible": 4},
            "by_issue_date": [
                {"date": "2026-11-24", "shift": {"same": 0, "eligible": 0}, "calendar_day": {"same": 1, "eligible": 1}},
                {"date": "2026-11-25", "shift": {"same": 2, "eligible": 3}, "calendar_day": {"same": 2, "eligible": 3}},
            ],
        }
        report["shift_comparison"] = {"current": {"same": 2, "eligible": 3},
                                      "earlier": {"same": 10, "eligible": 12}, "shutdowns": 2}
        pdf = self.output(report)
        for value in (b"When the crew returned gear", b"2 of 3", b"3 of 4", b"1 of 1", b"24 Nov 2026", b"Unavailable",
                      b"Crew same-shift returns across shutdowns", b"2 earlier shutdowns", b"10 of 12", b"83.3%"):
            self.assertIn(value, pdf)
        self.assertNotIn(b"0 of 0", pdf)

    def test_partial_issue_details_and_latest_rental_snapshot(self):
        r = projection(2)
        r["coverage"] = {"rental_asat": "2026-11-28T07:51"}
        r["hires"][0]["items"] = [{"item": "ASSET-123", "date": "", "time": "05:07"},
                                  {"item": "", "date": "2026-11-27", "time": ""}]
        pdf = self.output(r)
        for part in (b"28 Nov 2026 07:51 AEST", b"ASSET-123", b"Date not recorded", b"05:07",
                     b"Asset ID not recorded", b"27 Nov 2026", b"Time not"):
            self.assertIn(part, pdf)
        self.assertNotIn(b"05:39 AEST", pdf)

    def test_empty_current_hires_have_a_dated_report(self):
        pdf = self.output(projection(0))
        self.assertIn(b"No equipment is currently on hire", pdf)
        self.assertIn(b"28 Nov 2026 05:39 AEST", pdf)
        self.assertNotIn(b"ITEM-0000", pdf)

    def test_assigned_number_is_printed_only_on_the_full_personal_report(self):
        r = {**projection(0), "kind": "person", "assigned_number": "00123-0456",
             "consumable_summary": {}, "consumables": [], "activity": [], "history": []}
        self.assertIn(b"Badge no. 00123-0456", self.output(r))
        for restricted in (dict(r, kind="company"), dict(r, holdings_only=True, return_groups=[])):
            self.assertNotIn(b"00123-0456", self.output(restricted))
        verified = dict(r, holdings_only=True, include_assigned_number=True, return_groups=[])
        self.assertIn(b"Badge no. 00123-0456", self.output(verified))
        self.assertNotIn(b"00123-0456", self.output(dict(verified, kind="company")))

    def test_final_shift_deadline_in_worker_crew_and_return_list_documents(self):
        policy = dict(day_shift_date="2026-11-30", night_shift_date="2026-11-30",
                      night_finish_date="2026-12-01", day_store_finish="18:00", night_store_finish="06:00",
                      timezone="AEST", snapshot_stage="before_final_shifts", late_return_collection_date="2026-12-01")
        with patch.object(rl_config, "pageCompression", 0):
            for kind, list_only in (("company", True), ("company", False), ("person", False)):
                with self.subTest(kind=kind, list_only=list_only):
                    r = {**projection(0), "kind": kind, "return_groups": [], "return_instruction": policy,
                         "consumable_summary": {}, "consumables": [], "activity": [], "history": []}
                    doc = render_pdf(r, returns_only=list_only).replace(b") Tj T* (", b" ")
                    for text in (b"final shift", b"leave site", b"Monday 30 Nov", b"Tuesday 1 Dec",
                                 b"company must check", b"night shift ends", b"collect late returns", b"shift deadlines still apply",
                                 b"18:00", b"06:00", b"rental snapshot shows no outstanding gear"):
                        self.assertIn(text, doc)
                    r["return_instruction"] = {k: v for k, v in policy.items() if k != "late_return_collection_date"}
                    self.assertNotIn(b"demobilising", render_pdf(r, returns_only=list_only))
                    r["return_instruction"] = dict(policy, late_return_collection_date="2026-12-02")
                    self.assertNotIn(b"demobilising", render_pdf(r, returns_only=list_only))
                    r["return_instruction"] = None
                    self.assertNotIn(b"Final shift returns", render_pdf(r, returns_only=list_only))

    def test_final_shift_notice_belongs_to_the_report_not_the_individual_items(self):
        plan = dict(day_shift_date="2026-11-30", night_shift_date="2026-11-30",
                    night_finish_date="2026-12-01", day_store_finish="18:00", night_store_finish="06:00",
                    timezone="AEST", late_return_collection_date="2026-12-01", snapshot_stage="before_final_shifts")
        stock = projection(6)
        rows = stock["hires"][0]["items"]
        for item, (day, clock) in zip(rows, (
            ("2026-11-30", "05:29"), ("2026-11-30", "05:30"), ("2026-11-30", ""),
            ("2026-11-29", ""), ("2026-11-29", "garbled"), ("2026-12-02", "01:10")
        )):
            item.update(date=day, time=clock)
        stock.update(asat="2026-11-30T05:39", return_instruction=plan, activity=[], history=[],
                     consumables=[], consumable_summary={}, return_groups=[
                         dict(holder="Worker", items=[dict(name="Impact socket", **v) for v in rows])])
        now = datetime.fromisoformat("2026-11-30T09:00+10:00")
        with patch.object(rl_config, "pageCompression", 0):
            for kind, list_only, holdings in (("person", False, False), ("company", False, False),
                                              ("company", True, False), ("person", False, True)):
                with self.subTest(kind=kind, list_only=list_only, holdings=holdings):
                    pdf = render_pdf(dict(stock, kind=kind, holdings_only=holdings), returns_only=list_only, now=now)
                    pdf = pdf.replace(b") Tj T* (", b" ")
                    self.assertIn(b"30 Nov 2026 05:39 AEST", pdf)
                    self.assertIn(b"The rental list predates this shift", pdf)
                    for label in (b"final shift", b"18:00", b"06:00"):
                        self.assertIn(label, pdf)
                    for removed in (b"Issued before the final shifts", b"final-shift pickup window", rb"\206"):
                        self.assertNotIn(removed, pdf)
                    for item in rows:
                        self.assertIn(item["item"].encode(), pdf)

    def test_print_snapshot_freshness_at_shift_boundaries(self):
        from qr_report_pdf import _snapshot_predates_shift
        plan = dict(day_shift_date="2026-11-30", night_shift_date="2026-11-30",
                    night_finish_date="2026-12-01", day_store_finish="18:00", night_store_finish="06:00",
                    timezone="AEST", late_return_collection_date="2026-12-01")
        def stale(stamp, pull="2026-11-30T05:20+10:00", policy=plan):
            return _snapshot_predates_shift(policy, pull, datetime.fromisoformat(stamp))
        self.assertFalse(stale("2026-11-30T05:59:59+10:00"))
        self.assertTrue(stale("2026-11-30T06:00+10:00"))
        self.assertFalse(stale("2026-11-30T17:59+10:00", "2026-11-30T06:30"))
        self.assertTrue(stale("2026-11-30T18:00+10:00", "2026-11-30T06:30"))
        self.assertTrue(stale("2026-12-01T05:59:59+10:00"))
        self.assertTrue(stale("2026-12-01T06:00+10:00"))
        self.assertFalse(stale("2026-12-01T06:00+10:00", policy={**plan, "late_return_collection_date":None}))
        self.assertFalse(stale("2026-12-02T00:00+10:00"))
        self.assertFalse(stale("2026-11-30T06:00+10:00", "2026-11-30T06:01"))
        self.assertFalse(stale("2026-11-30T06:00+10:00", "2026-11-30"))
        self.assertFalse(stale("2026-11-30T08:00+10:00", policy={**plan, "day_store_finish":"16:00"}))

    def test_company_return_sheet_scopes_to_groups_and_handles_missing_date(self):
        r = projection(2)
        r['return_groups'] = [dict(holder="First holder", items=[
            dict(name="Cordless drill", item="DR-209", date="2026-11-27", time="06:40")]),
            dict(holder=None, items=[dict(name="Charger", item="CH-101", date="", time="")])]
        r['work_notes'] = [dict(title="Separate company milestone", date="2026-11-26", description="Other scope")]
        with patch.object(rl_config, "pageCompression", 0):
            data = render_pdf(r, returns_only=True).replace(b") Tj T* (", b" ")
            for value in (b"END-OF-SHIFT RETURN LIST", b"First holder", b"DR-209", b"CH-101", b"06:40",
                          b"Individual holder unconfirmed", b"Issue date unavailable"):
                self.assertIn(value, data)
            for value in (b"Separate company milestone", b"Record coverage", b"ITEM-0000", b"Same-day"):
                self.assertNotIn(value, data)
            r.update(asat="", coverage={}, return_groups=[])
            self.assertIn(b"needs a dated rental stock export", render_pdf(r, returns_only=True))
            with self.assertRaises(ValueError):
                render_pdf({**r,"kind":"person"}, returns_only=True)

    def test_compact_company_print_repeats_column_headings_and_includes_each_of_29_assets(self):
        report = projection(29)
        report.update(holdings_only=True, return_rating={"score":4, "rating_eligible":5, "same_shift":4},
                      coverage={"period_start":"2026-11-24", "period_end":"2026-11-28"},
                      story=[{"private":"PRIVATE HISTORY"}])
        report["return_groups"] = [dict(holder=f"Example Worker {index:02d}", items=[dict(
            name="Battery - Cordless - 18V - 8Ah - Milwaukee", date="2026-11-26", time="11:29",
            hire_age_label="2 days", item=f"ZINI-PRIVATE-{index}", mmg_owned=True, mmg_barcode=f"SD-123/{index:03d}"
        )]) for index in range(29)]
        pdf = self.output(report)
        pages = len(re.findall(rb"/Type /Page\b", pdf))
        self.assertLessEqual(pages, 2)
        self.assertEqual(pdf.count(b"(ISSUED "), pages)
        self.assertIn(b"29 assets still to return", pdf)
        self.assertEqual(pdf.count(b"* Held over 24 hours at this snapshot."), 1)
        self.assertEqual(pdf.count(b"11:29*)"), 29)
        for index in range(29):
            self.assertEqual(pdf.count(f"(Example Worker {index:02d})".encode()), 1)
            self.assertEqual(pdf.count(f"(SD-123/{index:03d})".encode()), 1)
        for excluded in (b"PRIVATE HISTORY", b"ZINI-PRIVATE", b"SAME-SHIFT RETURN RATING"):
            self.assertNotIn(excluded, pdf)
        for group in report["return_groups"]:
            group.update(store_frequency={"active_days":3, "mean_gap_days":2},
                         shift_evidence={"source":"last_issue","shift":"night"})
        with_frequency = self.output(report)
        self.assertLessEqual(len(re.findall(rb"/Type /Page\b", with_frequency)), 2)
        self.assertEqual(with_frequency.count(b"(3 operating days)"), 29)
        self.assertEqual(with_frequency.count(b"(Avg gap 2 days)"), 29)
        for index in range(29):
            self.assertEqual(with_frequency.count(f"(SD-123/{index:03d})".encode()), 1)

    def test_store_frequency_on_worker_and_company_pdf_variants(self):
        report = projection(2)
        stats = dict(active_days=3, mean_gap_days=2.5, last_at="2026-11-28T02:55")
        items = [dict(name="Driver", **v) for v in report["hires"][0]["items"]]
        report.update(return_groups=[dict(holder="Pat Crew", store_frequency=stats, items=items)],
                      activity=[], consumables=[], consumable_summary={}, history=[])
        for kind, compact, returns in (("person",False,False), ("person",True,False), ("company",False,False),
                                       ("company",True,False), ("company",False,True)):
            with self.subTest(kind=kind, compact=compact, returns=returns):
                pdf = self.output(dict(report, kind=kind, holdings_only=compact, store_frequency=stats),
                                  returns_only=returns).replace(b") Tj T* (", b" ")
                self.assertEqual(pdf.count(b"Store use on 3 operating days"), 1)
                self.assertIn(b"2.5 days apart on average", pdf)
        report["return_groups"] = [dict(holder="Pat Crew", items=items, store_frequency={"active_days":1}),
                                   dict(holder=None, items=[], store_frequency=stats)]
        compact = self.output(dict(report, holdings_only=True))
        self.assertIn(b"(1 operating day)", compact)
        self.assertNotIn(b"Avg gap", compact)
        self.assertNotIn(b"3 operating days", compact)
        for value in (None, {}, {"active_days":0}, {"active_days":True}):
            self.assertNotIn(b"Store use on ", self.output(dict(report, kind="person", holdings_only=True,
                                                               store_frequency=value)))

    def test_onhire_print_marks_only_the_eligible_assets(self):
        for kind in ("person", "company"):
            with self.subTest(kind=kind):
                report = projection(2)
                items = [dict(name="Drill", item="SD-101", date="2026-11-27", time="05:39"),
                         dict(name="Battery", item="SD-102", date="", time="")]
                report.update(kind=kind, holdings_only=True, return_groups=[dict(holder="Crew member", items=items)])
                pdf = self.output(report)
                self.assertNotIn(b"* Held over 24 hours", pdf)
                items[0]["held_over_24h"] = True  # Report's full source clock resolves this boundary minute.
                pdf = self.output(report)
                self.assertIn(b"* Held over 24 hours", pdf)
                self.assertIn(b"05:39*)", pdf)
                self.assertNotIn(b"Issue date unavailable*", pdf)

    def test_time_on_hire_follows_each_asset_in_all_three_a4_outputs(self):
        for kind, list_only in (("company", True), ("company", False), ("person", False)):
            with self.subTest(kind=kind, list_only=list_only):
                report = projection(3)
                report.update(kind=kind, activity=[], history=[], consumables=[], consumable_summary={})
                current = report["hires"][0]["items"]
                for item, label in zip(current, ("Under 1 day", "3 days", None)):
                    item["hire_age_label"] = label
                report["return_groups"] = [dict(holder="Example", items=[
                    dict(name="Impact socket", **item) for item in current])]
                with patch.object(rl_config, "pageCompression", 0):
                    pdf = render_pdf(report, returns_only=list_only)
                for i, label in enumerate((b"Under 1 day", b"3 days", b"unavailable")):
                    section = pdf.split(current[i]["item"].encode(), 1)[1]
                    if i + 1 < len(current):
                        section = section.split(current[i + 1]["item"].encode(), 1)[0]
                    self.assertIn(label, section)

    def test_worker_company_and_return_pdf_identify_mmg_tools_by_the_physical_marking(self):
        for kind, list_only in (("person", False), ("company", False), ("company", True)):
            with self.subTest(kind=kind, list_only=list_only):
                report = projection(1)
                report.update(kind=kind, activity=[], history=[], consumables=[], consumable_summary={})
                asset = report["hires"][0]["items"][0]
                asset.update(item="ZINI-QA-901", mmg_owned=True)
                for physical_code, expected in (("QA8801/092", b"QA8801/092"), ("", b"Not recorded")):
                    with self.subTest(physical_code=physical_code):
                        asset["mmg_barcode"] = physical_code
                        report["return_groups"] = [dict(holder="Example", items=[dict(name="Radio", **asset)])]
                        with patch.object(rl_config, "pageCompression", 0):
                            pdf = render_pdf(report, returns_only=list_only)
                        self.assertEqual(pdf.count(b"Match the MMG asset reference"), int(bool(physical_code)))
                        label = pdf.index(b"(MMG asset reference)")
                        value = pdf.index(expected, label)
                        self.assertLess(label, value)
                        self.assertNotIn(b"SiteIQ item", pdf)
                        self.assertNotIn(b"ZINI-QA-901", pdf)

    def test_multipage_repeats_header_and_contains_every_asset(self):
        pdf = self.output(projection(155))
        page_count = len(re.findall(rb"/Type /Page\b", pdf))
        self.assertGreater(page_count, 2)
        self.assertEqual(pdf.count(b"Date hired".upper()), page_count)
        self.assertEqual(pdf.count(b"Designed by Andrew Fisher"), page_count)
        self.assertEqual(pdf.count(b"SiteIQ pull 28 Nov 2026 05:39 AEST"), page_count)
        for i in range(155):
            self.assertEqual(pdf.count(row(i)["item"].encode()), 1)

    def test_personal_profile_has_own_activity_and_no_missing_score_fabrication(self):
        r = projection(1)
        r.update(kind="person", name="Pat Example", activity=[{"date": "2026-11-26", "issued": 1, "returned": 1, "consumable_units": 3}],
                 consumables=[{"name": "Disposable gloves", "quantity": 3}],
                 consumable_summary={"units": 3, "active_days": 1, "units_per_draw_day": 3},
                 returns={"issues": 1, "returned": 1, "same_day": 1, "eligible": 1, "score": None,
                          "rating_eligible": 1, "same_shift": 1, "method": "Same-shift formula.", "due_dates_available": False},
                 coverage={"period_start": "2026-11-20", "period_end": "2026-11-28",
                           "transaction_periods": [{"start": "2026-11-20", "end": "2026-11-22"},
                                                   {"start": "2026-11-26", "end": "2026-11-28"}]},
                 history=[], unselected_people=["DO NOT EXPORT"],
                 work_notes=[{"date":"2026-11-25","title":"PRIVATE COMPANY NOTE","description":"PRIVATE"}])
        r["hires"][0]["items"][0]["holder"] = "DO NOT EXPORT"
        pdf = self.output(r)
        for part in [b"Pat Example", b"Creek & Valley", b"Disposable gloves", b"3 units per draw day",
                     b"Same-shift rating pending", b"SiteIQ recorded no due dates", b"Daily activity"]:
            self.assertIn(part, pdf)
        self.assertNotIn(b"DO NOT EXPORT", pdf)
        self.assertNotIn(b"PRIVATE COMPANY NOTE", pdf)
        self.assertIn(b"1 asset still out", pdf)
        for section in (b"Record coverage", b"Daily activity", b"Return activity", b"Consumables drawn"):
            self.assertLess(pdf.index(b"ITEM-0000"), pdf.index(section))
        period = dict(current=True, schedule="Current verified shutdown", first_date="2026-11-26",
                      last_date="2026-11-26", activity_days=1, issues=1, returned=1, consumable_units=3,
                      consumable_returns=0, activity=r["activity"], equipment=[], consumables=[], coverage={})
        story_pdf = self.output(dict(r, story=[period]))
        self.assertLess(story_pdf.index(b"ITEM-0000"), story_pdf.index(b"This shutdown"))
        zero = self.output(dict(r, hires=[], hire_count=0, story=[period]))
        self.assertLess(zero.index(b"You have no equipment currently on hire"), zero.index(b"This shutdown"))

        self.assertNotIn(b"/ 5", pdf)
        self.assertIn(b"06:00 to 18:00 AEST", pdf)
        self.assertIn(b"Night shift", pdf)
        self.assertIn(b"Before you leave site", pdf)
        self.assertIn(b"1 of 5 eligible completed", pdf)
        self.assertNotIn(b"SAME-SHIFT RETURN RATING", pdf)
        qualifying = dict(r, returns={**r["returns"], "score": 3.5, "rating_eligible": 8, "same_shift": 5, "eligible": 10, "same_day": 1})
        rated = self.output(qualifying)
        self.assertIn(b"SAME-SHIFT RETURN RATING", rated)
        self.assertIn(b"3.5 / 5", rated)
        self.assertRegex(rated, rb"re W\*? n")  # clip a genuine half-filled vector star
        self.assertLess(rated.index(b"SAME-SHIFT RETURN RATING"), rated.index(b"ITEM-0000"))
        self.assertIn(b"20 Nov 2026 to 22 Nov 2026", pdf)
        self.assertIn(b"26 Nov 2026 to 28 Nov 2026", pdf)
        self.assertNotIn(b"20 Nov 2026 to 28 Nov 2026", pdf)
        r["consumable_summary"]["benchmark"] = dict(status="high", own_units=35, reference_users=15,
            threshold_units=21, period_start="2026-11-22", period_end="2026-11-28", method="Positive dated draws only.",
            internal_borrower="PRIVATE BORROWER")
        high_pdf = self.output(r)
        for word in (b"High-volume", b"35", b"Positive dated draws only."):
            self.assertIn(word, high_pdf)
        self.assertNotIn(b"PRIVATE BORROWER", high_pdf)
        self.assertNotIn(b"15 other recorded borrowers", high_pdf)
        r["consumable_summary"]["benchmark"]["status"] = "insufficient"
        insufficient = self.output(r)
        self.assertIn(b"Insufficient comparison data", insufficient)
        self.assertNotIn(b"15 other recorded borrowers", insufficient)

    def test_attributed_notes_and_shutdown_story_use_only_the_selected_company(self):
        r = projection(2)
        day = {"date": "2026-11-26", "issued": 3, "returned": 2, "consumable_units": 4, "consumable_returns": 0}
        current = dict(schedule="MMG Shutdown Novermber26-December26", current=True, first_date=day["date"],
                       last_date=day["date"], activity_days=1, issues=3, returned=2, consumable_units=4,
                       consumable_returns=0, activity=[day], equipment=[dict(name="Rigging shackle", issued=3, returned=2)],
                       consumables=[dict(name="Group gloves", quantity=4, returned=0)], coverage={},
                       worker_names=["PRIVATE FIELD"])
        r["story"] = [current, dict(current, schedule="Earlier verified shutdown", current=False)]
        r["work_notes"] = [dict(date="2026-11-26", title="Compressor service", description="Changed inlet filter.",
                                private_internal_field="PRIVATE COMMENT")]
        pdf = self.output(r)
        for field in [b"This shutdown", b"Daily tool movements", b"Group gloves", b"Rigging shackle",
                      b"Earlier verified shutdown", b"Company work notes", b"Work descriptions supplied by the company",
                      b"Compressor service", b"Changed inlet filter"]:
            self.assertIn(field, pdf)
        self.assertNotIn(b"PRIVATE", pdf)
        self.assertLess(pdf.index(b"ITEM-0001"), pdf.index(b"This shutdown"))
        self.assertLess(pdf.index(b"ITEM-0001"), pdf.index(b"Company work notes"))
        self.assertEqual(pdf.count(b"ITEM-0001"), 1)

    def test_missing_history_sources_are_distinct_from_a_measured_zero(self):
        r = projection(0)
        r.update(kind="person", name="Pat Example", coverage={}, activity=[], consumables=[],
                 consumable_summary={"units": 0, "returned_units": 0, "active_days": 0},
                 returns={"issues": 0, "returned": 0, "eligible": 0, "same_day": 0, "score": None},
                 history=[])
        period = dict(schedule="Past shutdown", current=False, activity_days=0, hire_count=0, issues=0, returned=0,
                      consumable_units=0, consumable_returns=0, activity=[], equipment=[], consumables=[], coverage={})
        r["story"] = [period]
        pdf = self.output(r)
        for part in (b"Previous shutdown activity", b"Dated activity records are unavailable",
                     b"Issue and return totals are unavailable", b"Consumable totals are unavailable",
                     b"Unavailable"):
            self.assertIn(part, pdf)
        for false_zero in (b"0 issued", b"0 of 5 eligible", b"0 assets were on hire at the saved"):
            self.assertNotIn(false_zero, pdf)
        r["coverage"] = {"transaction_periods": [{"start":"2026-11-26","end":"2026-11-27"}],
                         "sales_asat":"2026-11-28T05:39"}
        measured = self.output(r)
        self.assertIn(b"Recorded issues: 0. Recorded returns: 0.", measured)
        self.assertIn(b"Units drawn: 0.", measured)
        self.assertNotIn(b"Units returned", measured)
        self.assertNotIn(b"Consumable units returned", measured)

    def test_first_page_receipts_ratings_and_crew_handover_remain_scoped(self):
        coverage = {"period_start": "2026-10-03T06:00", "period_end": "2026-10-04T06:00",
                    "sales_asat": "2026-10-04T06:30", "rental_asat": "2026-10-04T06:29"}
        stamp = "2026-10-03T17:10:07"
        receipt = {"returned_at": stamp, "precision": "second", "count": 2,
                   "items": [{"name": "Ratchet", "item": "RET-A", "worker": "PRIVATE"}]}
        worker = dict(projection(0), name="Alex Example", kind="person", coverage=coverage,
                      handover={"latest_return": receipt}, returns={"eligible": 2, "rating_eligible": 2, "same_shift": 2, "score": None,
                      "same_day": 2, "issues": 2, "returned": 2}, activity=[], consumables=[],
                      consumable_summary={"units": 3}, history=[])
        pdf = self.output(worker)
        for fragment in (b"Same-shift rating pending", b"Both completed hires came back", b"Latest recorded return", b"2 hire records closed at",
                         b"3 Oct 2026 17:10:07 AEST", b"RET-A", b"Consumable units issued"):
            self.assertIn(fragment, pdf)
        self.assertNotIn(b"PRIVATE", pdf)
        by_date = self.output(dict(worker, handover={"latest_return": dict(receipt, precision="date")}))
        self.assertIn(b"2 hire records closed on 3 Oct 2026", by_date)
        self.assertNotIn(b"17:10:07", by_date)
        start = "2026-10-03T18:00"
        company = dict(projection(1), coverage=coverage,
                       return_rating={"score": 4, "rating_eligible": 8, "same_shift": 6, "eligible": 10, "same_day": 2, "worker": "PRIVATE"},
                       handover={"current_holders": 1, "unassigned_assets": 0, "latest_return": receipt, "oldest":
                                 {"name": "Impact socket", "item": "ITEM-0000", "issued_at": stamp,
                                  "elapsed_minutes": 768, "tied_count": 1, "holder": "Example Crew Holder"},
                                 "shift": {"name": "Night", "start": start, "end": "2026-10-04T06:00",
                                           "issued": 3, "returned": 2, "hourly": [
                                               {"start": start, "issued": 3, "returned": 2}],
                                           "peak_issue_hours": [start], "peak_return_hours": [start]}})
        crew = self.output(company)
        for fragment in (b"CREW SAME-SHIFT RETURN RATING", b"4 / 5", b"6 of 8 completed hires came back", b"Current holders",
                         b"Last fully covered shift", b"Tools issued: 3", b"Tools returned: 2",
                         b"Peak issue hour", b"Peak return hour", b"Longest-held equipment",
                         b"12h 48m held", b"Latest crew return", b"Example Crew Holder"):
            self.assertIn(fragment, crew)
        self.assertNotIn(b"PRIVATE", crew)
        self.assertNotIn(b"RET-A", crew)
        self.assertLess(crew.index(b"Date hired".upper()), crew.index(b"Last fully covered shift"))
        no_period = self.output(dict(company, coverage={}, handover={"shift": None}))
        self.assertIn(b"Building return rating", no_period)
        self.assertNotIn(b"CREW SAME-SHIFT RETURN RATING", no_period)
        self.assertNotIn(b"4 / 5", no_period)
        self.assertIn(b"Complete shift totals are unavailable", no_period)

    def test_store_activity_timing_frequency_ties_and_missing_clock_coverage(self):
        source = {"has_coverage": True, "active_days": 3, "interactions": 5, "first_at": "2026-10-02",
                  "last_at": "2026-10-04T23:40:03", "first_timed_at": "2026-10-03T08:10",
                  "last_timed_at": "2026-10-04T23:40:03", "date_only_events": 2, "undated_events": 1,
                  "unattributed_timed_events": 1, "busiest_hours": [8, 23],
                  "hourly": [{"hour": 8, "interactions": 2}, {"hour": 23, "interactions": 2}],
                  "daily": [{"private_worker": "PRIVATE COMPARISON WORKER"}]}
        subjects = [projection(1), dict(projection(0), kind="person", name="Example", returns={},
                                        consumables=[], consumable_summary={}, activity=[])]
        for subject in subjects:
            with self.subTest(kind=subject["kind"]):
                pdf = self.output(dict(subject, store_activity=source))
                for expected in (b"5 timed interactions across 3", b"Average 1.67", b"First recorded activity".upper(),
                                 b"Latest recorded activity".upper(), b"2 Oct 2026", b"3 Oct 2026 08:10 AEST",
                                 b"4 Oct 2026 23:40 AEST", b"Tied busiest hourly windows",
                                 b"08:00", b"23:00", b"00:00", b"2 timed interactions in each window",
                                 b"Date-only activity", b"Undated activity", b"Timed entries without a verified hirer"):
                    self.assertIn(expected, pdf)
                self.assertNotIn(b"PRIVATE COMPARISON WORKER", pdf)
                date_only = self.output(dict(subject, store_activity={"has_coverage": True, "active_days": 1,
                    "first_at": "2026-10-01", "last_at": "2026-10-01", "date_only_events": 2}))
                self.assertIn(b"no attributed clock times", date_only)
                self.assertNotIn(b"Average 0 per recorded", date_only)
                missing = self.output(dict(subject, store_activity={"has_coverage": False}))
                self.assertIn(b"Store activity records are unavailable", missing)
                empty = self.output(dict(subject, store_activity={"has_coverage": True, "active_days": 0}))
                self.assertIn(b"No dated store activity", empty)

    def test_generic_or_unscoped_inputs_are_rejected(self):
        for r in ({}, {"kind": "company", "name": ""}, {"kind": "inventory", "name": "full"}):
            with self.assertRaises(ValueError):
                render_pdf(r)


if __name__ == "__main__":
    unittest.main()
