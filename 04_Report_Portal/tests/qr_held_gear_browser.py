"""Verify age warnings against the selected rental snapshot in both QR report layouts."""
import shutil
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

from qr_story_preview_browser import APP, ScopedReports, qr_reports, qr_views


def check(browser, fixture, personal, preview):
    scope = "personal" if personal else "company"
    companies = qr_reports.companies(fixture.dir)
    company = companies["companies"][0]["id"]
    badge = fixture.person["barcode"]
    report = qr_reports.personal(fixture.dir, badge) if personal else qr_reports.company(fixture.dir, company)
    # One older item, one exactly 24 hours, a missing time and recent stock. Leave the precise
    # source bit absent to exercise previously published reports at the minute boundary.
    rows = [dict(item=f"GEAR-{i:02}", date="2026-11-27", time=("05:29", "05:30", None)[i] if i < 3 else "18:00",
                 holder="Other Worker" if i == 12 else "Alex Smith", name="Battery") for i in range(13)]
    if personal:
        rows.pop()
    report["asat"] = report["coverage"]["rental_asat"] = "2026-11-28T05:30"
    report["hires"] = [dict(name="Battery", count=len(rows), items=rows)]
    report["hire_count"] = len(rows)
    if not personal:
        report["return_groups"] = [dict(holder=h, items=[a for a in rows if a["holder"] == h])
                                   for h in ("Alex Smith", "Other Worker")]
    ctx = browser.new_context(viewport={"width": 390 if preview else 1440, "height": 900})
    try:
        page = ctx.new_page()
        failures = []
        page.on("pageerror", lambda exc: failures.append(str(exc)))

        def serve(route):
            path = urlsplit(route.request.url).path
            leaf = path.rsplit("/", 1)[-1]
            if leaf == "fixture":
                return route.fulfill(body=qr_views.page(scope, story_preview=preview, job_dir=fixture.dir), content_type="text/html")
            if leaf == "companies":
                return route.fulfill(json=companies)
            if leaf == "report":
                return route.fulfill(json=report)
            if leaf == "final_handback.js":
                return route.fulfill(path=APP.parent / "02_Onhire_Report_Kit" / leaf)
            if leaf.startswith("qr_") and leaf.endswith((".css", ".js")):
                return route.fulfill(path=APP / leaf)
            return route.fulfill(status=404)

        ctx.route("**/*", serve)
        page.goto(f"https://mmg.test/qr/{scope}/fixture")

        def lookup():
            field = page.locator("#identity")
            field.fill(badge) if personal else field.select_option(company)
            page.locator("#lookup-form button[type=submit]").click()
            expect(page.locator("#report-heading")).to_have_text(report["name"])

        lookup()
        flagged = page.locator(".qr-hold-item")
        expect(flagged).to_have_count(1)
        expect(flagged).to_contain_text("GEAR-00")
        expect(flagged).to_contain_text("Held over 24 hours")
        if personal:
            name = page.locator(".worker-identity")
            expect(name.locator(".qr-hold-note")).to_have_text("1 asset held over 24 hours")
            frame = page.locator("#current-gear")
        else:
            frame = page.locator("#current-holders > .qr-hold-frame")
            expect(frame.locator("summary")).to_contain_text("Alex Smith")
            expect(page.locator("#current-holders > .qr-hold-frame")).to_have_count(1)
            if preview:
                expect(page.locator(".sp-holder-name.qr-hold-frame")).to_contain_text("Alex Smith")
        frame.scroll_into_view_if_needed()
        page.wait_for_function("(e)=>getComputedStyle(e,'::before').animationName==='qr-held-gear-pulse'",
                               arg=frame.element_handle())
        page.emulate_media(reduced_motion="reduce")
        assert frame.evaluate("e=>getComputedStyle(e,'::before').animationName") == "none"
        expect(frame.locator(".qr-hold-note").first).to_be_visible()
        page.locator(".gear-find-toggle").click()
        page.locator("#gear-query").fill("GEAR-01")
        expect(frame.locator(".qr-hold-note").first).not_to_be_visible()
        page.locator("#gear-query").fill("")
        expect(frame.locator(".qr-hold-note").first).to_have_text("1 asset held over 24 hours")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.locator("#reset").click()
        expect(page.locator(".qr-hold-frame")).to_have_count(0)
        rows[0]["time"] = "05:30"
        lookup()
        expect(page.locator(".qr-hold-frame, .qr-hold-item")).to_have_count(0)
        assert not failures, failures
    finally:
        ctx.close()


if __name__ == "__main__":
    fixture = ScopedReports()
    fixture.setUp()
    try:
        with sync_playwright() as driver:
            browser = driver.chromium.launch(executable_path=shutil.which("chromium"))
            for personal in (True, False):
                for preview in (True, False):
                    check(browser, fixture, personal, preview)
            browser.close()
    finally:
        fixture.doCleanups()
    print("Verified mixed-age QR reports on phone and desktop, filtering, reduced motion and reset")
