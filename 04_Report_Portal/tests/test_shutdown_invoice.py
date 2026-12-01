"""Exercise the invoice comparison with synthetic billing records."""
import gzip
import json
import os
from pathlib import Path
import re
import unittest
from unittest.mock import patch

from test_swms import PortalHTTPCase
import report_delivery
import shutdown_invoice


SCHEDULE = "Example shutdown February 2030"


def invoice(**changes):
    record = {
        "schedule": SCHEDULE, "number": "TEST-INV-17", "issued": "2030-02-15",
        "proforma": "TEST-PF-18", "po": "TEST-PO-19",
        "period_start": "2030-02-05T06:30", "period_end": "2030-02-08T06:29",
        "subtotal_cents": 125056, "gst_cents": 12506, "total_cents": 137562,
        "coverage": "Includes the example tooling hire.",
        "reconciliation": "Synthetic rates include rounding.",
    }
    return {**record, **changes}


def snapshot(total=1250.14, title="MMG Dugald River", schedule=SCHEDULE):
    return {"job": {"title": title, "schedule": schedule}, "costs": {
        "total": total, "sofar": 500, "days": [{"iso": "2030-02-02"}, {"iso": "2030-02-10"}],
    }}


class InvoiceComparison(unittest.TestCase):
    def test_compares_ex_gst_against_the_whole_plan_and_shows_both_periods(self):
        data = snapshot()
        card = shutdown_invoice.card(json.dumps(invoice()), data)
        tax = re.search(r"<details\b([^>]*)>(.*?)</details>", card, re.S)
        self.assertIsNotNone(tax)
        self.assertNotRegex(tax[1], r"\bopen\b")
        self.assertIn("<summary", tax[2])
        headline = card[:tax.start()] + card[tax.end():]
        for label, amount in (("Shutdown charge (ex GST)", "$1,250.56"),
                              ("Whole-shutdown plan (ex GST)", "$1,250.14")):
            with self.subTest(label=label):
                self.assertRegex(headline, rf"<dt>{re.escape(label)}</dt><dd\b[^>]*>{re.escape(amount)}</dd>")
        for label, amount in (("GST", "$125.06"), ("Invoice total (incl GST)", "$1,375.62")):
            with self.subTest(label=label):
                self.assertRegex(tax[2], rf"<dt>{re.escape(label)}</dt><dd\b[^>]*>{re.escape(amount)}</dd>")
                self.assertNotIn(amount, headline)
        for value in ("TEST-INV-17", "TEST-PF-18", "TEST-PO-19", "15 Feb 2030",
                      "5 Feb 2030", "06:30", "8 Feb 2030", "06:29", "AEST",
                      "2 Feb 2030", "10 Feb 2030", invoice()["coverage"], invoice()["reconciliation"]):
            with self.subTest(value=value):
                self.assertIn(value, card)
        self.assertNotIn("$500.00", card)
        self.assertEqual(data, snapshot())

    def test_only_charge_and_whole_plan_are_displayed_for_any_plan_amount(self):
        for plan in (1250.14, 1250.56, 1250.98):
            with self.subTest(plan=plan):
                card = shutdown_invoice.card(invoice(), snapshot(total=plan))
                comparison = re.search(r'<dl class="invoice-comparison"[^>]*>(.*?)</dl>', card, re.S)[1]
                self.assertEqual(re.findall(r'<dt>(.*?)</dt><dd[^>]*>(.*?)</dd>', comparison), [
                    ("Shutdown charge (ex GST)", "$1,250.56"),
                    ("Whole-shutdown plan (ex GST)", f"${plan:,.2f}"),
                ])
                self.assertNotRegex(card, r'(?i)difference \(ex GST\)|\b(?:over|under|on) plan\b')

    def test_escapes_invoice_and_reconciliation_text(self):
        for field in ("number", "proforma", "po", "coverage", "reconciliation"):
            with self.subTest(field=field):
                label = "<synthetic> & review"
                card = shutdown_invoice.card(invoice(**{field: label}), snapshot())
                self.assertIn("&lt;synthetic&gt; &amp; review", card)
                self.assertNotIn(label, card)

    def test_omits_unusable_invoice_or_plan(self):
        for record in (None, "incomplete JSON", {}, invoice(total_cents=137563),
                       invoice(issued="2030-02-30"), invoice(period_end="2030-02-04T06:30"),
                       invoice(schedule="Other shutdown"), invoice(subtotal_cents=125056.5)):
            with self.subTest(record=record):
                self.assertEqual(shutdown_invoice.card(record, snapshot()), "")
        for data in (None, {}, snapshot(schedule="Other shutdown")):
            with self.subTest(data=data):
                self.assertEqual(shutdown_invoice.card(invoice(), data), "")

    def test_matching_invoice_survives_an_unavailable_budget(self):
        for costs in (None, {}, {"total": None}, {"total": "unknown"}):
            with self.subTest(costs=costs):
                data = {**snapshot(), "costs": costs}
                card = shutdown_invoice.card(invoice(), data)
                for value in ("TEST-INV-17", "$1,250.56", "$1,375.62", "$125.06"):
                    self.assertIn(value, card)
                self.assertNotIn("$0.00", card)
                self.assertNotIn("data-whole-plan", card)
                self.assertNotIn("Difference (ex GST)", card)


