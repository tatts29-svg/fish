import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook

PORTAL = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(PORTAL), str(PORTAL.parent / "02_Onhire_Report_Kit")]
import qr_facts
import stocktake_completions
import stocktake_return_evidence as rules
import stocktake_store as store
from upload_policy import MMG_PROJECT, MMG_SCHEDULE


class RentalReturnCompletionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.data = self.root / "job/kit/Data_SiteIQ"
        self.data.mkdir(parents=True)
        self.day = "2026-11-30"
        self.pulled = dt.datetime(2026, 11, 30, 18)
        self.reference = dict(
            requested=self.pulled, period=[dt.datetime(2026, 11, 25), self.pulled]
        )
        self.ids = [
            "stocktake",
            "duplicate",
            "date-only",
            "returned-reissued",
            "not-issued",
            "too-late",
            "earlier",
            "tomorrow",
            "bad-qty",
            "voided",
            "disputed",
            "not-rental",
            "corrected",
        ]

    def rental(self, item, transaction=None, **fields):
        return {
            "TRANSACTION_ID": transaction or item,
            "SKU/ITEM_NUMBER": item,
            "PRODUCT_CATEGORY": "Rental",
            "QUANTITY": 1,
            "TRAN_START_DATE": "29/11/2026",
            "TRAN_START_TIME": "09:30",
            "TRAN_END_DATE": "30/11/2026",
            "TRAN_END_TIME": "07:00",
            **fields,
        }

    def events(self):
        ordinary = self.rental("duplicate")
        return [
            ordinary,
            ordinary,
            self.rental("date-only", TRAN_END_TIME=""),
            self.rental("returned-reissued", "first"),
            self.rental(
                "returned-reissued", "second", TRAN_END_DATE="", TRAN_END_TIME=""
            ),
            self.rental("too-late", TRAN_END_TIME="23:00"),
            self.rental("earlier", TRAN_END_DATE="28/11/2026"),
            self.rental("tomorrow", TRAN_END_DATE="01/12/2026"),
            self.rental("bad-qty", QUANTITY=-1),
            self.rental("voided", TRANSACTION_STATUS="Cancelled"),
            self.rental("disputed"),
            self.rental("disputed", TRAN_END_TIME="01:02"),
            self.rental("not-rental", PRODUCT_CATEGORY="Consumable"),
        ]

    def archive(self, rows, ref=None, prior=None, full=True):
        observed, conflicts = {}, set()
        for row in rows:
            rules.record(observed, conflicts, row)
        return rules.archive(
            observed, conflicts, ref or self.reference, prior, full_export=full
        )

    def test_receipts_merge_and_corrections_and_missing_clock(self):
        rows = self.events()
        a = self.archive(rows)
        self.assertEqual(
            {v[0] for v in a["receipts"].values()},
            {"duplicate", "date-only", "returned-reissued"},
        )
        self.assertEqual(
            a["receipts"][qr_facts.event_key("date-only", "date-only")][-1], self.day
        )
        later = {
            "requested": dt.datetime(2026, 12, 2, 9),
            "period": [dt.datetime(2026, 12, 1), dt.datetime(2026, 12, 2, 6)],
        }
        late = self.rental("corrected", TRAN_END_TIME="23:59")
        b = self.archive([late], later, {"stocktake_return_receipts": a})
        self.assertEqual(len(b["receipts"]), 4)
        self.assertEqual(
            len(
                self.archive(
                    [self.rental("corrected", STATUS="voided")],
                    later,
                    {"stocktake_return_receipts": b},
                )["receipts"]
            ),
            3,
        )
        self.assertEqual(
            len(
                self.archive(
                    [], self.reference, {"stocktake_return_receipts": a}, full=False
                )["receipts"]
            ),
            3,
        )
        self.assertFalse(
            self.archive([], self.reference, {"stocktake_return_receipts": a})[
                "receipts"
            ]
        )

    def test_only_verified_source_can_claim_transaction_coverage(self):
        qr = self.root / "qr-report-data.json"
        workbook = self.data / "TRANSACTIONS.xlsx"
        key = qr_facts.event_key("t", "tool")
        source = self.pulled.isoformat()

        def read():
            revision = stocktake_completions._revision
            return stocktake_completions._transaction_returns(
                qr, revision(qr), workbook, revision(workbook), source
            )

        self.assertIsNone(read())
        published = dict(
            project=MMG_PROJECT,
            schedule=MMG_SCHEDULE,
            transactions_asat=source,
            stocktake_return_receipts={
                "as_at": source,
                "receipts": {key: ["tool", "", "2026-11-30"]},
            },
        )
        qr.write_text(json.dumps(published))
        self.assertEqual(read(), {"tool"})
        qr.write_text(json.dumps(dict(published, project="Other mine")))
        self.assertIsNone(read())
        qr.write_text(
            json.dumps(
                dict(
                    published,
                    stocktake_return_receipts={
                        "as_at": source,
                        "receipts": {key: ["tool", "", "2026-12-01"]},
                    },
                )
            )
        )
        self.assertIsNone(read())
        qr.unlink()
        for schedule, project in (
            (MMG_SCHEDULE, "Other mine"),
            ("Other shutdown", MMG_PROJECT),
        ):
            wb = Workbook()
            ws = wb.active
            ws.title = "REFERENCE_INFO"
            ws.append(["PROJECT SCHEDULE", "PROJECT", "REQUESTED_DATE/TIME"])
            ws.append([schedule, project, self.pulled])
            wb.save(workbook)
            wb.close()
            with self.assertRaises(ValueError):
                read()

    def test_published_legacy_uses_matching_transactions_and_recorded_rental_return_sightings(
        self,
    ):
        wb = Workbook()
        ref = wb.active
        ref.title = "REFERENCE_INFO"
        ref.append(["PROJECT SCHEDULE", "PROJECT", "REQUESTED_DATE/TIME (LOCAL TIME)"])
        ref.append([MMG_SCHEDULE, MMG_PROJECT, self.pulled])
        tab = wb.create_sheet("TRANSACTION_CHARGES")
        rows = self.events()
        fields = list(self.rental("fake")) + ["TRANSACTION_STATUS"]
        tab.append(fields)
        for row in rows:
            tab.append([row.get(k) for k in fields])
        wb.save(self.data / "TRANSACTIONS.xlsx")
        wb.close()

        # A stocktake "Return" is independent evidence. Ordinary sightings and
        # movements of consumables do not mark rental assets complete.
        def sighted(key, stamp, action, kind="tool"):
            return dict(kind=kind, key=key, action=action, sighted=stamp)

        st = dict(
            schedule=MMG_SCHEDULE,
            asat="2026-11-30T18:00",
            rounds=[{}, {}],
            rows=[
                {"kind": "tool", "key": i, "expected": 1, "status": "On Hire"}
                for i in self.ids
            ],
            sightings=[
                sighted("stocktake", "2026-11-30T00:00", "Return"),
                sighted("duplicate", "2026-11-30T07:00", "Return"),
                sighted("not-issued", "2026-11-30T09:00", "Issue"),
                sighted("tomorrow", "2026-12-01T01:00", "Return"),
                sighted("not-rental", "2026-11-30T09:00", "Return", "cons"),
            ],
        )
        report = dict(stocktake=st, shift_movements={"as_at": self.pulled.isoformat()})
        (self.root / "report.html").write_text("const D=" + json.dumps(report) + ";")
        records = store.approved_completions(self.root)
        self.assertEqual(
            {r["item_id"] for r in records},
            {"stocktake", "duplicate", "date-only", "returned-reissued"},
        )
        self.assertEqual(len(records), 4)
        self.assertEqual({r["reason"] for r in records}, {rules.REASON})
        self.assertEqual(store.all_entries(self.root), [])
        # Wrong-source raw transactions cannot qualify rows in a report.
        report["shift_movements"]["as_at"] = "2026-11-30T17:00:00"
        staged = self.root / "draft.html"
        staged.write_text("const D=" + json.dumps(report) + ";")
        self.assertEqual(
            {
                r["item_id"]
                for r in store.approved_completions(self.root, report_path=staged)
            },
            {"stocktake", "duplicate"},
        )
        st["rows"][0]["checks"] = [
            dict(round=1, sighted="2026-11-30T10:00", quantity=0)
        ]
        overlaps = [
            dict(kind="tool", item_id="duplicate", reason="failed_baseplan"),
            *records,
        ]
        stats = stocktake_completions.summary(
            overlaps, {k: {} for k in ("failed_baseplan", rules.REASON)}, st, []
        )
        self.assertEqual(stats[rules.REASON]["physical_variance"], 1)
        self.assertEqual(stats[rules.REASON]["already_completed_by_other_rule"], 1)
        self.assertEqual(sum(s["approved_new"] for s in stats.values()), 3)
