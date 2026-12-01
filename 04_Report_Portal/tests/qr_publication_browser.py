"""An open scoped report follows a publication without discarding work or renewing its idle deadline."""
import shutil
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
import qr_reports
import qr_views
from test_qr_reports import ScopedReports


def check(browser, fixture, scope, preview):
    personal = scope == "personal"
    companies = qr_reports.companies(fixture.dir)
    cid = companies["companies"][0]["id"]
    badge = fixture.person["barcode"]
    report = qr_reports.personal(fixture.dir, badge) if personal else qr_reports.company(fixture.dir, cid)
    state = dict(version=1, requests=0, checks=0, pdfs=0, reject=False)
    context = browser.new_context(viewport={"width":390,"height":844}, reduced_motion="reduce")
    page = context.new_page()
    page.clock.install()
    errors = []
    hold = []
    delayed = False
    page.on("pageerror", lambda error: errors.append(str(error)))

    def route(r):
        req = r.request
        path = urlsplit(req.url)
        assert path.hostname == "mmg.test"
        leaf = path.path.rsplit("/",1)[-1]
        if leaf in ("", "preview"):
            return r.fulfill(body=qr_views.page(scope,job_dir=fixture.dir,story_preview=preview),content_type="text/html")
        if leaf == "companies":
            return r.fulfill(json=companies)
        if leaf == "revision":
            state["checks"] += 1
            return r.fulfill(json={"revision":str(state["version"])})
        if leaf in ("report","report.pdf"):
            if personal:
                assert not path.query and req.post_data_json == {"barcode":badge}
            else:
                assert parse_qs(path.query) == {"company":[cid]}
            assert req.headers["x-qr-refresh"] == "1"
            if state["requests"]:
                assert req.headers["x-qr-subject"] == "signed-subject"
            if leaf == "report.pdf":
                assert req.headers["x-qr-publication"] == str(state["version"])
                state["pdfs"] += 1
                return r.fulfill(content_type="application/pdf",body=b"%PDF-test")
            if state["reject"]:
                return r.fulfill(status=412,json={"error":"Selection changed"})
            state["requests"] += 1
            response = dict(json={**report,"asat":f"2026-11-28T09:{state['version']:02}"},
                            headers={"X-QR-Subject":"signed-subject","X-QR-Publication":str(state["version"])})
            if delayed:
                hold.append((r, response))
                return
            return r.fulfill(**response)
        if leaf == "final_handback.js":
            return r.fulfill(path=APP.parent/"02_Onhire_Report_Kit"/leaf, content_type="text/javascript")
        if leaf.endswith((".js",".css")) and (APP/leaf).exists():
            return r.fulfill(path=APP/leaf)
        return r.fulfill(status=404)

    context.route("**/*", route)
    page.goto(f"https://mmg.test/qr/{scope}/" + ("preview" if preview else ""))

    def lookup():
        state["requests"]=0
        selector=page.locator("#identity")
        if personal:
            selector.fill(badge)
        else:
            selector.select_option(cid)
        page.locator("#lookup-form [type=submit]").click()
        expect(page.locator("#report-heading")).to_have_text(report["name"])

    def assert_version(number):
        expect(page.locator("#pull")).to_contain_text(f"09:{number:02}")

    def publish():
        state["version"] += 1
        page.clock.fast_forward(31000)

    lookup()
    assert_version(1)
    gear = page.locator("#current-gear")
    expect(gear.locator(".mmg-asset-numbers > strong")).to_have_text("SD9001/007")
    assert "ZINI-DEMO-007" not in gear.text_content()
    assert not any("ZINI-DEMO-007" in label for label in gear.locator("[aria-label]").evaluate_all(
        "nodes=>nodes.map(n=>n.getAttribute('aria-label'))"))
    if personal and preview:
        expect(page.locator(".sp-gear .sp-ref-value")).to_have_text("SD9001/007")
    page.emulate_media(media="print")
    expect(gear.locator(".mmg-asset-numbers > strong")).to_have_text("SD9001/007")
    page.emulate_media(media="screen")
    page.locator("#email").click()
    expect(page.locator("#dialog-save")).to_be_enabled()
    page.locator("#close-dialog").click()
    page.locator("#email").click()
    expect(page.locator("#dialog-save")).to_be_enabled()
    assert state["pdfs"] == 1
    publish()
    expect(page.locator("#apply-report-update")).to_be_visible()
    expect(page.locator("#send-dialog")).to_be_visible()
    assert state["requests"] == 1
    page.locator("#close-dialog").click()
    if page.locator("#apply-report-update").is_visible():
        page.locator("#apply-report-update").evaluate("b=>b.click()")
    assert_version(2)
    page.locator("#email").click()
    expect(page.locator("#dialog-save")).to_be_enabled()
    assert state["pdfs"] == 2
    page.locator("#close-dialog").click()
    # At the report header the new publication can appear automatically.
    page.locator("#report-heading").evaluate("h=>{h.blur();document.activeElement.blur();scrollTo(0,0)}")
    delayed = True
    with page.expect_request(lambda req: urlsplit(req.url).path == f"/qr/{scope}/report"):
        publish()
    page.wait_for_timeout(100)
    assert len(hold) == 1
    expect(page.locator("#report-update")).to_be_hidden()
    assert_version(2)
    r, response = hold.pop()
    delayed = False
    r.fulfill(**response)
    assert_version(3)

    if not personal:
        page.locator("#story-drawer").evaluate("d=>d.open=true")
        page.locator(".work-contribution").evaluate("d=>d.open=true")
        draft = page.locator("#work-title")
        draft.fill("Crew handback in progress")
        publish()
        expect(page.locator("#apply-report-update")).to_be_visible()
        assert_version(3)
        page.locator("#apply-report-update").evaluate("b=>b.click()")
        assert_version(4)
        expect(draft).to_have_value("Crew handback in progress")
        assert page.locator(".work-contribution").evaluate("d=>d.open")
        page.locator("#reset").click()
        lookup()

    # No network checks in the background. Returning triggers a scoped check.
    checks = state["checks"]
    page.evaluate("Object.defineProperty(document,'hidden',{configurable:true,value:true});document.dispatchEvent(new Event('visibilitychange'))")
    publish()
    assert state["checks"] == checks
    page.evaluate("delete document.hidden;document.dispatchEvent(new Event('visibilitychange'))")
    page.clock.run_for(50)
    assert_version(state["version"])

    # A different same-origin tab hints at publication. The scoped endpoint verifies it.
    state["version"] += 1
    page.clock.fast_forward(3000)
    page.evaluate("()=>{const c=new BroadcastChannel('mmg-report-publication');c.postMessage('published');c.close()}")
    page.clock.run_for(100)
    assert_version(state["version"])

    state["reject"]=True
    publish()
    expect(page.locator("#report")).to_be_hidden()
    expect(page.locator("#report-heading")).to_have_text("")
    state["reject"]=False
    lookup()
    checks=state["checks"]
    for _ in range(10):
        page.clock.fast_forward(31000)
        page.wait_for_timeout(20)
    expect(page.locator("#report")).to_be_hidden()
    assert state["checks"] > checks
    assert not errors, errors
    context.close()


if __name__ == "__main__":
    fixture=ScopedReports()
    fixture.setUp()
    fixture.facts["hires"][0].update(item="ZINI-DEMO-007", source_owner="MMG", mmg_barcode="SD9001/007")
    fixture.save()
    try:
        with sync_playwright() as driver:
            b=driver.chromium.launch(executable_path=shutil.which("chromium"))
            for scope in ("personal","company"):
                for preview in (False,True):
                    check(b,fixture,scope,preview)
                    print(scope, "preview" if preview else "standard", "passed", flush=True)
            b.close()
    finally:
        fixture.doCleanups()
