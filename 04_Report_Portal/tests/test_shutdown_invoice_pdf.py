"""Verify protected whole-report print copies using synthetic billing records."""
from functools import partialmethod
import hashlib
from io import BytesIO
import json
import os
import shutil
from threading import Event
from unittest.mock import patch

from test_shutdown_invoice import invoice, snapshot
from test_swms import PortalHTTPCase, documents
import rebuild


def check_ex_gst_pdf(site, browser, *, has_budget=True):
    """Exercise the authenticated download with the browser suite's synthetic invoice."""
    from pypdf import PdfReader

    original = site.root / "report.pdf"
    if not original.is_file():
        original.write_bytes(documents("Published plan")["swms.pdf"])
    # Keep the download on its normal print path with the Chromium installed for this suite.
    browser_type = type(browser.browser_type)
    executable = shutil.which("chromium") or browser.browser_type.executable_path
    launch = partialmethod(browser_type.launch, executable_path=executable)
    with patch.object(browser_type, "launch", launch):
        code, headers, body = site.request("GET", "/report.pdf", "client")
    assert (code, headers["Content-Type"]) == (200, "application/pdf")
    pdf = PdfReader(BytesIO(body))
    pages = ["".join(page.extract_text().casefold().split()) for page in pdf.pages]
    assert "invoicedshutdowncharge(exgst)" in pages[0] and "$1,250.56" in pages[0]
    financial = next(page for page in pages[1:] if "siteiqproformatest-pf-18" in page)
    assert "test-inv-17" in financial and "$1,250.56" in financial
    if has_budget:
        assert "whole-shutdownplan(exgst)" in financial and "$1,250.14" in financial
        assert any("dailycostplan" in page and "$1,250.14" in page for page in pages)
    else:
        assert all("$1,250.14" not in page and "$0.42" not in page for page in pages)
    for number, page in enumerate(pages, 1):
        for value in ("$0.42", "difference(exgst)", "125.06", "1375.62", "inclgst",
                      "includinggst", "inclusiveofgst", "gstinclusive"):
            assert value not in page.replace(",", ""), (number, value)


