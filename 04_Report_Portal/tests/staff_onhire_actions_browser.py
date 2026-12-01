"""Exercise mobile report delivery, cancellation and retry without sending a message."""
import hashlib
import shutil
import sys
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

APP = Path(__file__).resolve().parents[1]
KIT = APP.parent / "02_Onhire_Report_Kit"
sys.path.insert(0, str(APP))
from qr_report_pdf import render_pdf
from test_qr_report_pdf import projection


def exercise(browser):
    context = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    pdf = render_pdf(projection(1))
    requests = []
    pending = []
    outcome = "ok"

    def route(request):
        uri = urlsplit(request.request.url)
        if uri.scheme in ("chrome", "chrome-extension"):
            return request.continue_()
        path = uri.path
        if path == "/":
            return request.fulfill(content_type="text/html", body="""<!doctype html>
<meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="/actions.css">
<script src="/actions.js"></script><button id="trigger">Open</button><script>
const options={scope:"worker", company:"A Ltd",worker:"Alex Smith",items:["A-1"]};
const trigger=document.getElementById("trigger");trigger.onclick=()=>MMGOnhireReportActions.open({...options,trigger});
document.addEventListener("click",e=>{if(e.target.closest('a[href^="mailto:"]'))e.preventDefault();},true);
</script>""")
        if path in ("/actions.js", "/actions.css"):
            return request.fulfill(path=KIT / ("onhire_report_actions." + path.rsplit(".", 1)[1]))
        assert path in ("/staff/onhire/report.pdf", "/staff/onhire/print.pdf"), path
        assert request.request.method == "POST"
        assert request.request.headers["x-portal"] == "1"
        requests.append(request.request.post_data_json)
        if outcome == "hold":
            pending.append(request)
            return
        if outcome == "offline":
            return request.abort("internetdisconnected")
        if outcome in (401, 403, 503):
            return request.fulfill(status=outcome, json={})
        if outcome == "login":
            return request.fulfill(content_type="text/html", body="<p>Please sign in</p>")
        if outcome == "changed":
            return request.fulfill(status=409, json={"error": "Gear records have changed. Refresh the report."})
        return request.fulfill(body=pdf, content_type="application/pdf", headers={
            "Content-Disposition": 'attachment; filename="alex-smith-on-hire.pdf"'})

    context.route("**/*", route)
    page.goto("https://staff.test/")
    trigger = page.locator("#trigger")
    dialog = page.locator("#oh-report-dialog")

    def choose(action):
        page.evaluate("(action)=>options.action=action", action)
        trigger.click()

    with page.expect_request("**/staff/onhire/report.pdf"):
        choose("save")
    with page.expect_download() as saved:
        dialog.locator("[data-report-save]").click()
    assert saved.value.suggested_filename == "alex-smith-on-hire.pdf"
    assert Path(saved.value.path()).read_bytes() == pdf
    assert requests[-1] == {"scope": "worker", "company": "A Ltd", "worker": "Alex Smith", "items": ["A-1"]}
    dialog.locator("[data-report-close]").click()
    expect(trigger).to_be_focused()

    page.evaluate("""Object.defineProperty(navigator,"canShare",{configurable:true,value:()=>false})""")
    with page.expect_request("**/staff/onhire/report.pdf"):
        choose("email")
    expect(dialog.get_by_role("status")).to_contain_text("attach the saved file")
    expect(dialog.locator("[data-report-share]")).to_have_count(0)
    assert dialog.locator("[data-report-mail]").get_attribute("href").startswith("mailto:?subject=Alex%20Smith")
    dialog.locator("[data-report-mail]").click()
    assert page.url == "https://staff.test/"
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)

    page.evaluate("""() => {
        Object.defineProperty(navigator,"canShare",{configurable:true,value:({files})=>files.length===1});
        Object.defineProperty(navigator,"share",{configurable:true,value:async ({files})=>{
            const f=files[0];window.shared={name:f.name,type:f.type,digest:Array.from(
                new Uint8Array(await crypto.subtle.digest("SHA-256",await f.arrayBuffer()))).map(b=>b.toString(16).padStart(2,"0")).join("")};
        }});
    }""")
    choose("email")
    dialog.locator("[data-report-share]").click()
    page.wait_for_function("Boolean(window.shared)")
    assert page.evaluate("window.shared") == {"name": "alex-smith-on-hire.pdf", "type": "application/pdf",
                                              "digest": hashlib.sha256(pdf).hexdigest()}
    dialog.locator("[data-report-close]").click()

    for outcome in ("offline", 503):
        attempts = len(requests)
        page.evaluate("window.shared = null")
        choose("email")
        expect(dialog.get_by_role("alert")).to_be_visible()
        retry = dialog.get_by_role("button", name="Retry", exact=True)
        expect(retry).to_be_visible()
        outcome = "ok"
        retry.evaluate("(button)=>{button.click();button.click()}")
        expect(dialog.locator("[data-report-share]")).to_be_visible()
        expect(dialog).to_have_count(1)
        assert requests[attempts:] == [{"scope": "worker", "company": "A Ltd",
                                        "worker": "Alex Smith", "items": ["A-1"]}] * 2
        assert page.evaluate("window.shared") is None
        dialog.locator("[data-report-close]").click()
        expect(trigger).to_be_focused()

    for outcome, message in (("changed", "Gear records have changed"), ("login", "Sign in again"),
                             (401, "Sign in"), (403, "Sign in")):
        choose("save")
        expect(dialog.get_by_role("alert")).to_contain_text(message)
        expect(dialog.locator("[data-report-save]")).to_have_count(0)
        expect(dialog.locator("[data-report-retry]")).to_have_count(0)
        dialog.locator("[data-report-close]").click()

    # Closing a slow worker request must never surface a download for the next person.
    outcome = "hold"
    with page.expect_request("**/staff/onhire/report.pdf"):
        choose("save")
    dialog.locator("[data-report-close]").click()
    outcome = "ok"
    page.evaluate('options.scope="company"')
    with page.expect_request("**/staff/onhire/print.pdf"):
        choose("print")
    expect(dialog.locator("[data-report-open]")).to_be_visible()
    assert requests[-1] == {"scope": "company", "company": "A Ltd"}
    assert dialog.locator("[data-report-open]").get_attribute("href").startswith("blob:")
    assert page.locator(".oh-print-pdf").get_attribute("src") == dialog.locator("[data-report-open]").get_attribute("href")
    pending[0].abort()
    dialog.locator("[data-report-close]").click()
    expect(page.locator(".oh-print-pdf")).to_have_count(0)
    page.evaluate('options.scope="worker"')
    with page.expect_request("**/staff/onhire/print.pdf"):
        choose("print")
    expect(dialog.locator("[data-report-open]")).to_be_visible()
    assert requests[-1] == {"scope": "worker", "company": "A Ltd", "worker": "Alex Smith", "items": ["A-1"]}
    dialog.locator("[data-report-close]").click()
    assert not errors, errors
    context.close()


if __name__ == "__main__":
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=shutil.which("chromium"))
        exercise(browser)
        browser.close()
    print("Mobile report delivery passed")
