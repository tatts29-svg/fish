from concurrent.futures import ThreadPoolExecutor
import gzip
from http.cookies import SimpleCookie
import json
import os
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from test_swms import PortalHTTPCase
import qr_access
import qr_reports
import report_delivery
import qr_roster
import server


class QrViews(PortalHTTPCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(qr_access, "lookup_budget", qr_access.LookupBudget()))

    def post(self, url, payload, cookie="", **headers):
        return self.request("POST", url, body=json.dumps(payload),
                            headers={"Content-Type": "application/json", "X-Portal": "1", "Cookie": cookie, **headers})

    def activate(self, scope):
        url = urlsplit(qr_access.entry_url(self.root, scope))
        path = f"/qr/{scope}/enter"
        self.assertEqual((url.scheme, url.hostname, url.path, url.query),
                         ("https", "mmg-report-production.up.railway.app", path, ""))
        status, headers, body = self.post(path, {"token": url.fragment})
        self.assertEqual((status, json.loads(body)), (200, {"ok": True}))
        cookie = SimpleCookie(headers["Set-Cookie"])["qr_" + scope]
        self.assertEqual(cookie["path"], f"/qr/{scope}/")
        self.assertTrue(cookie["httponly"] and cookie["secure"])
        self.assertNotIn(url.fragment, cookie.value)
        return f"{cookie.key}={cookie.value}"

    def test_poster_entry_and_report_use_same_hq_identity_without_portal_navigation(self):
        from qr_brand import wordmark
        import base64

        logo = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/"
                                "x8AAwMCAO+jrosAAAAASUVORK5CYII=")
        (self.root / "job" / "logo.png").write_bytes(logo)
        for scope in ("company", "personal"):
            entry = f"/qr/{scope}/"
            guest_status, _, invitation = self.request("GET", entry + "enter")
            self.assertEqual(guest_status, 200)
            cookie = self.activate(scope)
            status, _, view = self.request("GET", entry, headers={"Cookie": cookie})
            self.assertEqual(status, 200)
            self.assertIn(b"data:image/png;base64," + base64.b64encode(logo), invitation)
            self.assertIn(b'src="mmg-logo.png" alt="MMG"', view)
            for page, compact in ((invitation, False), (view, True)):
                self.assertIn(wordmark(compact=compact).encode(), page)
                self.assertIn(b"MyGear HQ", page)
                self.assertNotIn(b'href="/hq', page)
                self.assertNotIn(b'href="/upload', page)

    def test_new_report_layout_is_opt_in_and_uses_the_same_scoped_session(self):
        for scope, label in (("personal", "worker"), ("company", "company")):
            with self.subTest(scope=scope):
                entry = f"/qr/{scope}/"
                self.assertEqual(self.request("GET", entry + "preview")[0], 403)
                cookie = self.activate(scope)
                headers = {"Cookie": cookie}
                status, _, shell = self.request("GET", entry + "preview", headers=headers)
                self.assertEqual(status, 200)
                self.assertIn(f'data-story-scope="{label}"'.encode(), shell)
                self.assertIn(b'qr_story_preview.js', shell)
                self.assertNotIn(b'qr_story_preview.js', self.request("GET", entry, headers=headers)[2])
                for asset in ("qr_story_preview.css", "qr_story_preview.js", "qr_story_playback.js", "final_handback.js"):
                    self.assertEqual(self.request("GET", entry + asset)[0], 403)
                    self.assertEqual(self.request("GET", entry + asset, headers=headers)[0], 200)

    def test_refresh_is_bound_to_published_content_session_and_selected_subject(self):
        from test_qr_reports import ScopedReports
        fixture = ScopedReports()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.dir = self.root
        fixture.save()
        personal = self.activate("personal")
        company = self.activate("company")
        url = "/qr/personal/revision"
        self.assertEqual(self.request("GET", url)[0], 403)
        self.assertEqual(self.request("GET", url, headers={"Cookie": company})[0], 403)
        def revision(cookie=personal):
            status, headers, data = self.request("GET", "/qr/personal/revision", headers={"Cookie": cookie})
            self.assertEqual(status, 200)
            self.assertIn("no-store", headers["Cache-Control"])
            return json.loads(data)["revision"]
        self.assertIsNone(revision())
        published = self.root / "report.html"
        published.write_text("<html>one</html>")
        v1 = revision()
        h = {"X-QR-Refresh": "1", "Accept-Encoding": "gzip"}
        payload = {"barcode": fixture.person["barcode"]}
        status, headers, result = self.post("/qr/personal/report", payload, personal, **h)
        self.assertEqual(status, 200, result)
        self.assertEqual(headers["X-QR-Publication"], v1)
        subject = headers["X-QR-Subject"]
        self.assertNotIn(subject.encode(), result)
        self.assertNotIn("stable-A", subject)
        expected = {**h, "X-QR-Subject": subject}
        another_device = self.activate("personal")
        self.assertEqual(self.post("/qr/personal/report", payload, another_device, **expected)[0], 412)
        candidate = self.root / "next-report"
        candidate.write_text("<html>updated publication</html>")
        candidate.replace(published)
        self.assertNotEqual(revision(), v1)
        status, headers, result = self.post("/qr/personal/report", payload, personal, **expected)
        self.assertEqual((status, headers["X-QR-Subject"], headers["X-QR-Publication"]), (200, subject, revision()))
        pdf = self.post("/qr/personal/report.pdf", payload, personal, **{**expected, "X-QR-Publication": v1})
        self.assertEqual(pdf[0],409)
        self.assertNotIn(b"%PDF",pdf[2])
        fixture.person["person_id"] = "different-person-same-badge-and-name"
        fixture.save()
        status, _, result = self.post("/qr/personal/report", payload, personal, **expected)
        self.assertEqual(status, 412)
        self.assertNotIn(fixture.person["name"].encode(), result)
        cid = qr_reports.companies(self.root)["companies"][0]["id"]
        url = "/qr/company/report?company=" + cid
        status, headers, data = self.request("GET", url, headers={"Cookie":company, **h})
        self.assertEqual(status, 200, data)
        self.assertEqual(headers["X-QR-Publication"], revision())
        self.assertNotEqual(headers["X-QR-Subject"], subject)
        self.assertEqual(headers["Content-Encoding"], "gzip")
        self.assertEqual(json.loads(gzip.decompress(data))["name"], "A Ltd")
        status, _, data = self.request("GET", url, headers={"Cookie":company, **expected})
        self.assertEqual(status, 412)
        self.assertNotIn(b"A Ltd",data)

    def test_large_scoped_payload_negotiates_browser_and_fallback_encodings(self):
        cookie = self.activate("company")
        path = "/qr/company/report?company=public-id"
        report = {"name":"Example", "hires":[], "asat":"", "history":["Private example"]*400}
        with patch.object(qr_reports, "company", return_value=report):
            def read(accept):
                return self.request("GET", path, headers={"Cookie": cookie, "Accept-Encoding": accept})
            _, headers, raw = read("identity")
            self.assertNotIn("Content-Encoding", headers)
            for accept in ("gzip", "br;q=0,gzip", "br;q=.5,gzip;q=1"):
                status, headers, content = read(accept)
                self.assertEqual((status, headers.get("Content-Encoding")), (200,"gzip"))
                self.assertEqual(gzip.decompress(content), raw)
            if report_delivery.brotli is not None:
                status, headers, content = read("gzip, deflate, br, zstd")
                self.assertEqual((status, headers.get("Content-Encoding")), (200, "br"))
                self.assertEqual(headers["Cache-Control"],"no-store")
                self.assertIn("Accept-Encoding",headers["Vary"])
                self.assertEqual(report_delivery.brotli.decompress(content), raw)
            with patch.object(report_delivery,"brotli",None):
                self.assertEqual(gzip.decompress(read("br,gzip")[2]), raw)
                self.assertEqual(read("br")[2], raw)
            self.assertEqual(self.request("GET",path,headers={"Accept-Encoding":"br,gzip"})[0],403)

    def test_worker_lookup_during_failed_multi_file_publish_reads_rolled_back_selection(self):
        import rebuild
        from threading import Event
        from test_qr_reports import ScopedReports
        fixture = ScopedReports()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.dir = self.root
        fixture.save()
        html = self.root / "report.html"
        html.write_text("published")
        cookie = self.activate("personal")
        staged = self.root / "next-facts"
        staged.write_text(json.dumps({**fixture.facts, "hires":[]}))
        next_html = self.root / "next-html"
        next_html.write_text("pending publication")
        ready = [("qr-report-data.json", staged), ("report.html", next_html)]
        renamed, proceed, reading = Event(), Event(), Event()
        replace = os.replace
        def pause_publish(src, dst):
            if src == next_html:
                renamed.set()
                if not proceed.wait(4):
                    raise RuntimeError("Test rendezvous timed out")
                raise OSError("injected publication failure")
            return replace(src,dst)
        def read():
            reading.set()
            return self.post("/qr/personal/report", {"barcode": fixture.person["barcode"]},
                             cookie, **{"X-QR-Refresh":"1"})
        with patch.object(rebuild.os, "replace", side_effect=pause_publish), ThreadPoolExecutor(2) as pool:
            publishing = pool.submit(rebuild.publish_outputs, ready, self.root)
            try:
                self.assertTrue(renamed.wait(4))
                selected = pool.submit(read)
                self.assertTrue(reading.wait(4))
                with self.assertRaises(TimeoutError):
                    selected.result(timeout=.1)
            finally:
                proceed.set()
            with self.assertRaisesRegex(OSError,"injected"):
                publishing.result(timeout=4)
            status, _, data = selected.result(timeout=4)
        self.assertEqual((status, json.loads(data)["hire_count"]), (200,1))

    def test_static_revalidation_checks_scope_and_refreshes_replaced_fonts(self):
        cookie = self.activate("personal")
        path = "/qr/personal/Inter-Regular.ttf"
        font = self.root / "job" / "kit" / "_fonts" / "Inter-Regular.ttf"
        font.parent.mkdir(parents=True, exist_ok=True)
        font.write_bytes(b"First font" * 100)
        headers = {"Cookie": cookie, "Accept-Encoding": "gzip"}
        status, response, body = self.request("GET", path, headers=headers)
        self.assertEqual((status, gzip.decompress(body)), (200, font.read_bytes()))
        self.assertEqual(response["Cache-Control"], "private, no-cache")
        self.assertEqual(response["Vary"], "Accept-Encoding")
        validator = {"If-None-Match": response["ETag"]}
        self.assertEqual(self.request("GET", path, headers=validator)[0], 403)
        status, _, body = self.request("GET", path, headers={**headers, **validator})
        self.assertEqual((status, body), (304, b""))
        self.assertEqual(self.request("GET", path, headers={"Cookie": cookie})[2], font.read_bytes())
        replacement = font.with_suffix(".new")
        replacement.write_bytes(b"Other font" * 100)
        replacement.replace(font)
        status, response, body = self.request("GET", path, headers={**headers, **validator})
        self.assertEqual((status, gzip.decompress(body)), (200, font.read_bytes()))
        self.assertNotEqual(response["ETag"], validator["If-None-Match"])

    def test_persistent_invitations_and_portal_session_isolation(self):
        self.assertEqual(self.request("GET", "/qr/company/enter")[0], 200)
        self.assertFalse((self.root / qr_access.KEY_FILE).exists())
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: qr_access.entry_url(self.root, "company"), range(8)))
        self.assertEqual(len(set(results)), 1)
        self.assertEqual(os.stat(self.root / qr_access.KEY_FILE).st_mode & 0o777, 0o600)
        company_url = urlsplit(results[0])
        self.assertNotEqual(results[0], qr_access.entry_url(self.root, "personal"))
        err = self.post("/qr/personal/enter", {"token": company_url.fragment})
        self.assertEqual(err[0], 403)
        self.assertNotIn("Set-Cookie", err[1])
        company_cookie = self.activate("company")
        # An existing staff session still grants access on its own normal portal pages.
        staff_cookie = "s=" + server._session("testmanager")
        self.assertEqual(self.request("GET", "/upload", headers={"Cookie": staff_cookie})[0], 200)
        self.assertEqual(self.request("GET", "/qr/company/companies", headers={"Cookie": staff_cookie})[0], 403)
        self.assertEqual(self.request("GET", "/upload", headers={"Cookie": company_cookie})[0], 303)
        self.assertEqual(self.post("/qr/personal/report", {"barcode": "SAMPLE"}, company_cookie)[0], 403)
        self.assertEqual(self.post("/qr/personal/report", {"barcode": "SAMPLE"}, company_cookie + "; " + staff_cookie)[0], 403)
        (self.root / qr_access.KEY_FILE).write_bytes(b"invalid")
        self.assertEqual(self.request("GET", "/qr/company/companies", headers={"Cookie": company_cookie})[0], 503)
        self.assertEqual((self.root / qr_access.KEY_FILE).read_bytes(), b"invalid")

    def test_staff_posters_job_scope_and_hidden_private_data(self):
        # Mock only the image renderer, so HTTP/auth tests do not require binary image dependencies.
        with patch.object(qr_access, "_png", return_value=b"image") as image:
            url = "/upload/report-qr/personal.png"
            self.assertEqual(self.request("GET", url)[0], 303)
            self.assertEqual(self.request("GET", url, "client")[0], 403)
            self.assertEqual(self.request("GET", url, "store", headers={"Host":"other.test"})[0], 200)
            target = image.call_args.args[0]
            self.assertEqual(urlsplit(target).hostname, "mmg-report-production.up.railway.app")
            for path in ("/qr-report-data.json", "/qr-identities.json", "/" + qr_access.KEY_FILE):
                self.assertEqual(self.request("GET", path)[0], 404)
            (self.root / "job/kit/JOB.txt").write_text("customer: Other")
            self.assertEqual(self.request("GET", url, "store")[0], 404)
            self.assertEqual(self.request("GET", "/qr/personal/enter")[0], 404)

    def test_bundled_live_barcode_reader_is_only_available_in_personal_scope(self):
        personal = self.activate("personal")
        company = self.activate("company")
        self.assertEqual(self.request("GET", "/qr/personal/badge_zxing.js")[0], 403)
        self.assertEqual(self.request("GET", "/qr/company/badge_zxing.js", headers={"Cookie": company})[0], 404)
        code, headers, library = self.request("GET", "/qr/personal/badge_zxing.js", headers={"Cookie": personal})
        self.assertEqual(code, 200)
        self.assertIn("javascript", headers["Content-Type"])
        self.assertIn(b"@zxing/library 0.23.0", library[:100])
        with patch.object(qr_roster, "status", return_value={"linked": 1}):
            status, _, shell = self.request("GET", "/qr/personal/", headers={"Cookie": personal})
            self.assertEqual(status, 200)
            self.assertIn(b"Scan or enter your assigned barcode number", shell)
            self.assertIn(b">Scan barcode</button>", shell)
            self.assertNotIn(b'type="file"', shell)

    def test_personal_setup_has_no_worker_lookup_until_a_roster_is_linked(self):
        cookie = self.activate("personal")
        text = b"Worker barcode access is being set up. Please ask the tool store."
        status, _, page = self.request("GET", "/qr/personal/", headers={"Cookie": cookie})
        self.assertEqual(status, 200)
        self.assertIn(text, page)
        self.assertNotIn(b'id="identity"', page)
        self.assertNotIn(b'id="camera"', page)
        with patch.object(qr_reports, "personal") as lookup:
            for url in ("/qr/personal/report", "/qr/personal/report.pdf"):
                code, _, body = self.post(url, {"barcode": "0001"}, cookie)
                self.assertEqual((code, json.loads(body)), (503, {"error": text.decode()}))
            lookup.assert_not_called()
        with patch.object(qr_roster, "status", side_effect=AssertionError("private roster read from company shell")):
            company = self.activate("company")
            code, _, html = self.request("GET", "/qr/company/", headers={"Cookie": company})
            self.assertEqual(code, 200)
            self.assertNotIn(text, html)

    def test_worker_report_strips_only_outer_spaces_and_guides_unmatched_badges(self):
        cookie = self.activate("personal")
        badge = "00-aA  7"
        with patch.object(qr_roster, "status", return_value={"linked": 1}), \
             patch.object(qr_reports, "personal", return_value=None) as lookup:
            for path in ("/qr/personal/report", "/qr/personal/report.pdf"):
                with self.subTest(path=path):
                    status, _, body = self.post(path, {"barcode": "  " + badge + " "}, cookie)
                    self.assertEqual(status, 404)
                    self.assertIn("number printed on your badge", json.loads(body)["error"])
                    self.assertIn("tool store", json.loads(body)["error"])
                    self.assertNotIn(badge, json.loads(body)["error"])
                    lookup.assert_called_once_with(str(self.root), badge)
                    lookup.reset_mock()
            for invalid in ("   ", "00-aA\t", "\r00-aA", "\u00a000-aA", "00\x007"):
                with self.subTest(invalid=invalid):
                    self.assertEqual(self.post("/qr/personal/report", {"barcode": invalid}, cookie)[0], 400)
            lookup.assert_not_called()
        token = urlsplit(qr_access.entry_url(self.root, "personal")).fragment
        self.assertEqual(self.post("/qr/personal/enter", {"token": " " + token})[0], 403)

    def test_return_list_requires_company_scope_and_the_selected_stock_revision(self):
        c, p = self.activate("company"), self.activate("personal")
        url = "/qr/company/returns.pdf?company=example"
        report = {"kind":"company", "name":"Example", "return_list_revision":"abc",
                  "asat":"2026-11-28T11:00", "return_groups":[]}
        self.assertEqual(self.request("GET", url, headers={"Cookie":p})[0], 403)
        self.assertEqual(self.request("GET", "/qr/personal/returns.pdf", headers={"Cookie":p})[0], 404)
        with patch.object(qr_reports, "company", return_value=report) as get:
            self.assertEqual(self.request("GET", url, headers={"Cookie":c,"If-Match":'"old"'})[0], 412)
            status, hdr, body = self.request("GET", url, headers={"Cookie":c,"If-Match":'"abc"'})
            self.assertEqual((status, hdr["Content-Type"], hdr["Cache-Control"]), (200, "application/pdf", "no-store"))
            self.assertTrue(body.startswith(b"%PDF-"))
            get.assert_called_with(str(self.root),"example")

    def test_only_selected_company_and_exact_personal_barcode_are_forwarded(self):
        c, p = self.activate("company"), self.activate("personal")
        ch = {"Cookie": c}
        self.enterContext(patch.object(qr_roster, "status", return_value={"linked": 1}))
        with patch.object(qr_reports, "companies", return_value={"companies":[{"id":"example","name":"Example Inc"}]}), \
             patch.object(qr_reports, "company", return_value={"kind":"company","name":"Example Inc"}) as company, \
             patch.object(qr_reports, "personal", return_value={"kind":"person","name":"Example Worker"}) as personal:
            status, headers, body = self.request("GET", "/qr/company/companies", headers=ch)
            self.assertEqual((status, json.loads(body)["companies"][0]["id"]), (200, "example"))
            self.assertEqual((headers["Cache-Control"], headers["Referrer-Policy"]), ("no-store", "no-referrer"))
            self.assertEqual(self.request("GET", "/qr/company/report?company=example", headers=ch)[0],200)
            company.assert_called_once_with(str(self.root),"example")
            self.assertEqual(self.request("GET", "/qr/company/report?name=Example", headers=ch)[0],400)
            self.assertEqual(self.request("GET", "/qr/personal/companies", headers={"Cookie":p})[0],404)
            self.assertEqual(self.request("GET", "/qr/personal/report?barcode=0001", headers={"Cookie":p})[0],404)
            self.assertEqual(self.post("/qr/personal/report", {"barcode":"0001","name":"Other"},p)[0],400)
            self.assertEqual(self.post("/qr/personal/report", {"barcode":"0001"},p, **{"X-Portal":""})[0],403)
            self.assertEqual(self.post("/qr/personal/report", {"barcode":"0001"},p)[0],200)
            personal.assert_called_once_with(str(self.root),"0001")
            personal.return_value = None
            for i in range(11):
                self.assertEqual(self.post("/qr/personal/report", {"barcode":str(i)},p)[0],404)
            status, hdr, _ = self.post("/qr/personal/report.pdf", {"barcode":"0001"},p)
            self.assertEqual((status, hdr["Retry-After"]), (429,"60"))
            # Ordinary company reports have an independent budget.
            self.assertEqual(self.request("GET", "/qr/company/report?company=example", headers=ch)[0],200)
