"""Check the opt-in mobile report story with local synthetic records."""
import shutil
import sys
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
import qr_reports
import qr_views
from test_qr_reports import ScopedReports


def check(browser, fixture, personal):
    scope = "personal" if personal else "company"
    companies = qr_reports.companies(fixture.dir)
    cid = companies["companies"][0]["id"]
    badge = fixture.person["barcode"]
    report = qr_reports.personal(fixture.dir, badge) if personal else qr_reports.company(fixture.dir, cid)
    stats = report["returns"] if personal else report["return_rating"]
    stats.update(score=None if personal else 4.5, same_shift=3 if personal else 7, rating_eligible=3 if personal else 8)
    if personal:
        report["store_frequency"] = dict(active_days=3, mean_gap_days=2.5, last_at="2026-11-26T05:59")
    else:
        report["return_groups"][0]["store_frequency"] = dict(active_days=1, mean_gap_days=None, last_at="2026-11-26T05:59")
        report["return_groups"][1]["store_frequency"] = dict(active_days=2, mean_gap_days=1, last_at="2026-11-26T05:59")
        report["return_groups"][0]["return_rating"]=dict(score=2.5,rating_eligible=8,same_shift=3)
        report["return_groups"][1].pop("return_rating",None)
    chapter = report["story"][0]
    chapter["coverage"]["transaction_periods"] = [
        {"start": "2026-11-24T05:00:00", "end": "2026-11-28T04:59:59"}]
    chapter["activity"] = [dict(date=f"2026-11-{d}", issued=i, returned=r, consumable_units=0, consumable_returns=0)
                           for d, i, r in ((25, 4, 1), (26, 1, 3))]
    report["return_instruction"] = dict(day_shift_date="2026-11-30", night_shift_date="2026-11-30",
        night_finish_date="2026-12-01", day_store_finish="18:00", night_store_finish="06:00",
        timezone="AEST", snapshot_stage="before_final_shifts", late_return_collection_date="2026-12-01")
    context = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    page = context.new_page()
    page.clock.set_fixed_time("2026-11-29T22:00:00Z")
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))

    def route(req):
        url = urlsplit(req.request.url)
        assert url.hostname == "mmg.test"
        leaf = url.path.rsplit("/", 1)[-1]
        if leaf == "preview":
            return req.fulfill(body=qr_views.page(scope, story_preview=True, job_dir=fixture.dir), content_type="text/html")
        if leaf == "companies":
            return req.fulfill(json=companies)
        if leaf == "report":
            return req.fulfill(json=report)
        if leaf == "final_handback.js":
            return req.fulfill(path=APP.parent/"02_Onhire_Report_Kit"/leaf, content_type="text/javascript")
        if leaf.startswith("qr_") and leaf.endswith((".js", ".css")):
            return req.fulfill(path=APP / leaf)
        return req.fulfill(status=404)

    context.route("**/*", route)
    page.goto(f"https://mmg.test/qr/{scope}/preview")
    form = page.locator("#identity")

    def lookup():
        if personal:
            form.fill(badge)
        else:
            form.select_option(cid)
        page.locator("#lookup-form button[type=submit]").click()
        expect(page.locator("#report-heading")).to_have_text(report["name"])

    lookup()
    if personal:
        store_use = page.locator(".worker-identity .store-use-days")
        expect(store_use).to_have_text("Store use recorded on 3 operating days this shutdown · 2.5 days apart on average")
        expect(store_use).to_have_attribute("title", "The operating day starts at 06:00 AEST. Latest recorded activity 26 Nov 2026, 05:59 AEST.")
    else:
        for section in ("#current-holders summary", ".sp-holder-list"):
            expect(page.locator(section + " .store-use-days")).to_have_text([
                "Store use recorded on 1 operating day this shutdown",
                "Store use recorded on 2 operating days this shutdown · 1 day apart on average"
            ], use_inner_text=True)
    expect(page.locator("#current-gear .handback-summary")).to_contain_text("Confirm the current balance")
    expect(page.locator("#current-gear .handback-flag,#current-gear .handback-count")).to_have_count(0)
    rating = page.locator("#name-rating")
    expect(rating.locator(".rating-face")).to_have_count(5)
    expect(rating).to_contain_text("3 of 5" if personal else "4.5 / 5")
    for width in (320, 1440, 3840, 390):
        page.set_viewport_size({"width": width, "height": 844})
        strip = rating.locator("svg").bounding_box()
        assert strip["width"] >= (160 if width < 768 else 200), strip
        assert strip["x"] >= 0 and strip["x"] + strip["width"] <= width, strip
        if not personal:
            assert page.locator(".holder-rating").evaluate_all("""marks=>marks.every(mark=>{
              const box=mark.getBoundingClientRect(), row=mark.closest("summary,.sp-holder").getBoundingClientRect();
              return box.width>0 && box.left>=row.left-1 && box.right<=row.right+1 && box.right<=innerWidth;
            })""")
    if personal:
        expect(rating.locator(".rated")).to_have_count(0)
        expect(rating).to_contain_text("Building return rating")
        expect(rating.locator(".rating-fill")).to_have_count(0)
        assert rating.locator(".rating-face > path").evaluate_all("ns=>ns.every(n=>getComputedStyle(n).fill==='none')")
    else:
        expect(rating.locator(".rated")).to_have_count(5)
        expect(rating.locator(".rated").first).to_have_css("animation-name", "rating-star-arrive")
        expect(rating.locator(".rated").last).to_have_css("animation-iteration-count", "1")
        for selector in ("#current-holders summary .holder-rating",".sp-holder-name .holder-rating"):
            marks=page.locator(selector)
            expect(marks).to_have_count(2)
            expect(marks.first).to_have_accessible_name("2.5 / 5 · Same-shift return rating")
            expect(marks.first.locator(".rating-fill").last).to_have_attribute("width","24")
            expect(marks.last).to_have_accessible_name("Building return rating")
            expect(marks.last.locator(".rating-face")).to_have_count(5)
            expect(marks.last.locator(".rating-fill")).to_have_count(0)
    glow=rating.locator(".rating-glow")
    expect(glow).to_have_css("animation-iteration-count", "infinite")
    expect(glow).to_have_css("animation-play-state", "running")
    levels=glow.evaluate("""e=>{
      const a=e.getAnimations()[0], t=a.effect.getTiming();
      return [1,1.5,2].map(cycle=>{
        a.currentTime=t.delay+cycle*t.duration;
        return Number(getComputedStyle(e).opacity);
      });
    }""")
    assert levels[0] < .05 and levels[1] > (.4 if personal else .85) and levels[2] < .05, levels
    expect(page.locator(".sp-handback summary")).to_contain_text("Day Mon 18:00 · Mon night ends Tue 06:00")
    handback = page.locator(".sp-handback")
    handback.locator("summary").click()
    expect(handback).to_contain_text("leave site")
    expect(handback).to_contain_text("Your company must check it is back.")
    expect(handback).to_contain_text("On Tuesday 1 Dec, the day crew will collect late returns while demobilising.")
    expect(handback).to_contain_text("The shift deadlines still apply.")
    handback.locator("summary").click()
    page.locator(".sp-activity-link").focus()
    page.keyboard.press("Enter")
    trace = page.locator("#sp-gear-activity")
    expect(trace).to_be_focused()
    expect(page.locator(".sp-trace.sp-animating")).to_have_count(1)
    trace.locator(".sp-trace-values summary").click()
    assert trace.locator(".sp-trace-values tbody tr").count() >= 2
    rating.focus()
    page.keyboard.press("Enter")
    expect(page.locator("#return-rating")).to_be_focused()
    expect(glow).to_have_css("animation-play-state","paused")
    if not personal:
        expect(page.locator("#return-rating .rating-glow")).to_have_css("animation-play-state","running")
    assert page.locator("#story-drawer").evaluate("el=>el.open")
    page.locator(".sp-anchor").click()
    expect(page.locator("#current-gear")).to_be_focused()
    page.locator("#reset").click()
    expect(page.locator(".store-use-days")).to_have_count(0)
    expect(page.locator(".sp-feature,.sp-proof,.sp-trace")).to_have_count(0)

    # Only complete consecutive buckets produce a trace. An issue on the
    # morning of one date and an isolated evening event a week later do not.
    chapter["coverage"]["transaction_periods"] = [
        dict(start="2026-11-18T05:00", end="2026-11-18T23:59"),
        dict(start="2026-11-26T15:00", end="2026-11-26T17:00")]
    report["handover"]["shift"] = None
    if personal:
        report.pop("store_frequency", None)
        report["shift_evidence"] = dict(source="roster", shift="night", shift_date="2026-11-30")
    else:
        report["return_groups"][0].pop("store_frequency", None)
        report["return_groups"][1]["holder"]=None
        report["return_groups"][1]["store_frequency"] = dict(active_days=2, last_at="2026-11-26T05:59")
    page.emulate_media(reduced_motion="reduce")
    lookup()
    if personal:
        expect(page.locator(".worker-identity .store-use-days")).to_have_text("Store use frequency unconfirmed")
    else:
        for section in ("#current-holders summary", ".sp-holder-list"):
            expect(page.locator(section + " .store-use-days")).to_have_text("Store use frequency unconfirmed")
        expect(page.locator(".holder-unconfirmed .store-use-days")).to_have_count(0)
    page.evaluate("window.dispatchEvent(new Event('beforeprint'))")
    expect(page.locator("#onhire-print .store-use-days")).to_have_count(0)
    page.evaluate("window.dispatchEvent(new Event('afterprint'))")
    expect(page.locator(".sp-trace,.sp-activity-link")).to_have_count(0)
    expect(page.locator(".sp-motion-pending")).to_have_count(0)
    expect(rating.locator(".rating-face").first).to_have_css("animation-name", "none")
    expect(glow).to_be_hidden()
    page.emulate_media(reduced_motion="no-preference", forced_colors="active")
    expect(glow).to_be_hidden()
    page.emulate_media(media="print", forced_colors="none")
    expect(glow).to_be_hidden()
    page.emulate_media(media="screen", reduced_motion="reduce")
    if personal:
        confirmed = page.locator(".sp-confirmed")
        expect(confirmed).to_contain_text("1 Dec 06:00 AEST")
        confirmed.locator("summary").click()
        expect(confirmed).to_contain_text("before you leave site")
        expect(confirmed).to_contain_text("late returns")
    else:
        expect(page.locator(".holder-unconfirmed")).to_have_count(1)
        expect(page.locator(".holder-unconfirmed .holder-rating")).to_have_count(0)
        expect(page.locator(".sp-holder-name .holder-rating")).to_have_count(1)
    assert not errors, errors
    context.close()


if __name__ == "__main__":
    fixture = ScopedReports()
    fixture.setUp()
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch(executable_path=shutil.which("chromium"))
            for individual in (True, False):
                check(b, fixture, individual)
            b.close()
    finally:
        fixture.doCleanups()
    print("Worker and company preview checks passed")
