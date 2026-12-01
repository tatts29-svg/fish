"""Exercise the signed-in MMG Overview on synthetic stock, movements and close-out records."""
import datetime as dt
import json
import re
import shutil

import openpyxl
from playwright.sync_api import expect, sync_playwright

from staff_worker_numbers_browser import (
    MMG_PROJECT, MMG_SCHEDULE, PortalHTTPCase, build_showcase, publish, server,
)
from test_report_regressions import export

PULL = dt.datetime(2026, 11, 29, 7)
WINDOW = "23/11/2026 05:00:00 - 29/11/2026 06:59:00"


def write_export(path, sheet, rows):
    export(path, {sheet: rows}, period=WINDOW)
    book = openpyxl.load_workbook(path)
    if sheet == "TRANSACTION_WITHOUT_CHARGES":
        charges = book.create_sheet("TRANSACTION_CHARGES")
        charges.append([cell.value for cell in book[sheet][1]])
    ref = book["REFERENCE_INFO"]
    ref["A1"], ref["A2"] = "PROJECT SCHEDULE", MMG_SCHEDULE
    ref["C2"], ref["D1"], ref["D2"] = PULL, "PROJECT", MMG_PROJECT
    book.save(path)
    book.close()


def publish_activity(root, *, empty=False, extra_groups=0):
    kit = root / "job/kit"
    source = kit / "Data_SiteIQ"
    rows = []
    for i in range(5):
        for company, worker, day, back in (
            ("Example Engineering", "Alex Smith" if i == 0 else "Former Visitor", 24 + i, 24 + i),
            ("Other Example", "Other Worker", 24, 25),
        ):
            index = len(rows)
            rows.append({"PRODUCT_CATEGORY": "Rental", "TRANSACTION_ID": f"TX{index}",
                         "SKU/ITEM_NUMBER": f"TOOL{index}", "SKU/ITEM DESCRIPTION": "TORQUE WRENCH",
                         "EMPLOYER_NAME": company, "HIRER_NAME": worker,
                         "TRAN_START_DATE": f"{day}/11/2026", "TRAN_START_TIME": "09:00",
                         "TRAN_END_DATE": f"{back}/11/2026", "TRAN_END_TIME": "14:00", "QUANTITY": 1})
    # An unnumbered sales receipt breaks coverage on the 26th only; the two
    # numbered receipts on either side must never be joined across the gap.
    for day, receipt in ((24, "DRAW-24"), (26, None), (28, "DRAW-28")):
        rows.append({"PRODUCT_CATEGORY": "Consumable", "TRANSACTION_ID": receipt,
                     "SKU/ITEM_NUMBER": "TEST-GLOVE", "SKU/ITEM DESCRIPTION": "Work gloves",
                     "EMPLOYER_NAME": "Example Engineering", "HIRER_NAME": "Alex Smith",
                     "TRAN_START_DATE": f"{day}/11/2026", "TRAN_START_TIME": "09:30",
                     "QUANTITY": 12})
    sales = [{"SKU_DESCRIPTION": "Work gloves", "SKU_NUMBER": "TEST-GLOVE",
              "COMPANY_NAME": "Example Engineering", "HIRER": "Alex Smith",
              "SALES_DATE": "24/11/2026", "SALES_TIME": "09:30", "SALES_QUANTITY": 12}]
    for group in range(extra_groups):
        company, worker = f"Test company {group:02}", f"Test worker {group:02}"
        sales.append({**sales[0], "SKU_DESCRIPTION": f"Test disc {group + 1}mm", "SKU_NUMBER": f"SKU-{group}",
                      "COMPANY_NAME": company, "HIRER": worker, "SALES_QUANTITY": group + 1})
        for hire in range(5):
            rows.append({**rows[0], "TRANSACTION_ID": f"HIRE-{group}-{hire}", "SKU/ITEM_NUMBER": f"A-{group}-{hire}",
                         "SKU/ITEM DESCRIPTION": f"Test socket {group + 1}mm", "EMPLOYER_NAME": company,
                         "HIRER_NAME": worker, "TRAN_END_DATE": "24/11/2026" if hire < group % 6 else "25/11/2026"})
    write_export(source / "TRANSACTIONS.xlsx", "TRANSACTION_WITHOUT_CHARGES", [] if empty else rows)
    write_export(source / "SALES_STOCK.xlsx", "SALES_STOCK", [] if empty else sales)
    record = {"schema": 1, "closed_label": "29 Nov 2026", "stocktake": {"complete": True, "sighted": 17, "lines": 17},
              "returned": {"back": 10 if empty else 9, "total": 10},
              "not_returned": [] if empty else [{"who": "Alex Smith", "co": "Example Engineering",
                 "pk": "Alex Smith", "item": "TEST-009", "desc": "Air monitor",
                 "date": "27 Nov 2026", "time": "10:00", "days": 2}]}
    closeout = root / "closeout.json"
    closeout.write_text(json.dumps(record))
    build_showcase.main([str(kit), str(root / "report.html"), "--closeout", str(closeout),
                         "--qr-report-data", str(root / "qr-report-data.json")])


