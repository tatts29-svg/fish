"""Run manually with Playwright and Chromium: python tests/qr_privacy_browser.py.

Exercises the real scoped report UI with synthetic SiteIQ data and a controlled
browser clock. No credentials, production report, or external services are used.
"""
from io import BytesIO
import os
from pathlib import Path
import shutil
import sys
from urllib.parse import parse_qs, urlsplit

from pypdf import PdfReader
from playwright.sync_api import expect, sync_playwright

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from test_qr_reports import ScopedReports
import qr_access
import qr_reports
import qr_views


def exercise(browser, scope, fixture):
    ctx = browser.new_context(viewport={"width":390,"height":844}, reduced_motion="reduce")
    page = ctx.new_page()
    page.clock.install(time="2026-11-29T19:59:00Z")
    supplied = []
    errors = []
    downloads = []
    page.on("download",lambda download: downloads.append(download.suggested_filename))
    page.on("pageerror",lambda error: errors.append(str(error)))
    choices = qr_reports.companies(fixture.dir)
    badge = fixture.person["barcode"]
    company_id = choices["companies"][0]["id"]
    report = qr_reports.personal(fixture.dir,badge) if scope == "personal" else qr_reports.company(fixture.dir, company_id)
    base = f"https://example.test/qr/{scope}/"
    def route(r):
        parsed = urlsplit(r.request.url)
        name = parsed.path.split("/")[-1]
        assert parsed.hostname == "example.test"
        assert badge not in r.request.url
        if parsed.path in ("/mobile/mygear-mmg-16.png", "/mobile/mygear-mmg-32.png", "/mobile/mygear-mmg-180.png"):
            return r.fulfill(path=APP/"mobile"/name,content_type="image/png")
        if parsed.path == "/before":
            return r.fulfill(body="<p>Previous page</p>", content_type="text/html")
        if name == "enter.js":
            return r.fulfill(body=qr_access.ENTER_JS, content_type="text/javascript")
        if name == "enter":
            if r.request.method == "GET":
                return r.fulfill(body=qr_access.invitation(scope, fixture.dir), content_type="text/html",
                                 headers={"Content-Security-Policy":qr_access.CSP})
            cookie = qr_access._exchange(fixture.dir, scope, r.request.post_data_json["token"])
            return r.fulfill(status=200 if cookie else 403, headers={"Set-Cookie":cookie} if cookie else {}, body="")
        if not name:
            assert qr_access._session(fixture.dir, scope, r.request.all_headers().get("cookie", ""))
            return r.fulfill(body=qr_views.page(scope,job_dir=fixture.dir),content_type="text/html",
                             headers={"Content-Security-Policy":qr_access.CSP})
        if name == "final_handback.js":
            return r.fulfill(path=APP.parent/"02_Onhire_Report_Kit"/name, content_type="text/javascript")
        if name in ("qr_report.js","qr_report.css","qr_motion.js","qr_direction.css","qr_item_query.css","qr_item_query.js","qr_handover.css","qr_handover.js","qr_store_story.js"):
            return r.fulfill(path=APP/name,content_type="text/javascript" if name.endswith(".js") else "text/css")
        if name == "companies":
            return r.fulfill(json=choices)
        if name == "report":
            if scope == "personal":
                assert r.request.post_data_json == {"barcode": badge}
            supplied.append(r.request.method)
            return r.fulfill(json=report)
        if name == "report.pdf":
            return r.fulfill(body=b"%PDF-1.7\nTest file\n%%EOF",content_type="application/pdf")
        raise AssertionError(parsed.path)
    ctx.route("**/*",route)
    # Reopening the poster in an existing invitation tab is a fragment-only navigation.
    entry = ctx.new_page()
    entrance = base + "enter"
    entry.goto(entrance)
    expect(entry.locator("main.entry")).to_have_attribute("aria-busy", "false")
    other_scope = "company" if scope == "personal" else "personal"
    for poster_scope, expected_status in ((other_scope, 403), (scope, 200)):
        fragment = urlsplit(qr_access.entry_url(fixture.dir, poster_scope)).fragment
        with entry.expect_response(lambda res: res.url == entrance and res.request.method == "POST", timeout=4000) as exchange:
            entry.goto(entrance + "#" + fragment)
        assert exchange.value.status == expected_status
        if expected_status == 403:
            expect(entry.locator("main.entry")).to_have_attribute("aria-busy", "false")
            assert entry.url == entrance
    expect(entry).to_have_url(base)
    expect(entry.locator("#identity")).to_be_visible()
    assert entry.evaluate("localStorage.length + sessionStorage.length") == 0
    entry.close()
    page.goto("https://example.test/before")
    field = page.locator("#identity")
    if scope == "personal":
        # A badge reader may send Enter as soon as the form is painted.
        # Hold the lookup script to reproduce a slow connection.
        pending = []
        page.route("**/qr_report.js", lambda request: pending.append(request))
        page.goto(base, wait_until="commit")
        submit = page.locator("#lookup-form [type=submit]")
        expect(submit).to_be_disabled()
        field.fill(badge)
        field.press("Enter")
        expect(field).to_have_value(badge)
        assert page.url == base and not supplied
        pending.pop().fulfill(path=APP/"qr_report.js", content_type="text/javascript")
        page.unroute("**/qr_report.js")
        expect(submit).to_be_enabled()
    else:
        page.goto(base)
    def choose():
        if scope == "personal":
            field.fill(" " + badge + " ")
        else:
            field.select_option(company_id)
    def open_report():
        choose()
        page.locator("#lookup-form button[type=submit]").click()
        expect(page.locator("#report-heading")).to_have_text(report["name"])
        if scope == "personal":
            expect(page.locator("#assigned-number")).to_have_text("Badge no. " + badge)
        else:
            assert not page.locator("#assigned-number").count()
    def cleansed():
        expect(page.locator("#report")).to_be_hidden()
        expect(page.locator("#onhire-print")).to_have_count(0)
        expect(field).to_have_value("")
        if scope == "personal":
            expect(page.locator("#assigned-number")).to_be_hidden()
            expect(page.locator("#assigned-number")).to_be_empty()
        for selector in ("#report-heading","#hero-count","#story-body","#report-body","#section-nav","#report-subtitle","#send-status","#name-rating","#direction-instrument","#direction-strap","#person-shift","#worker-shift-evidence"):
            assert not page.locator(selector).inner_html(), selector
        assert not page.locator("dialog[open]").count() and not urlsplit(page.url).fragment
        assert page.evaluate("localStorage.length + sessionStorage.length") == 0
        expect(page.locator("#clear-entry")).to_be_hidden()
        assert not page.locator("#email-draft").get_attribute("href")
    open_report()
    expect(page.locator(".handback-summary")).to_have_count(0)
    page.clock.fast_forward(61_000)
    expect(page.locator(".handback-summary")).to_contain_text("Confirm the current balance")
    expect(page.locator("#current-gear")).not_to_contain_text("Issued before the final shifts")
    expect(page.locator(".handback-flag,.handback-count,.handback-priority")).to_have_count(0)
    selector = "#person-shift" if scope == "personal" else "#current-holders > details > summary"
    shift_badge = page.locator(selector+" .worker-shift-badge").first
    expect(shift_badge).to_have_text("Day shift")
    shift_badge.focus()
    shift_badge.press("Enter")
    expect(page.locator("#worker-shift-dialog")).to_be_visible()
    expect(page.locator("#worker-shift-evidence")).to_contain_text("05:30 to 17:30")
    expect(page.locator("#worker-shift-evidence")).to_contain_text("06:00 and 18:00")
    page.keyboard.press("Escape")
    expect(page.locator("#worker-shift-dialog")).to_be_hidden()
    if scope == "company":
        assert page.locator("#current-holders > details").first.evaluate("e=>e.open")
    expect(page.locator("#story-body")).to_be_hidden()
    first_row=page.locator("#current-gear .holding-assets tbody tr").first
    expect(first_row).to_be_visible()
    expect(first_row.locator(".holding-age")).to_have_text("2 days on hire · over 24h")
    expect(first_row.locator(".holding-age")).to_have_attribute("data-band","extended")
    window=page.locator("#current-gear .final-return-window")
    expect(window).to_contain_text("Final shift returns · AEST")
    expect(window).to_contain_text("Day shift ends Mon 30 Nov, 18:00")
    expect(window).to_contain_text("Mon 30 Nov night shift ends Tue 1 Dec, 06:00")
    assert first_row.evaluate("row=>row.getBoundingClientRect().bottom<=innerHeight")
    handback=window.locator(".return-site-instructions")
    handback.locator("summary").click()
    expect(handback).to_contain_text("leave site")
    expect(handback).to_contain_text("Your company must check it is back.")
    expect(handback).to_contain_text("day crew will collect late returns while demobilising")
    handback.locator("summary").click()
    page.locator("#email").click()
    draft=page.locator("#email-draft")
    expect(draft).to_be_visible()
    body=parse_qs(urlsplit(draft.get_attribute("href")).query)["body"][0]
    for wording in ("Your company must check it is back.", "Monday 30 Nov night shift ends Tuesday 1 Dec",
                    "day crew will collect late returns while demobilising", "The shift deadlines still apply."):
        assert wording in body, wording
    page.locator("#close-dialog").click()
    page.locator("#story-drawer > summary").click()
    entries = page.evaluate("history.length")
    page.locator('#section-nav a[href="#past-chapters"]').click()
    assert urlsplit(page.url).fragment == "past-chapters"
    assert page.evaluate("history.length") == entries
    page.locator("#finish-report").click()
    cleansed()
    expect(page.locator("#message")).to_have_text("Screen cleared.")
    page.go_back()
    assert page.url.endswith("/before")
    page.go_forward()
    cleansed()
    # Keyboard/reading interaction at minute three extends the deadline.
    open_report()
    page.clock.fast_forward(180_000)
    page.keyboard.press("Tab")
    page.clock.fast_forward(185_000)
    expect(page.locator("#idle-dialog")).to_be_hidden()
    page.clock.fast_forward(56_000)
    expect(page.locator("#keep-open")).to_be_focused()
    page.locator("#keep-open").click()
    page.clock.fast_forward(239_000)
    expect(page.locator("#idle-dialog")).to_be_hidden()
    page.clock.fast_forward(2_000)
    expect(page.get_by_role("alertdialog")).to_be_visible()
    page.clock.fast_forward(60_000)
    cleansed()
    expect(page.locator("#message")).to_contain_text("5 minutes")
    # A submitted print remains available while the native print UI is active.
    open_report()
    # The operating system's print command must print all current assets, even if
    # the holder list is filtered or the story is open. An oversized story catches
    # accidental pagination of unrelated content.
    page.locator("#story-drawer").evaluate("""drawer => {
        drawer.open = true;
        const note = document.createElement('p');
        note.textContent = 'HISTORICAL-SENTINEL '.repeat(12000);
        drawer.append(note);
    }""")
    page.locator("#current-gear .gear-entry").first.evaluate("entry => entry.classList.add('gear-omit')")
    doc = PdfReader(BytesIO(page.pdf(prefer_css_page_size=True, display_header_footer=False)))
    assert len(doc.pages) == 1
    text = " ".join(doc.pages[0].extract_text().split())
    assert report["name"] in text and "on-hire report" in text.lower(), text
    assert "HISTORICAL-SENTINEL" not in text and "Shutdown story" not in text
    for tool in report["hires"]:
        for asset in tool["items"]:
            ref = (asset.get("mmg_barcode") or "MMG reference not recorded"
                   if asset.get("mmg_owned") or asset.get("mmg_barcode") else asset["item"])
            assert ref in text, ref
            assert tool["name"] in text, tool["name"]
    assert page.locator("#story-drawer").evaluate("el => el.open")
    expect(page.locator("#onhire-print")).to_have_count(0)
    # Both labelled Print buttons invoke the same native print lifecycle.
    page.evaluate("window.print=()=>dispatchEvent(new Event('beforeprint'))")
    for selector in (["#print", "#print-returns"] if scope == "company" else ["#print"]):
        page.locator(selector).click()
        expect(page.locator("#onhire-print tbody tr")).to_have_count(sum(len(g["items"]) for g in report["hires"]))
        if scope == "personal":
            expect(page.locator("#onhire-print header .store-use-days")).to_have_count(1)
            expect(page.locator("#onhire-print tbody .store-use-days")).to_have_count(0)
        else:
            named = [g for g in report["return_groups"] if g["holder"] and g.get("store_frequency")]
            expect(page.locator("#onhire-print tbody .store-use-days")).to_have_count(len(named))
        eligible = sum(a["held_over_24h"] for g in report["hires"] for a in g["items"])
        assert sum("*" in s for s in page.locator("#onhire-print tbody td:last-child").all_text_contents()) == eligible
        assert ("* Held over 24 hours" in page.locator("#onhire-print .print-count").inner_text()) == bool(eligible)
        expect(page.locator("#onhire-print")).not_to_contain_text("†")
        expect(page.locator("#onhire-print")).not_to_contain_text("Issued before the final shifts")
        expect(page.locator("#onhire-print header")).to_contain_text("Confirm current holdings")
        # A closing note after a full table can force an extra sheet without any assets.
        expect(page.locator("#onhire-print > table:last-child")).to_have_count(1)
        expect(page.locator("#onhire-print header")).to_contain_text("Andrew Fisher")
        page.evaluate("window.dispatchEvent(new Event('afterprint'))")
    page.evaluate("window.dispatchEvent(new Event('beforeprint'))")
    page.clock.fast_forward(315_000)
    expect(page.locator("#report-heading")).to_have_text(report["name"])
    page.evaluate("window.dispatchEvent(new Event('afterprint'))")
    page.clock.fast_forward(241_000)
    expect(page.locator("#idle-dialog")).to_be_visible()
    page.locator("#finish-idle").click()
    cleansed()
    # Simulate a suspended background that did not run its timer callbacks.
    open_report()
    page.evaluate("Object.defineProperty(document,'hidden',{get:()=>true,configurable:true});document.dispatchEvent(new Event('visibilitychange'))")
    page.evaluate("Date.now=(()=>{const real=Date.now;return ()=>real()+301000})()")
    page.evaluate("delete document.hidden;document.dispatchEvent(new Event('visibilitychange'))")
    cleansed()
    # Hold a report response and then a PDF response. Neither may repopulate a
    # cleared tab, start a deferred download, or leave the prepared email UI.
    page.evaluate("""() => {
        const real=window.fetch.bind(window);
        window.hold = name => {
          window.fetch = (input, opts) => {
            if (String(input).split('?')[0]!==name) return real(input, opts);
            return new Promise(resolve => {
              window.resume = () => resolve(name === 'report' ? Response.json(window.testReport)
                                      : new Response('%PDF-1.7\\n%%EOF'));
              window.heldSignal = opts.signal;
            });
          };
        };
    }""")
    page.evaluate("(r)=>{window.testReport=r;window.hold('report')}",report)
    choose()
    page.locator("#lookup-form button[type=submit]").click()
    page.locator("#clear-entry").click()
    assert page.evaluate("window.heldSignal.aborted")
    page.evaluate("window.resume()")
    cleansed()
    page.evaluate("window.hold('report.pdf')")
    open_report()
    page.locator("#email").click()
    expect(page.locator("#send-dialog")).to_be_visible()
    page.clock.fast_forward(301_000)
    assert page.evaluate("window.heldSignal.aborted")
    page.evaluate("window.resume()")
    cleansed()
    open_report()
    page.locator("#save").click()
    page.locator("#reset").click()
    assert page.evaluate("window.heldSignal.aborted")
    page.evaluate("window.resume()")
    cleansed()
    assert not downloads
    if scope == "personal":
        page.evaluate("""() => {navigator.mediaDevices.getUserMedia = async () => {
            throw new DOMException("Camera unavailable", "NotAllowedError");
        }}""")
        page.locator("#camera").focus()
        page.keyboard.press("Enter")
        expect(page.locator("#message")).to_contain_text("Camera unavailable")
        expect(field).to_be_focused()
        expect(page.locator("#scan-box")).to_be_hidden()
        page.keyboard.type(badge)
        expect(field).to_have_value(badge)
        page.locator("#clear-entry").click()
        cleansed()
        # Close while permission is pending: when the media device becomes
        # available its tracks must stop without restoring the retired preview.
        page.evaluate("""() => {
            navigator.mediaDevices.getUserMedia = () => new Promise(resolve => {
                window.grantCamera = () => {
                    window.stream = document.createElement("canvas").captureStream();
                    resolve(window.stream);
                }
            });
        }""")
        page.locator("#camera").click()
        page.locator("#clear-entry").click()
        page.evaluate("window.grantCamera()")
        assert page.evaluate("window.stream.getTracks().every(t=>t.readyState==='ended')")
        expect(page.locator("#scan-box")).to_be_hidden()
        cleansed()
    # The browser cache restore path must also discard partially entered data.
    choose()
    page.evaluate("window.dispatchEvent(new PageTransitionEvent('pagehide',{persisted:true}));window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true}))")
    cleansed()
    assert not errors, errors
    assert supplied
    ctx.close()


if __name__ == "__main__":
    fixture = ScopedReports()
    fixture.setUp()
    fixture.facts["return_instruction"] = {
        "day_shift_date":"2026-11-30", "night_shift_date":"2026-11-30", "night_finish_date":"2026-12-01",
        "day_store_finish":"18:00", "night_store_finish":"06:00", "timezone":"AEST", "snapshot_stage":"before_final_shifts",
        "late_return_collection_date":"2026-12-01",
    }
    fixture.save()
    try:
        with sync_playwright() as runner:
            browser = runner.chromium.launch(executable_path=os.environ.get("CHROMIUM") or shutil.which("chromium"))
            for scope in ("personal","company"):
                exercise(browser,scope,fixture)
                print(scope, "privacy checks passed", flush=True)
            browser.close()
    finally:
        fixture.doCleanups()
