"""Exercise the public gate, the browser payload and refresh-on-rebuild together."""
import base64
import gzip
import http.client
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from threading import Thread
import unittest
from unittest.mock import patch
from http.server import ThreadingHTTPServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import report_delivery
import server


class ReportDelivery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "report.html"
        self.auth = {"Authorization": "Basic " + base64.b64encode(b"test:pass").decode()}
        self.enterContext(patch.multiple(server, DATA_DIR=str(self.root), JOB_DIR=str(self.root / "job")))
        self.enterContext(patch.dict(os.environ, {"CLIENT_USERNAME": "test", "CLIENT_PASSWORD": "pass"}))
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        thread = Thread(target=self.httpd.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def get(self, path, headers=None, method="GET"):
        conn = http.client.HTTPConnection(*self.httpd.server_address)
        self.addCleanup(conn.close)
        conn.request(method, path, headers=headers or {})
        response = conn.getresponse()
        return response, response.read()

    def publish(self, picture):
        inline = b'"data:image/webp;base64,' + base64.b64encode(picture) + b'"'
        original = b"<!doctype html><script>const pics=[" + inline + b"," + inline + b"]</script>"
        staging = self.root / "next.html"
        staging.write_bytes(original)
        staging.replace(self.path)
        return original

    def test_original_and_authenticated_web_edition(self):
        original = self.publish(b"old photo")
        headers = dict(self.auth, **{"Accept-Encoding": "gzip"})
        response, body = self.get("/", headers)
        self.assertEqual(response.status, 200)
        self.assertEqual(response.getheader("Content-Encoding"), "gzip")
        self.assertEqual(response.getheader("Cache-Control"), "no-store")
        html = gzip.decompress(body)
        urls = re.findall(rb'"/(report-media/[^"]+)"', html)
        self.assertEqual(len(urls), 2)
        self.assertEqual(urls[0], urls[1])
        path = "/" + urls[0].decode()
        self.assertEqual(self.path.read_bytes(), original)
        identity, uncompressed = self.get("/", dict(self.auth, **{"Accept-Encoding": "gzip;q=0, *;q=1"}))
        self.assertIsNone(identity.getheader("Content-Encoding"))
        self.assertEqual(html, uncompressed)
        image, data = self.get(path, self.auth)
        self.assertEqual((image.getheader("Content-Type"), data), ("image/webp", b"old photo"))
        validator = {"If-None-Match": image.getheader("ETag")}
        self.assertEqual(self.get(path, {**self.auth, **validator})[0].status, 304)
        self.assertEqual(self.get(path, validator)[0].status, 303)
        self.assertEqual(self.get(path, self.auth, "HEAD")[1], b"")
        self.publish(b"new photo")
        self.assertEqual(self.get(path, self.auth)[0].status, 404)
        self.assertNotEqual(self.get("/", self.auth)[1], html)

    def test_both_portal_editions_refresh_saved_credits_without_resaving_the_report(self):
        job = self.root / "job"
        (job / "kit").mkdir(parents=True)
        old = b"Designed by Andrew Fisher"
        record = b'<script type="text/plain" id="report-snapshot">const D={"note":"Designed by Andrew Fisher"}</script>'
        saved = b'<html><head></head><body><span class="au">' + old + b'</span>' + record + b'</body></html>'
        self.path.write_bytes(saved)
        for company in ("Example", "MMG"):
            with self.subTest(company=company):
                (job / "kit/JOB.txt").write_text(f"customer: {company}\nlocation: Dugald River\n")
                response, body = self.get("/", self.auth)
                self.assertEqual(response.status, 200)
                self.assertIn(b'<span class="au">Created by Andrew Fisher</span>', body)
                self.assertIn(b'<meta name="author" content="Andrew Fisher">', body)
                self.assertIn(record, body)
                self.assertEqual(self.path.read_bytes(), saved)

    def test_saved_stocktake_chart_upgrades_without_altering_embedded_records(self):
        data = b'<script type="text/plain" id="report-snapshot">const D={"name":"Example"};</script>'
        old = (b'<script data-shift-trends>obsoleteChart()</script>' + data +
               b'<script>function stocktakeShiftReview(args) { oldPermission(); }\n'
               b'// The stock register counts each asset or SKU once per round.\n'
               b'scanReview.permission(data.can_review_shifts===true);</script>')
        page = report_delivery._upgrade_stocktake_chart(old)
        self.assertIn(data, page)
        self.assertIn(b'scanReview.permission(data.can_review_shifts===true, data.trends)', page)
        self.assertNotIn(b'obsoleteChart()', page)
        self.assertNotIn(b'oldPermission()', page)
        self.assertEqual(report_delivery._upgrade_stocktake_chart(page), page)

    def test_saved_people_views_upgrade_unscored_ratings_and_preserve_existing_scores_and_stock(self):
        cells = b"${stars(p.rating)}</span>:'<span class=\"pp-unrated\">Not rated yet</span>'"
        stock = b'<script id="report-snapshot">' + cells + b'</script>'
        old = (stock + b'<script data-onhire-gear></script><script>\nconst V={\n'
               + b'<h3>${esc(n)}</h3> ' + cells
               + b':`<div class="ssub" style="margin-top:10px;color:var(--mu);font-size:13px">'
                 b'No returns rating yet: fewer than 5 tools on record.</div>`;'
                 b'}</div></div></div>`+\n workerActions+rate+why+flags+'
                 b'/* ---------- tabs, motion')
        updated = report_delivery._upgrade_people_ratings(old)
        self.assertTrue(updated.startswith(stock))
        self.assertEqual(updated.count(b'?.buildingRating?.(p.name)'), 3)
        previous = updated.replace(b'?.buildingRating?.(p.name)', b'?.startingStar?.(p.name)')
        self.assertEqual(report_delivery._upgrade_people_ratings(previous), updated)
        self.assertIn(b'?.companyRating?.(n)', updated)
        self.assertIn(b'${stars(p.rating) ||', updated)
        self.assertIn(b'</div>${rate}</div></div>', updated)
        self.assertEqual(report_delivery._upgrade_people_ratings(updated), updated)

    def test_mmg_tag_guide_reports_categories_without_claiming_individual_results(self):
        kit = Path(__file__).resolve().parents[2] / "02_Onhire_Report_Kit"
        current = (kit / "showcase_page.html").read_bytes()
        unchanged = b'{"tag_data":"items carry a test tag; all tagged; Tested by Coates"}'
        snapshot = b'<script type="text/plain" id="report-snapshot">const D=' + unchanged + b'</script>'
        old = current.replace(b"<!--__REPORT_SNAPSHOT__-->", snapshot)
        for page in (old, current.replace(b"__SNAPSHOT_VALUE__", unchanged)):
            with self.subTest(legacy=snapshot not in page):
                updated = report_delivery._inspection_tag_guide(page)
                self.assertIn(unchanged, updated)
                self.assertEqual(report_delivery._inspection_tag_guide(updated), updated)
                self.assertNotIn(b'>TESTED</text>', updated)
                self.assertNotIn(b'all tagged ${esc(', updated)
                self.assertNotIn(b'= tested by Coates,', updated)
                self.assertNotIn(b' tag \xc2\xb7 tested ', updated)
                self.assertIn(b'Coates inspection tag guide', updated)
                self.assertIn(b'quarter colour guide', updated)
                self.assertIn(b'Check the asset', updated)
                self.assertIn(b'${fmt(g.n)}', updated)
                self.assertIn(b'${g.out} out with crews now', updated)
                self.assertIn(b'Dec to Feb red, Mar to May green, Jun to Aug blue, Sep to Nov yellow', updated)
        # A dashboard outside MMG still uses its own template, even with identical markup.
        self.path.write_bytes(old)
        original = report_delivery.ReportCache().load(self.path)
        self.assertIn(b'<h3>Tested by Coates</h3>', original.html)

    def test_saved_mmg_register_uses_current_closeout_labels(self):
        source = (b'<script>const D={"stocktake":{"rows":[{"expected":0}]}};'
                  b'function stocktakeShiftReview(){}\n'
                  b"function initStocktake(){new Option('Completed from stock records','approved');"
                  b"const reasons={returned_on_30_nov:'Returned on 30 Nov 2026 (AEST)'}}\n"
                  b'if(!D.stocktake){};</script>')
        updated = report_delivery._upgrade_stocktake_closeout(source)
        self.assertIn(b'const D={"stocktake":{"rows":[{"expected":0}]}};', updated)
        self.assertIn(b"returned_on_30_nov:'Returned on 30 Nov 2026 (AEST)'", updated)
        self.assertIn(b"const expected=registered?.kind==='tool'?registered.expected:null;", updated)
        self.assertEqual(report_delivery._upgrade_stocktake_closeout(updated), updated)

    def test_mmg_existing_and_rebuilt_reports_share_authenticated_brand_and_search_header(self):
        job = self.root / "job"
        (job/"kit").mkdir(parents=True)
        (job/"kit/JOB.txt").write_text("customer: MMG\nlocation: Dugald River\n")
        logo = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/qooAAAAASUVORK5CYII=")
        template = (b'<!doctype html><html><head><title>MMG Tool Store Report</title></head><body>'
                    b'<header class="top"><div class="wrap bar"><div class="brand">COATES</div>'
                    b'<span class="sep" id="lsep"></span><img class="toplogo" id="toplogo" alt="MMG">'
                    b'<input id="gs-q"><button id="full-screen">Full screen</button></div><nav>Stock</nav></header>'
                    b'<main>VERSION</main><script data-onhire-report-actions>previousActions()</script></body></html>')
        self.path.write_bytes(template.replace(b"VERSION", b"first"))
        self.assertIn(b'<span class="brand-client">MMG</span>', self.get("/",self.auth)[1])
        (job/"logo.png").write_bytes(logo)
        for ver in (b"first",b"next"):
            stored_html = template.replace(b"VERSION", ver)
            if ver == b"next":
                replacement = self.root/"rebuilt"
                from report_identity import standalone_header
                stored_html = standalone_header(stored_html.decode()).encode()
                replacement.write_bytes(stored_html)
                replacement.replace(self.path)
            response, data = self.get("/",dict(self.auth, **{"Accept-Encoding":"gzip"}))
            self.assertEqual(response.status,200)
            body = gzip.decompress(data)
            self.assertEqual(body.count(b'<title id="mgw-title">MyGear HQ</title>'), 1)
            self.assertIn(b'class="mg-wave mg-compact"', body)
            self.assertIn(b"mgw-terminal", body)
            self.assertNotIn(b"<!--mmg-file-brand-->", body)
            self.assertIn(b'<b>COATES</b><span>Dugald River</span>',body)
            self.assertIn(b'<input id="gs-q">',body)
            self.assertIn(b'<nav>Stock</nav>',body)
            self.assertIn(b'<main>'+ver+b'</main>',body)
            self.assertIn(b'/staff/onhire/print.pdf',body)
            self.assertNotIn(b'previousActions()',body)
            url = re.search(rb'<span class="brand-client"><img src="([^"]+)" alt="MMG">',body)[1].decode()
            self.assertEqual(self.get(url,self.auth)[1], logo)
            self.assertEqual(self.get(url)[0].status,303)
            self.assertEqual(self.path.read_bytes(), stored_html)
        for path in ("/upload","/install"):
            response, body = self.get(path,self.auth)
            self.assertEqual(response.status,200)
            self.assertIn(b'class="portal-masthead"',body)
            self.assertIn(b'<img src="data:image/png;base64,',body)
        (job/"kit/JOB.txt").write_text("customer: Another client\nlocation: Elsewhere\n")
        self.assertNotIn(b'class="portal-masthead"',self.get("/",self.auth)[1])
        self.assertIn(b'previousActions()',self.get("/",self.auth)[1])
        self.assertNotIn(b'class="portal-masthead"',self.get("/upload",self.auth)[1])

    def test_revision_tracks_committed_page_with_session_and_without_materialising_it(self):
        job = self.root / "job" / "kit"
        job.mkdir(parents=True)
        (job / "JOB.txt").write_text("customer: MMG\nlocation: Dugald River\n")
        path = "/report-revision"
        cookie = {"Cookie": "s=" + server._session("test")}
        for auth in ({}, {"Cookie": "s=" + server._session("test", now=1)}, {"Cookie": "qr_personal=example"}):
            response, body = self.get(path, auth)
            self.assertEqual((response.status, body, response.getheader("WWW-Authenticate")), (401, b"", None))
        self.assertEqual(json.loads(self.get(path, cookie)[1]), {"revision": None})
        self.path.write_bytes(b'<html><head></head><body>First</body></html>')
        _, html = self.get("/", cookie)
        self.assertIn(b'<meta name="mmg-onhire-exports" content="enabled">', html)
        version = re.search(rb'<meta name="mmg-display-version" content="([^"]+)">', html)[1].decode()
        self.assertNotEqual(version, report_delivery.publication_revision(self.root))
        with patch.object(server.Handler, "_published_report", side_effect=AssertionError("expensive path")):
            for auth in (self.auth, cookie):
                response, body = self.get(path, auth)
                self.assertEqual(json.loads(body), {"revision": version})
                self.assertEqual(response.getheader("Cache-Control"), "no-store")
            (self.root / "upload_status.json").write_text('{"state":"building"}')
            self.assertEqual(json.loads(self.get(path, cookie)[1]), {"revision": version})
            staged = self.root / ".new"
            staged.write_bytes(b'<html><head></head><body>Replacement</body></html>')
            self.assertEqual(json.loads(self.get(path, cookie)[1]), {"revision": version})
            staged.replace(self.path)
            updated = json.loads(self.get(path, cookie)[1])
            self.assertNotEqual(updated["revision"], version)
            head, empty = self.get(path, cookie, "HEAD")
            self.assertEqual((head.status, empty), (200, b""))
        self.assertIn(updated["revision"].encode(), self.get("/", cookie)[1])
        (job / "JOB.txt").write_text("customer: Another site\n")
        self.assertEqual(self.get(path, cookie)[0].status, 404)
        self.assertNotIn(b'mmg-onhire-exports', self.get("/", cookie)[1])

    def test_saved_and_rebuilt_mmg_overview_use_one_kit_bundle(self):
        import build_showcase
        from mmg_overview_assets import attach

        job = {"job": {"title": "MMG Dugald River", "schedule": "MMG test"}}
        rebuilt = build_showcase.render(dict(job), {}, client="MMG").encode()
        marker = b"<script data-mmg-overview-model>"
        self.assertEqual(rebuilt.count(marker), 1)
        self.assertLess(rebuilt.index(b"const D="), rebuilt.index(marker))
        self.assertEqual(attach(rebuilt), rebuilt)
        previous = re.sub(rb'<script data-mmg-overview-(?:trend|snake)>.*?</script>',
                          b'', rebuilt, flags=re.S)
        previous = re.sub(rb'(<style data-mmg-activity-overview>).*?(</style>)',
                          rb'\1/* previous styles */\2', previous, flags=re.S)
        self.assertNotEqual(previous, rebuilt)
        self.assertEqual(attach(previous), rebuilt)
        other = build_showcase.render(dict(job), {}, client="Other").encode()
        self.assertNotIn(marker, other)

        saved = (b'<html><head></head><body><section class="view" id="v-overview"></section>'
                 b'<script>const D={"job":{"title":"MMG Dugald River"}};</script></body></html>')
        self.path.write_bytes(saved)
        cache = report_delivery.ReportCache()
        self.assertNotIn(marker, cache.load(self.path).html)
        hosted = cache.load(self.path, mmg_job=self.root).html
        self.assertEqual(hosted.count(marker), 1)
        for page in (rebuilt, hosted):
            tags = re.findall(rb'<script data-mmg-overview-([a-z]+)>', page)
            self.assertEqual(tags, [b'model', b'trend', b'snake', b'panel'])
            style = re.search(rb'<style data-mmg-activity-overview>(.*?)</style>', page, re.S)[1]
            kit = Path(build_showcase.HERE)
            for filename in ('mmg_overview_panel.css', 'mmg_overview_snake.css'):
                self.assertIn((kit / filename).read_bytes(), style)
        self.assertIn(b'renderMmgOverviewActivity(D, D.overview_activity)', hosted)
        self.assertEqual(self.path.read_bytes(), saved)

    def test_invoice_change_refreshes_open_dashboard_and_preserves_inventory_revision(self):
        job = self.root / "job" / "kit"
        job.mkdir(parents=True)
        (job / "JOB.txt").write_text("customer: MMG\nlocation: Dugald River\n")
        kit = Path(__file__).resolve().parents[2] / "02_Onhire_Report_Kit"
        self.path.write_bytes(b"<html><head></head><body><script>" + (kit / "report_updates.js").read_bytes()
                              + b"</script></body></html>")
        cookie = {"Cookie": "s=" + server._session("test")}
        inventory = report_delivery.publication_revision(self.root)
        revisions = []
        for number in ("TEST-A", "TEST-B"):
            with patch.dict(os.environ, {"MMG_SHUTDOWN_INVOICE": json.dumps({"number": number})}):
                revision = json.loads(self.get("/report-revision", cookie)[1])["revision"]
                page = self.get("/", cookie)[1]
                self.assertIn(f'name="mmg-display-version" content="{revision}"'.encode(), page)
                self.assertIn(b"const original = document.querySelector('meta[name=\"mmg-display-version\"]')", page)
                self.assertIn(f'name="mmg-report-version" content="{inventory}"'.encode(), page)
                revisions.append(revision)
        self.assertNotEqual(*revisions)

    def test_content_coding_is_lazy_concurrent_and_falls_back_to_gzip(self):
        with patch.object(report_delivery, "brotli", None):
            with patch.object(report_delivery.gzip, "compress", wraps=gzip.compress) as compressor:
                report = report_delivery.WebReport(b"private demo")
                self.assertEqual(report.wire_body("br"), (None, report.html))
                compressor.assert_not_called()
                with ThreadPoolExecutor(max_workers=4) as pool:
                    copies = list(pool.map(report.wire_body, ["br, gzip"] * 8))
                self.assertEqual(compressor.call_count, 1)
                self.assertTrue(all(c == "gzip" and gzip.decompress(b) == report.html for c, b in copies))

    @unittest.skipIf(report_delivery.brotli is None, "Brotli absent from this installation")
    def test_brotli_with_gzip_and_identity_negotiation(self):
        self.publish(b"archive artwork")
        baseline = self.get("/", self.auth)[1]
        for header, expect in (("gzip, br", "br"), ("br;q=0.5, gzip;q=1", "gzip"),
                               ("br;q=0,gzip", "gzip"), ("br;q=0,gzip;q=0", None)):
            response, body = self.get("/", {**self.auth, "Accept-Encoding": header})
            self.assertEqual((response.status, response.getheader("Content-Encoding")), (200, expect))
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            self.assertIn("Accept-Encoding", response.getheader("Vary"))
            decoder = {"br": report_delivery.brotli.decompress, "gzip": gzip.decompress, None: lambda b: b}
            self.assertEqual(decoder[expect](body), baseline)
        response, _ = self.get("/", {"Accept-Encoding": "br"})
        self.assertEqual(response.status, 303)

    def test_empty_portal(self):
        response, body = self.get("/", self.auth)
        self.assertEqual(response.status, 200)
        self.assertIn(b"being prepared", body)