class InvoiceDelivery(PortalHTTPCase):
    def publish(self, data, *, rebuilt=False):
        kit = Path(__file__).resolve().parents[2] / "02_Onhire_Report_Kit"
        template = (kit / "showcase_page.html").read_text()
        start = template.index('<section class="view pb" id="v-costs"')
        section = template[start:template.index("</section>", start) + len("</section>")]
        payload = "const D=" + json.dumps(data)
        script = ('<script type="text/plain" id="report-snapshot">' if rebuilt else "<script>")
        source = f"<html><head></head><body><main>{section}</main>{script}{payload}</script></body></html>"
        path = self.root / "report.html"
        pending = self.root / "next.html"
        pending.write_bytes(source.encode())
        pending.replace(path)
        return source.encode(), payload.encode()

    def test_private_comparison_tracks_retained_and_rebuilt_reports(self):
        self.enterContext(patch.dict(os.environ, {"MMG_SHUTDOWN_INVOICE": json.dumps(invoice())}))
        for rebuilt, total, expected in ((False, 1250.14, b"$1,250.14"), (True, 1250.98, b"$1,250.98")):
            with self.subTest(rebuilt=rebuilt):
                original, payload = self.publish(snapshot(total=total), rebuilt=rebuilt)
                code, headers, compressed = self.request("GET", "/", "client", headers={"Accept-Encoding": "gzip"})
                self.assertEqual((code, headers["Cache-Control"], headers["Content-Encoding"]), (200, "no-store", "gzip"))
                page = gzip.decompress(compressed)
                section = page.split(b'id="v-costs"', 1)[1].split(b"</section>", 1)[0]
                self.assertIn(expected, section)
                self.assertIn(b"$1,250.56", section)
                self.assertNotIn(b"Difference (ex GST)", section)
                self.assertEqual(page.count(b'id="shutdown-invoice"'), 1)
                self.assertIn(payload, page)
                self.assertEqual((self.root / "report.html").read_bytes(), original)
                self.assertEqual(report_delivery.invoice_report_html(page, json.dumps(invoice())), page)
                code, _, public = self.request("GET", "/")
                self.assertEqual(code, 303)
                self.assertNotIn(b"TEST-INV-17", public)
                self.assertNotIn(b"TEST-INV-17", self.request("GET", "/login")[2])

    def test_saved_web_edition_upgrades_its_existing_card_and_script(self):
        raw = json.dumps(invoice())
        for costs in (snapshot()["costs"], None):
            with self.subTest(has_plan=bool(costs)):
                source, payload = self.publish({**snapshot(), "costs": costs}, rebuilt=True)
                fresh = report_delivery.invoice_report_html(source, raw)
                old, disclosures = re.subn(rb'<details\b[^>]*><summary>Tax invoice details</summary>(.*?)</details>',
                                            rb'\1', fresh, count=1, flags=re.S)
                if costs:
                    old = old.replace(b'<dd data-whole-plan>$1,250.14</dd></div>',
                                      b'<dd data-whole-plan>$1,250.14</dd></div>'
                                      b'<div><dt>Difference (ex GST)</dt><dd>$0.42 over plan</dd></div>')
                    self.assertIn(b"$0.42 over plan", old)
                old, scripts = re.subn(rb'<script data-shutdown-charge>.*?</script>',
                                       b'<script data-shutdown-charge>displayGrossTotal()</script>', old, flags=re.S)
                self.assertEqual((disclosures, scripts), (1, 1))
                updated = report_delivery.invoice_report_html(old, raw)
                self.assertIn(payload, updated)
                self.assertEqual(updated, fresh)
                self.assertEqual(report_delivery.invoice_report_html(updated, raw), fresh)

    def test_cached_report_tracks_invoice_configuration_and_site(self):
        self.publish(snapshot())
        with patch.dict(os.environ, {"MMG_SHUTDOWN_INVOICE": json.dumps(invoice())}):
            self.assertIn(b"TEST-INV-17", self.request("GET", "/", "client")[2])
            os.environ["MMG_SHUTDOWN_INVOICE"] = json.dumps(invoice(number="TEST-INV-20"))
            updated = self.request("GET", "/", "client")[2]
            self.assertIn(b"TEST-INV-20", updated)
            self.assertNotIn(b"TEST-INV-17", updated)
            for raw in ("", "invalid JSON"):
                os.environ["MMG_SHUTDOWN_INVOICE"] = raw
                code, _, page = self.request("GET", "/", "client")
                self.assertEqual(code, 200)
                self.assertNotIn(b'id="shutdown-invoice"', page)
            os.environ["MMG_SHUTDOWN_INVOICE"] = json.dumps(invoice())
            self.publish(snapshot(title="Other site"))
            self.assertNotIn(b"TEST-INV-17", self.request("GET", "/", "client")[2])
            self.publish(snapshot())
            (self.root / "job/kit/JOB.txt").write_text("customer: Example\nlocation: Elsewhere\n")
            self.assertNotIn(b"TEST-INV-17", self.request("GET", "/", "client")[2])
