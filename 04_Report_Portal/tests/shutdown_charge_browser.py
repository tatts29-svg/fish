"""Check a signed-in MMG dashboard built from synthetic SiteIQ stock, a budget and an invoice."""
import json
import os
import re
import shutil
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from staff_worker_numbers_browser import build_showcase, MMG_SCHEDULE, publish, server
from test_qr_access import QrViews
from test_shutdown_invoice import invoice
from test_shutdown_invoice_pdf import check_ex_gst_pdf


BUDGET = {
    "rates": {"Day": 50},
    "roster": [{"date": "2026-11-28", "type": "Shutdown", "shift": "Day",
                "name": "Example Worker", "start": "06:00", "finish": "12:00", "hours": 6}],
    "charges": [{"date": "2026-11-28", "tooling": 200},
                {"date": "2026-12-02", "tooling": 500.14, "flights": 250}],
}
INVOICE = invoice(schedule=MMG_SCHEDULE, issued="2026-11-30", period_start="2026-11-25T06:30",
                  period_end="2026-11-30T06:29")


def check_ex_gst_text(locator):
    for value in ("$1,375.62", "$125.06", re.compile(r"\binc(?:l(?:uding|usive)?)?\.?\s+(?:of\s+)?gst\b", re.I)):
        expect(locator).not_to_contain_text(value, use_inner_text=True)


def check_charge(page, host, *, has_budget):
    page.goto(host + "/#overview")
    kpi = page.locator('#kpis [data-go="costs"]')
    expect(kpi).to_have_count(1)
    expect(kpi.locator(".n")).to_have_text("$1,250.56")
    expect(kpi).to_contain_text("ex GST")
    expect(kpi).to_contain_text("TEST-INV-17")
    check_ex_gst_text(page.locator("#v-overview"))
    kpi.click()
    card = page.locator("#v-costs #shutdown-invoice")
    expect(card).to_be_visible()
    expect(card).to_contain_text("TEST-INV-17")
    expect(card.locator("[data-charge-subtotal]")).to_have_text("$1,250.56")
    metrics = card.locator(".invoice-comparison dt")
    labels = ["Shutdown charge (ex GST)"]
    if has_budget:
        labels.append("Whole-shutdown plan (ex GST)")
    expect(metrics).to_have_text(labels)
    expect(card).not_to_contain_text(re.compile(r"difference \(ex gst\)|\b(?:over|under|on) plan\b", re.I))
    lead = page.locator("#cs-lead")
    expect(lead).to_contain_text("$1,250.56")
    expect(lead).to_contain_text("ex GST")
    check_ex_gst_text(page.locator("#v-costs"))
    tax = card.locator("details").filter(has=page.locator("[data-charge-total]"))
    expect(tax).to_have_count(1)
    expect(tax.locator("summary")).to_be_visible()
    expect(tax.locator("[data-charge-gst]")).to_be_hidden()
    expect(tax.locator("[data-charge-total]")).to_be_hidden()
    tax.locator("summary").click()
    for selector, amount in (("[data-charge-gst]", "$125.06"), ("[data-charge-total]", "$1,375.62")):
        expect(tax.locator(selector)).to_be_visible()
        expect(tax.locator(selector)).to_have_text(amount)
    if has_budget:
        expect(card.locator("[data-whole-plan]")).to_have_text("$1,250.14")
        expect(page.locator("#cs-stats")).to_contain_text("$1,250.14")
        expect(page.locator("#cs-stats")).to_contain_text("$750.14")
        expect(page.locator("#cs-table")).to_contain_text("$500.00")
        expect(page.locator("#cs-table")).to_contain_text("$1,250.14")
        for selector in ("#cs-roster", "#cs-table", "#cs-stats"):
            expect(page.locator(selector)).to_contain_text(re.compile("plan", re.I))
        expect(page.locator("#cs-table")).not_to_contain_text("$1,250.56")
        expect(page.locator("#cs-table")).not_to_contain_text("$1,375.62")
    else:
        expect(card).not_to_contain_text("$0.00")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.emulate_media(media="print")
    expect(card).to_be_visible()
    expect(card.locator("[data-charge-subtotal]")).to_be_visible()
    expect(tax.locator("[data-charge-total]")).to_be_hidden()
    check_ex_gst_text(page.locator("body"))
    page.emulate_media(media="screen")
    page.goto(host + "/#guide")
    definition = page.locator("#defs [data-invoice-definition]")
    expect(definition).to_be_visible()
    expect(definition).to_contain_text("$1,250.56")
    expect(definition).to_contain_text("ex GST")
    check_ex_gst_text(page.locator("#v-guide"))
    page.goto(host + "/#onhire")
    expect(page.locator("#v-onhire")).to_be_visible()
    expect(page.locator("#v-onhire")).not_to_contain_text("TEST-INV-17")
    expect(page.locator("#v-onhire")).not_to_contain_text("$1,250.56")


def check_qr_reports(site):
    personal = site.activate("personal")
    company = site.activate("company")
    company_headers = {"Cookie": company}
    status, _, data = site.request("GET", "/qr/company/companies", headers=company_headers)
    assert status == 200
    company_id = json.loads(data)["companies"][0]["id"]
    for status, _, body in (site.post("/qr/personal/report", {"barcode": "003"}, personal),
                            site.request("GET", "/qr/company/report?company=" + company_id, headers=company_headers)):
        assert status == 200
        for value in (b"TEST-INV-17", b"1,250.56", b"1250.56", b"subtotal_cents"):
            assert value not in body


def exercise(browser, site):
    publish(site.root)
    budget_path = site.root / "costs.json"
    budget_path.write_text(json.dumps(BUDGET))
    report = site.root / "report.html"
    no_budget = report.read_bytes()
    build_showcase.main([str(site.root / "job/kit"), str(report), "--costs", str(budget_path)])
    with_budget = report.read_bytes()
    host = "http://%s:%s" % site.httpd.server_address
    with patch.dict(os.environ, {"MMG_SHUTDOWN_INVOICE": json.dumps(INVOICE)}):
        for width, height in ((390, 844), (1440, 900)):
            report.write_bytes(with_budget)
            page = browser.new_page(viewport={"width": width, "height": height}, reduced_motion="reduce")
            try:
                page.set_default_timeout(6000)
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.context.add_cookies([{"name": "s", "value": server._session("client"), "url": host}])
                check_charge(page, host, has_budget=True)
                with patch.dict(os.environ, {"MMG_SHUTDOWN_INVOICE": ""}):
                    page.goto(host + "/#overview")
                    page.reload()
                    kpi = page.locator('#kpis [data-go="costs"]')
                    expect(kpi).to_contain_text("Scheduled shut cost")
                    expect(kpi.locator(".n")).to_have_text("$500.00")
                    expect(page.locator("#shutdown-invoice")).to_have_count(0)
                if width == 1440:
                    check_qr_reports(site)
                report.write_bytes(no_budget)
                page.reload()
                check_charge(page, host, has_budget=False)
                assert not errors, errors
            finally:
                page.close()
        check_ex_gst_pdf(site, browser, has_budget=False)
        report.write_bytes(with_budget)
        check_ex_gst_pdf(site, browser)


if __name__ == "__main__":
    site = QrViews()
    site.setUp()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
            exercise(browser, site)
            browser.close()
    finally:
        site.doCleanups()
    print("Shutdown invoice checks passed on desktop, phone and print.")
