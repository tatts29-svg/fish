"""Authored UI and generated document credits, including saved first-party dashboards."""
from io import BytesIO
from pathlib import Path
import tempfile
import unittest

from pypdf import PdfReader
from reportlab.pdfgen import canvas

from test_qr_report_pdf import projection
from test_swms import PortalHTTPCase
from portal_design import DESIGN_CREDIT, DESIGN_ID, DESIGNER, save_browser_pdf, upgrade_saved_dashboard
import qr_access
import qr_admin
from qr_posters import build_poster
from qr_report_pdf import render_pdf
from qr_views import page


class ReportDesign(unittest.TestCase):
    def test_owned_pdfs_credit_design_and_preserve_data_source(self):
        for scope in ("personal", "company"):
            report = projection(1)
            if scope == "personal":
                report.update(kind="person", activity=[], history=[], consumables=[], consumable_summary={})
            else:
                report["return_groups"] = [{"holder":"Example","items":[dict(name="Tool",**report["hires"][0]["items"][0])]}]
            pdfs = [render_pdf(report), build_poster(scope, f"https://example.test/qr/{scope}/enter#poster")]
            if scope == "company":
                pdfs.append(render_pdf(report, returns_only=True))
            for doc in pdfs:
                pdf = PdfReader(BytesIO(doc))
                self.assertEqual(pdf.metadata.author, DESIGNER)
                self.assertEqual(pdf.metadata.get("/Keywords"), DESIGN_ID)
                text = "\n".join(p.extract_text() for p in pdf.pages)
                self.assertIn(DESIGN_CREDIT,text)
                self.assertIn("SiteIQ",text)
                self.assertNotIn("powered by siteiq",text.lower())

    def test_print_metadata_preserves_links_pages_and_the_generating_software(self):
        stream = BytesIO()
        c = canvas.Canvas(stream)
        c.setTitle("Crew holdings")
        c.setCreator("Browser")
        c.drawString(12, 80, "SiteIQ rental snapshot")
        c.linkURL("https://example.test/official-source", (12,60,100,90))
        c.showPage()
        c.drawString(12, 80, "Second page")
        c.save()
        with tempfile.TemporaryDirectory() as root:
            output = Path(root)/"onhire.pdf"
            save_browser_pdf(output, stream.getvalue())
            pdf = PdfReader(output)
            self.assertEqual(len(pdf.pages), 2)
            self.assertEqual(pdf.metadata.title, "Crew holdings")
            self.assertEqual(pdf.metadata.creator, "Browser")
            self.assertEqual(pdf.metadata.author, DESIGNER)
            self.assertEqual(pdf.metadata["/Designer"], DESIGNER)
            self.assertEqual(pdf.metadata["/Keywords"], DESIGN_ID)
            self.assertIn("Second page", pdf.pages[1].extract_text())
            link = pdf.pages[0].get("/Annots")[0].get_object()
            self.assertEqual(link["/A"]["/URI"], "https://example.test/official-source")

    def test_saved_report_authorship_is_restored_once_without_changing_source_evidence(self):
        header = b"<head><meta content='Operator' name='author'><meta name='author' content='Other'></head>"
        body = b'<body><p>Prepared by Example Supervisor</p><p>SiteIQ rental stock</p></body>'
        actual = upgrade_saved_dashboard(header + body)
        self.assertEqual(actual.count(b'<meta name="author" content="Andrew Fisher">'), 1)
        self.assertNotIn(b"Operator", actual)
        self.assertTrue(actual.endswith(body))
        self.assertEqual(upgrade_saved_dashboard(actual), actual)

    def test_older_report_credit_migration_preserves_original_record_text(self):
        for old in (b"Designed by Andrew Fisher", b"Author: Andrew Fisher | " + b"POWERED BY " + b"SITEIQ"):
            literal = b'{"raw":"<footer><div><b>' + old + b'"}'
            for snapshot in (b'<script type="text/plain" id="report-snapshot">const D='+literal+b'</script>',
                             b'<script>const D='+literal+b', LOGO="", CLIENT="MMG";</script>'):
                doc = b'<html><head></head><body><span class="au">'+old+b'</span>'+snapshot+b'<footer><div><b>'+old+b'</b></div></footer></body></html>'
                upgraded = upgrade_saved_dashboard(doc)
                self.assertIn(literal, upgraded)
                self.assertEqual(upgraded.count(old), 1)
                self.assertEqual(upgraded.count(DESIGN_CREDIT.encode()), 2)
                self.assertEqual(upgraded.count(DESIGN_ID.encode()), 1)
                self.assertEqual(upgrade_saved_dashboard(upgraded), upgraded)


class PortalDesignSurfaces(PortalHTTPCase):
    def test_portal_and_scoped_html_credit_the_template(self):
        login = self.request("GET", "/login")[2]
        views = [login, qr_admin.page("manager", {"workers": [], "companies": []})]
        for scope in ("personal", "company"):
            views.extend([qr_access.invitation(scope,self.root/"job"), page(scope).encode(),page(scope,story_preview=True).encode()])
        for html in views:
            self.assertIn(b"Created by Andrew Fisher", html)
            self.assertIn(b'<meta name="author" content="Andrew Fisher">', html)
            self.assertIn(b'<meta name="designer" content="Andrew Fisher">', html)
            self.assertEqual(html.count(DESIGN_ID.encode()), 1)
            self.assertNotIn(b"powered by siteiq", html.lower())