def check_rankings(page):
    companies = page.locator("#mmg-company-returns")
    for mode, name, rate, count in (("Lowest rate", "Other Example", "0%", "0 of 5"),
                                    ("Highest rate", "Example Engineering", "100%", "5 of 5")):
        button = companies.get_by_role("button", name=mode)
        button.click()
        expect(button).to_have_attribute("aria-pressed", "true")
        row = companies.locator(".mgo-row").first
        expect(row.locator(".mgo-name")).to_have_text(name)
        expect(row.locator(".mgo-value")).to_have_text(rate)
        expect(row).to_contain_text(count)

    usage = page.locator("#mmg-most-used")
    rental = usage.get_by_role("button", name="Rental gear")
    expect(rental).to_have_attribute("aria-pressed", "true")
    expect(usage.locator(".mgo-row").first).to_contain_text(re.compile("torque wrench", re.I))
    usage.get_by_role("button", name="Consumables", exact=True).click()
    expect(usage.locator(".mgo-row").first).to_contain_text(re.compile("gloves", re.I))
    expect(usage.locator(".mgo-value").first).to_contain_text("12")
    rental.click()


def check_ranking_sizes(browser, site):
    publish_activity(site.root, extra_groups=22)
    host = "http://%s:%s" % site.httpd.server_address
    page = browser.new_page(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
    try:
        page.context.add_cookies([{"name": "s", "value": server._session("testmanager"), "url": host}])
        page.goto(host + "/#overview")
        usage = page.locator("#mmg-most-used")
        workers = page.locator("#mmg-store-users")
        companies = page.locator("#mmg-company-returns")

        def size(section, number, label=None):
            if label:
                control = section.get_by_role("button", name=label, exact=True)
                control.click()
                expect(control).to_have_attribute("aria-pressed", "true")
            expect(section.locator(".mgo-row")).to_have_count(number)

        for section in (usage, workers, companies):
            size(section, 10)
        size(usage, 20, "Show top 20")
        usage.get_by_role("button", name="Consumables", exact=True).click()
        size(usage, 10)
        size(usage, 23, "Show all 23 items")
        usage.get_by_role("button", name="Rental gear").click()
        size(usage, 20)
        size(usage, 23, "Show all 23 items")
        size(usage, 10, "Show top 10")

        size(workers, 20, "Show top 20")
        size(workers, 25, "Show all 25 workers")
        size(companies, 10)
        size(companies, 20, "Show top 20")
        expect(companies.locator(".mgo-value").first).to_have_text("0%")
        companies.get_by_role("button", name="Highest rate").click()
        expect(companies.locator(".mgo-value").first).to_have_text("100%")
        size(companies, 10)
        size(companies, 24, "Show all 24 companies")
        companies.get_by_role("button", name="Lowest rate").click()
        size(companies, 20)
        size(companies, 24, "Show all 24 companies")
        size(companies, 10, "Show top 10")
        size(workers, 25)
        size(usage, 10)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

        # Exercise both boundary sizes: fewer than twenty and precisely twenty.
        publish_activity(site.root, extra_groups=17)
        page.reload()
        expect(companies.get_by_role("button", name="Show top 20")).to_have_count(0)
        size(companies, 19, "Show all 19 companies")
        size(workers, 20, "Show top 20")
        expect(workers.get_by_role("button", name=re.compile("Show all"))).to_have_count(0)
    finally:
        page.close()


def check_trend(page):
    chart = page.locator("#mmg-overview-store-trend")
    expect(chart).to_be_visible()
    svg = chart.locator("[data-store-snake]")
    expect(svg).to_be_visible()
    for field in ("issued", "returned", "consumable_issues"):
        group = svg.locator(f'g[data-series="{field}"]')
        expect(group).to_have_count(1)
        assert group.locator("[data-run]").count() > 0, field
    assert svg.locator('g[data-series="consumable_issues"] [data-run]').count() >= 2
    paths = svg.locator("path[data-run]")
    assert paths.evaluate_all("nodes => nodes.every(node => node.getTotalLength() > 0)")
    expect(chart.locator("[data-replay]")).to_be_disabled()
    selector = chart.locator("#mmg-activity-date")
    for day, values in ((24, ("6", "1", "1")), (25, ("1", "6", "0")), (26, ("1", "1", None))):
        options = selector.locator("option")
        option = options.filter(has_text=re.compile(rf"\b{day} Nov"))
        expect(option).to_have_count(1)
        selector.select_option(option.get_attribute("value"))
        for field, amount in zip(("issued", "returned", "consumable_issues"), values):
            reading = chart.locator(f'dd[data-reading="{field}"]')
            if amount is None:
                expect(reading).to_have_text("—")
            else:
                expect(reading).to_contain_text(re.compile(rf"\b{amount}\b"))
    chart.get_by_role("button", name="By shift").click()
    option = selector.locator("option").filter(has_text=re.compile(r"24 Nov.*day shift", re.I))
    selector.select_option(option.get_attribute("value"))
    expect(chart.locator('[data-reading="issued"]')).to_have_text("6")
    expect(chart.get_by_role("button", name="By shift")).to_have_attribute("aria-pressed", "true")
    chart.get_by_role("button", name="By day").click()


def check_replay(page):
    chart = page.locator("#mmg-overview-store-trend")
    chart.scroll_into_view_if_needed()
    page.emulate_media(reduced_motion="no-preference")
    replay = chart.locator("[data-replay]")
    expect(replay).to_be_enabled()
    # Compare the actual drawn path before, immediately after and at the end
    # of replay. A fully drawn tube covered by a travelling fill would fail.
    length = "Array.from(document.querySelectorAll('#mmg-overview-store-trend path[data-run]')).reduce((sum,p) => sum + (p.getAttribute('d') ? p.getTotalLength() : 0), 0)"
    complete = page.evaluate(length)
    assert complete > 0
    replay.evaluate("(button) => button.click()")
    assert page.evaluate(length) < complete
    page.wait_for_function("expected => " + length + " >= expected - 0.25", arg=complete, timeout=6000)


def check_participation(page, role):
    headline = page.locator(".mgo-participation")
    expect(headline).to_be_visible()
    expect(headline).to_contain_text("People who used the store", ignore_case=True)
    expect(headline.locator("[data-store-user-count]")).to_have_text("3")
    workers = page.locator("#mmg-store-users")
    if role == "testmanager":
        expect(workers.locator(".mgo-row")).to_have_count(3)
        expect(workers.locator(".mgo-row").first).to_contain_text("Former Visitor")
    else:
        expect(workers.locator(".mgo-row")).to_have_count(2)
        expect(workers).not_to_contain_text("Former Visitor")


def check(page, host, role):
    page.context.add_cookies([{"name": "s", "value": server._session(role), "url": host}])
    page.goto(host + "/#overview")
    panel = page.locator("#mmg-overview-activity")
    expect(panel).to_be_visible()
    page.get_by_role("button", name="Explore store activity").click()
    expect(panel).to_be_focused()
    assert page.url.endswith("#overview")

    outstanding = page.locator("#mmg-outstanding-gear")
    page.get_by_role("button", name="Review outstanding gear").click()
    expect(outstanding).to_be_focused()
    expect(outstanding.locator(".mgo-row")).to_have_count(1)
    for detail in ("Air monitor", "Alex Smith", "Example Engineering", "TEST-009"):
        expect(outstanding).to_contain_text(detail)
    closeout = page.locator("#mmg-shutdown-closeout-summary")
    expect(closeout).to_contain_text("90%")
    expect(closeout).to_contain_text("9 of 10 assets")
    expect(closeout).to_contain_text("17 of 17 lines sighted")
    check_rankings(page)
    check_trend(page)
    check_participation(page, role)
    workers = page.locator("#mmg-store-users")
    if role == "testmanager":
        expect(workers.locator(".mgo-value").first).to_contain_text("4")
    else:
        expect(workers).to_contain_text("Other Worker")
    theme = page.locator("html").get_attribute("data-theme")
    page.locator("#theme").click()
    expect(page.locator("html")).to_have_attribute("data-theme", "light" if theme == "dark" else "dark")
    expect(panel).to_be_visible()
    assert panel.evaluate("(el) => el.scrollWidth <= el.clientWidth + 1")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.emulate_media(media="print")
    expect(panel).to_be_hidden()


def run(browser, site):
    publish(site.root)
    publish_activity(site.root)
    host = "http://%s:%s" % site.httpd.server_address
    roles = (("client", 390), ("store", 1440), ("testmanager", 1440))
    for role, width in roles:
        page = browser.new_page(viewport={"width": width, "height": 900}, reduced_motion="reduce")
        try:
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.set_default_timeout(6000)
            check(page, host, role)
            assert not errors, errors
        finally:
            page.close()

    # A saved publication from before the Overview upgrade must receive it
    # through the normal portal route without rebuilding the source workbook.
    saved = site.root / "report.html"
    old, styles = re.subn(rb'<style data-mmg-activity-overview>.*?</style>', b'', saved.read_bytes(), flags=re.S)
    old = re.sub(rb'<script data-mmg-overview-[^>]+>.*?</script>', b'', old, flags=re.S)
    old, mounts = re.subn(rb'<script>if\(typeof D!=="undefined" && D.job\?\.title==="MMG Dugald River" '
                          rb'.*?renderMmgOverviewActivity\(D, D.overview_activity\);</script>', b'', old, count=1, flags=re.S)
    # Older snapshots already had role-scoped worker lists without a distinct
    # site-wide count. Each role must pick up the aggregate from current facts.
    old, removed = re.subn(rb'"distinct_store_users": 3, |, "distinct_store_users": 3(?=\})', b'', old)
    assert (styles, mounts, removed) == (1, 1, 1)
    saved.write_bytes(old)
    for role, width in roles:
        retained = browser.new_page(viewport={"width": width, "height": 900}, reduced_motion="reduce")
        try:
            retained.context.add_cookies([{"name": "s", "value": server._session(role), "url": host}])
            if role == "client":
                pending = []
                retained.route("**/staff/onhire/worker-numbers", lambda route: pending.append(route))
                with retained.expect_request("**/staff/onhire/worker-numbers"):
                    retained.goto(host + "/#overview")
                count = retained.locator(".mgo-participation [data-store-user-count]")
                expect(count).to_have_text("Unavailable")
                pending[0].continue_()
            else:
                retained.goto(host + "/#overview")
            check_participation(retained, role)
            if role == "client":
                check_trend(retained)
                check_replay(retained)
        finally:
            retained.close()

    check_ranking_sizes(browser, site)
    publish_activity(site.root, empty=True)
    page = browser.new_page(viewport={"width": 390, "height": 844})
    try:
        page.context.add_cookies([{"name": "s", "value": server._session("client"), "url": host}])
        page.goto(host + "/#overview")
        expect(page.locator("#mmg-outstanding-gear .mgo-row")).to_have_count(0)
        expect(page.locator("#mmg-outstanding-gear .mgo-out-total")).to_contain_text("0")
        expect(page.get_by_role("button", name="View return record")).to_be_visible()
        expect(page.locator("#mmg-company-returns .mgo-row")).to_have_count(0)
        expect(page.locator("#mmg-company-returns .mgo-empty")).to_be_visible()
    finally:
        page.close()


if __name__ == "__main__":
    site = PortalHTTPCase()
    site.setUp()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
            try:
                run(browser, site)
            finally:
                browser.close()
    finally:
        site.doCleanups()
    print("MMG Overview desktop, phone and close-out checks passed.")
