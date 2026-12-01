"""The published staff dashboard refreshes once and protects work during a publication."""
import shutil
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

SCRIPT = Path(__file__).resolve().parents[2] / "02_Onhire_Report_Kit" / "report_updates.js"


def exercise(browser):
    context = browser.new_context()
    page = context.new_page()
    revision = "first"
    checks = []
    loads = []
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def serve(route):
        path = urlsplit(route.request.url).path
        if path == "/report-revision":
            assert route.request.headers.get("x-portal") == "1"
            checks.append(revision)
            return route.fulfill(json={"revision": revision})
        if path == "/watch.js":
            return route.fulfill(path=SCRIPT, content_type="application/javascript")
        assert path == "/"
        loads.append(revision)
        return route.fulfill(content_type="text/html", body=f"""
<meta name="mmg-report-version" content="{revision}"><main><section id="counts" class="view on">
<input type="search" id="search"><select id="category"><option value="">All</option><option value="tools">Tools</option></select>
<button id="clear-catalogue" onclick="search.value='';category.value=''">Clear filters</button>
<div id="oh-context" data-filtered="false"></div><button data-hire-company onclick="document.getElementById('oh-context').dataset.filtered='true'">Select company</button>
<button id="oh-reset" onclick="document.getElementById('oh-context').dataset.filtered='false'">Clear company</button><dialog><input id="quantity"><button onclick="this.closest('dialog').close()">Done</button></dialog>
</section><section id="costs" class="view"><form><input id="cs-check-amount"><output id="cs-check-result"></output></form>
<select><option>All</option><option>Tools</option></select></section></main><section id="v-upload"></section><script src="/watch.js"></script>""")

    context.route("**/*", serve)
    page.goto("https://staff.test/#stocktake")

    def wake():
        with page.expect_response("**/report-revision"):
            page.evaluate("dispatchEvent(new Event('mmg:report-published'))")

    def version(expected):
        expect(page.locator('meta[name="mmg-report-version"]')).to_have_attribute("content", expected)

    wake()
    assert loads == ["first"]
    page.locator("dialog").evaluate("node => node.showModal()")
    page.locator("#quantity").fill("17")
    revision = "second"
    wake()
    expect(page.locator("[role=status]")).to_contain_text("finish")
    expect(page.locator("#quantity")).to_have_value("17")
    page.get_by_role("button", name="Done").click()
    version("second")
    assert page.url.endswith("#stocktake")
    assert loads == ["first", "second"]

    page.locator("#v-upload").evaluate("n => n.setAttribute('data-report-draft','')")
    revision = "third"
    wake()
    expect(page.locator("[role=status]")).to_contain_text("finish")
    page.locator("#v-upload").evaluate("n => n.removeAttribute('data-report-draft')")
    version("third")

    page.locator("#search").fill("wrench")
    page.locator("#search").blur()
    # Moving between filtered tabs must not forget the original selection.
    page.evaluate("""() => { counts.classList.remove('on'); costs.classList.add('on');
                             const select=costs.querySelector('select'); select.selectedIndex=1;
                             select.dispatchEvent(new Event('change'));
                             counts.classList.add('on'); costs.classList.remove('on'); }""")
    revision = "fourth"
    wake()
    expect(page.locator("#search")).to_have_value("wrench")
    page.get_by_role("button", name="Refresh this view").click()
    version("fourth")

    # Clearing an ordinary search restores automatic updates without another tap.
    search = page.locator("#search")
    search.fill("battery")
    search.fill("")
    search.blur()
    revision = "cleared-search"
    wake()
    version(revision)

    # An actual selection continues to protect the view after its search is cleared.
    page.locator("#category").select_option("tools")
    search.fill("radio")
    search.fill("")
    search.blur()
    revision = "cleared-catalogue"
    wake()
    expect(page.get_by_role("button", name="Refresh this view")).to_be_visible()
    expect(page.locator("#category")).to_have_value("tools")
    page.locator("#clear-catalogue").click()
    version(revision)

    # A button-only company drilldown is meaningful even with untouched input fields.
    page.get_by_role("button", name="Select company").click()
    revision = "cleared-company"
    wake()
    expect(page.get_by_role("button", name="Refresh this view")).to_be_visible()
    page.locator("#oh-reset").click()
    version(revision)

    # A tab notified by a separate uploader verifies its own authenticated revision.
    # An invoice already compared on another tab no longer blocks publication.
    page.evaluate("""() => { document.querySelector('#cs-check-amount').value='37';
                             document.querySelector('#cs-check-result').dataset.state='match'; }""")
    revision = "fifth"
    page.evaluate("""() => { const sender = new BroadcastChannel('mmg-report-publication');
                            sender.postMessage('published'); sender.close(); }""")
    version("fifth")
    checks_before = len(checks)
    page.goto("https://staff.test/?ohreport")
    page.evaluate("dispatchEvent(new Event('mmg:report-published'))")
    page.wait_for_timeout(200)
    assert len(checks) == checks_before
    assert not errors, errors
    context.close()


if __name__ == "__main__":
    with sync_playwright() as runner:
        browser = runner.chromium.launch(executable_path=shutil.which("chromium"))
        exercise(browser)
        browser.close()
        print("PASS: revision, upload, count, active and cleared filters, print route and cross-tab publication")
