"""Exercise the Stocktake glass tube from the real signed-in portal tab."""
import json
import re
import shutil
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from staff_worker_numbers_browser import PortalHTTPCase, publish, server
from test_stocktake_shift_analysis import DAY, NEXT, at, scan, window


def seed(root):
    publish(root)
    (root / "job/kit/contacts.json").write_text(json.dumps([{"name":"Test night operator"}]))
    path = root / "report.html"
    page = path.read_text()
    match = re.search(r'(<script type="text/plain" id="report-snapshot">const D=)(.*?)(</script>)', page, re.S)
    data = json.loads(match[2])
    st = data["stocktake"]
    cutoff = at("05:55", NEXT)
    st.update(arrival=DAY, departure=NEXT, asat=cutoff, windows=[window(at("06:00"), cutoff)])
    key = st["rows"][0]["key"]
    st["sightings"] = [scan(key, t, "Test day operator") for t in ("06:03", "06:32", "06:42", "07:12")]
    st["sightings"] += [scan(key, t, "Test night operator", day=day) for t,day in (
        ("18:03", DAY), ("18:36", DAY), ("18:45", DAY), ("00:20", NEXT), ("00:55", NEXT))]
    path.write_text(page[:match.start(2)] + json.dumps(data).replace("<","\\u003c") + page[match.end(2):])


def check(browser, host, user, width, reduced=False):
    context = browser.new_context(viewport={"width":width,"height":844},
                                  reduced_motion="reduce" if reduced else "no-preference")
    try:
        context.add_cookies([{"name":"s","value":server._session(user),"url":host}])
        page = context.new_page()
        errors, requests = [], []
        page.on("pageerror",lambda error:errors.append(str(error)))
        page.on("request",lambda req:requests.append(req.url.rsplit("/",1)[-1]))
        page.goto(host+"/#stocktake")
        chart = page.locator("#stocktake-trend")
        expect(chart).to_be_visible()
        day = chart.locator('[data-shift="Day"]')
        day.click()
        plot = chart.locator(".stx-plot")
        plot.scroll_into_view_if_needed()
        expect(chart.locator(".stx-metric strong").first).to_have_text("4")
        expect(chart.locator("[data-person]")).to_have_count(1 if user == "testmanager" else 0)
        review = page.locator("#st-scan-review")
        if user == "testmanager":
            expect(review).to_be_visible()
        else:
            expect(review).to_be_hidden()
        if user != "testmanager":
            assert "shift-review" not in requests
            expect(chart).not_to_contain_text("Test day operator")
            expect(chart).not_to_contain_text("No timed counts")
        else:
            chart.locator("[data-person]").select_option(label="Test day operator")
            expect(chart.locator(".stx-metric strong").first).to_have_text("4")
        tube = plot.locator("[data-tube-shape]").first
        expect(tube).to_have_attribute("d",re.compile("C"))
        if not reduced:
            # Replaying grows the path geometry itself. The amount of glass
            # painted before the return animation completes must be smaller.
            replay = chart.get_by_role("button",name="Replay chart animation")
            replay.click(timeout=6500)
            page.wait_for_function("""()=>{const shape=document.querySelector('#stocktake-trend [data-tube-shape]');
                return shape?.getTotalLength()>1;}""")
            start = tube.evaluate("p=>p.getTotalLength()")
            expect(replay).to_be_visible(timeout=6000)
            assert tube.evaluate("p=>p.getTotalLength()")>start
        else:
            expect(chart.locator("[data-motion]")).to_be_hidden()
        for selector in (".stx-tube-body",".stx-tube-light",".stx-line"):
            assert plot.locator(selector).first.evaluate("el=>getComputedStyle(el).stroke !== 'none'")
        assert plot.bounding_box()["width"] >= 160
        if user == "testmanager":
            chart.locator("[data-person]").select_option(value="")
        night = chart.locator('[data-shift="Night"]')
        night.click()
        expect(chart.locator(".stx-metric strong").first).to_have_text("5")
        expect(chart.locator(".stx-charthead")).to_contain_text("28 Nov")
        page.set_viewport_size({"width":700,"height":900})
        assert plot.evaluate("p=>p.getBoundingClientRect().right <= innerWidth")
        page.locator('[data-go="onhire"]').first.evaluate("b=>b.click()")
        expect(page.locator("#v-stocktake")).to_be_hidden()
        page.evaluate("location.hash='stocktake'")
        expect(night).to_have_attribute("aria-pressed","true")
        expect(chart.locator(".stx-metric strong").first).to_have_text("5")
        if user == "store":
            # Date the real form submission within the historical fixture shift.
            timestamp = at("00:48", NEXT) + ":00+10:00"
            page.locator("#st-inventory [data-count]").first.click()
            page.locator("#st-counter").select_option(label="Test night operator")
            page.locator("#st-qty").fill("1")
            with patch.object(server.stocktake_store, "shift_for", return_value=(timestamp, "Night", DAY)):
                with page.expect_response(lambda r: r.request.method == "POST" and r.url.endswith("/stocktake/entries")) as saved:
                    page.locator("#st-save").click()
                assert saved.value.ok
            expect(chart.locator(".stx-metric strong").first).to_have_text("6")
            expect(night).to_have_attribute("aria-pressed","true")
            assert "shift-review" not in requests
        assert not errors, errors
    finally:
        context.close()


if __name__ == "__main__":
    site = PortalHTTPCase()
    site.setUp()
    try:
        seed(site.root)
        host = "http://%s:%s" % site.httpd.server_address
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
            for user,width,reduced in (("client",390,False),("testmanager",1024,True),("store",1440,True)):
                check(browser,host,user,width,reduced)
            browser.close()
    finally:
        site.doCleanups()
    print("Stocktake on mobile/desktop: signed-in team and manager glass tubes, day/night, tab re-entry and reduced motion passed.")