class InvoicePdfDelivery(PortalHTTPCase):
    def setUp(self):
        super().setUp()
        self.report = self.root / "report.pdf"
        self.original = documents("Published plan")["swms.pdf"]
        self.printed = documents("Printed invoice")["swms.pdf"]
        self.report.write_bytes(self.original)
        self.publish_html()
        self.enterContext(patch.dict(os.environ, {"MMG_SHUTDOWN_INVOICE": json.dumps(invoice())}))
        self.renderer = self.enterContext(patch("invoice_report_pdf.render_invoice_pdf", side_effect=self.render))

    def publish_html(self, revision="First publication"):
        data = dict(snapshot(), asat="15 Feb 2030 07:00")
        source = (
            '<html><head><title>Example shutdown</title></head><body><span id="asat">15 Feb 2030 07:00</span>'
            '<main><section class="view pb" id="v-costs" data-tab="Labour and costs">'
            '<div class="vh"><h2>Labour and shut costs</h2><p id="cs-lead"></p></div>'
            f'<p>{revision}</p></section></main>'
            f'<script type="text/plain" id="report-snapshot">const D={json.dumps(data)}</script>'
            '</body></html>'
        )
        new = self.root / "new.html"
        new.write_text(source)
        new.replace(self.root / "report.html")

    def render(self, html, target):
        self.assertIn(b'TEST-INV-', html)
        target.write_bytes(self.printed)

    def test_auth_cache_and_onhire_download(self):
        path = "/report.pdf"
        onhire = documents("Asset list")["swms.pdf"]
        (self.root / "onhire.pdf").write_bytes(onhire)
        self.assertEqual(self.request("GET", path)[0], 303)
        self.assertEqual(self.request("GET", "/onhire.pdf", "client")[2], onhire)
        self.renderer.assert_not_called()
        code, headers, body = self.request("GET", path, "client")
        self.assertEqual((code, headers["Content-Type"], headers["Cache-Control"], body),
                         (200, "application/pdf", "no-store", self.printed))
        self.assertIn(b"TEST-INV-17", self.renderer.call_args.args[0])
        code, headers, body = self.request("HEAD", path, "client")
        self.assertEqual((code, int(headers["Content-Length"]), body), (200, len(self.printed), b""))
        self.assertEqual(self.request("GET", path, "testmanager")[2], self.printed)
        self.renderer.assert_called_once()
        self.assertEqual(self.request("GET", "/onhire.pdf", "client")[2], onhire)

    def test_regenerates_for_replaced_publications_and_invoice(self):
        path = "/report.pdf"
        self.assertEqual(self.request("GET", path, "client")[2], self.printed)
        self.publish_html("New publication")
        self.assertEqual(self.request("GET", path, "client")[2], self.printed)
        self.assertIn(b"New publication", self.renderer.call_args.args[0])
        new = self.root / "new.pdf"
        new.write_bytes(documents("Replacement plan")["swms.pdf"])
        new.replace(self.report)
        self.assertEqual(self.request("GET", path, "client")[2], self.printed)
        os.environ["MMG_SHUTDOWN_INVOICE"] = json.dumps(invoice(number="TEST-INV-23"))
        self.assertEqual(self.request("GET", path, "client")[2], self.printed)
        self.assertIn(b"TEST-INV-23", self.renderer.call_args.args[0])
        self.assertEqual(self.renderer.call_count, 4)

    def test_ignores_cached_copies_from_previous_invoice_layouts(self):
        invoice_data = os.environ["MMG_SHUTDOWN_INVOICE"].encode()
        release = os.environ.get("RAILWAY_GIT_COMMIT_SHA", "").encode()
        for version in (b"v1", b"v2"):
            legacy = hashlib.sha256(b"invoice-dashboard-pdf-" + version + b"\0" + release + b"\0" + invoice_data)
            for name in ("report.html", "report.pdf"):
                stat = (self.root / name).stat()
                legacy.update(str((stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns)).encode())
            cached = self.root / f".invoice-report-{legacy.hexdigest()}.pdf"
            cached.write_bytes(documents("Previous invoice layout")["swms.pdf"])
        code, _, body = self.request("GET", "/report.pdf", "client")
        self.assertEqual((code, body), (200, self.printed))
        self.renderer.assert_called_once()

    def test_new_publication_receives_its_own_print_copy(self):
        self.assertEqual(self.request("GET", "/report.pdf", "client")[2], self.printed)
        staging = self.root / "staging"
        staging.mkdir()
        source = (self.root / "report.html").read_text().replace("First publication", "Second publication")
        (staging / "report.html").write_text(source)
        (staging / "report.pdf").write_bytes(self.original)
        outputs = [staging / "report.html", staging / "report.pdf"]
        rebuild.publish_outputs([(path.name, path) for path in outputs], self.root)
        self.printed = documents("Updated print copy")["swms.pdf"]
        self.assertEqual(self.request("GET", "/report.pdf", "client")[2], self.printed)
        self.assertIn(b"Second publication", self.renderer.call_args.args[0])
        self.assertEqual(self.renderer.call_count, 2)
        self.assertEqual(self.report.read_bytes(), self.original)

    def test_dashboard_remains_available_while_the_pdf_is_prepared(self):
        started, resume = Event(), Event()

        def waiting_renderer(html, target):
            started.set()
            if not resume.wait(timeout=5):
                raise RuntimeError("Timed out preparing synthetic PDF")
            self.render(html, target)

        self.renderer.side_effect = waiting_renderer
        try:
            self.assertEqual(self.request("GET", "/")[0], 303)
            self.renderer.assert_not_called()
            self.assertEqual(self.request("GET", "/", "client")[0], 200)
            self.assertTrue(started.wait(timeout=5))
            self.assertIn(b"TEST-INV-17", self.request("GET", "/", "client")[2])
        finally:
            resume.set()
        self.assertEqual(self.request("GET", "/report.pdf", "client")[2], self.printed)
        self.renderer.assert_called_once()

    def test_unmatched_or_unconfigured_portal_serves_the_published_pdf(self):
        path = "/report.pdf"
        self.assertEqual(self.request("GET", path, "client")[2], self.printed)
        for raw in ("", "invalid JSON", json.dumps(invoice(schedule="Different shutdown"))):
            with self.subTest(raw=raw):
                os.environ["MMG_SHUTDOWN_INVOICE"] = raw
                code, _, body = self.request("GET", path, "client")
                self.assertEqual((code, body), (200, self.original))
        os.environ["MMG_SHUTDOWN_INVOICE"] = json.dumps(invoice())
        (self.root / "job/kit/JOB.txt").write_text("customer: Example\nlocation: Elsewhere\n")
        self.assertEqual(self.request("GET", path, "client")[2], self.original)
        self.renderer.assert_called_once()

    def test_render_failure_after_invoice_change_allows_retry(self):
        path = "/report.pdf"
        self.assertEqual(self.request("GET", path, "client")[2], self.printed)
        os.environ["MMG_SHUTDOWN_INVOICE"] = json.dumps(invoice(number="TEST-INV-28"))
        self.renderer.side_effect = RuntimeError("synthetic printer failure")
        code, headers, body = self.request("GET", path, "client")
        self.assertEqual(code, 503)
        self.assertIn("Retry-After", headers)
        self.assertNotIn(b"%PDF", body)
        self.assertNotIn(b"TEST-INV-", body)
        self.renderer.side_effect = self.render
        self.printed = documents("Recovered print copy")["swms.pdf"]
        self.assertEqual(self.request("GET", path, "client")[2], self.printed)
