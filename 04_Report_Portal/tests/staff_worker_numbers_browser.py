"""Check the generated MMG On hire page on common screens through an actual staff session."""
import datetime as dt
import json
import shutil
import sys
from pathlib import Path

import openpyxl
from playwright.sync_api import sync_playwright, expect

APP = Path(__file__).resolve().parents[1]
KIT = APP.parent / '02_Onhire_Report_Kit'
sys.path[:0] = [str(APP), str(KIT), str(KIT / 'tests')]

import build_showcase
import server
from test_report_regressions import fixture
from test_swms import PortalHTTPCase
from upload_policy import MMG_PROJECT, MMG_SCHEDULE


def publish(root, *, pulled_at=dt.datetime(2026, 11, 29, 7), prepare_rental=None):
    kit = root / 'job' / 'kit'
    fixture(kit, company_names=('Example Engineering', 'Other Example'))
    (kit / 'contacts.json').unlink(missing_ok=True)
    shutil.copyfile(KIT / 'jobs' / 'MMG' / 'JOB.txt', kit / 'JOB.txt')
    for file in (kit / 'Data_SiteIQ').glob('*.xlsx'):
        book = openpyxl.load_workbook(file)
        ref = book['REFERENCE_INFO']
        ref['A1'], ref['A2'] = 'PROJECT SCHEDULE', MMG_SCHEDULE
        ref['C2'] = pulled_at
        ref['D1'], ref['D2'] = 'PROJECT', MMG_PROJECT
        if file.stem == 'RENTAL_STOCK':
            sheet = book[file.stem]
            col = next(c.column for c in sheet[1] if c.value == 'HIRER_NAME')
            sheet.cell(2, col).value = 'Alex Smith'
            sheet.cell(3, col).value = 'Other Worker'
            if prepare_rental:
                prepare_rental(sheet)
        book.save(file)
        book.close()
    build_showcase.main([str(kit), str(root / 'report.html'), '--qr-report-data', str(root / 'qr-report-data.json')])
    (root / 'qr-identities.json').write_text(json.dumps({
        'schedule': MMG_SCHEDULE, 'people': [
            {'hirer':'Alex Smith', 'name':'Alex Smith', 'company':'Example Engineering', 'barcode':'003'}]}))


def exercise(browser, host, width, height, role):
    context = browser.new_context(viewport={'width':width,'height':height})
    try:
        context.add_cookies([{'name':'s','value':server._session(role),'url':host}])
        page = context.new_page()
        page.set_default_timeout(6000)
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        if role == 'client' and width == 390:
            page.route('**/upload/status', lambda route: route.abort())
        page.goto(host + '/#onhire')
        company = page.locator('.oh-gear-company[data-company="Example Engineering"]')
        holder = company.locator('.oh-gear-holder[data-holder="Alex Smith"]')
        expect(holder.locator('h4')).to_contain_text('Alex Smith')
        tag = holder.locator('.oh-holder-identity .staff-badge-number')
        expect(tag).to_have_text('Badge no. 003')
        expect(tag).to_be_visible()
        expect(company.locator('.staff-badge-number')).to_have_count(1)
        use = 'Store use recorded on 2 operating days this shutdown · 2 days apart on average'
        expect(holder.locator('.staff-store-use')).to_have_text(use)
        expect(page.locator('[data-holder="Other Worker"] .staff-store-use')).to_have_text('Store use recorded on 1 operating day this shutdown')
        expect(page.locator('[data-holder="Other Worker"] .staff-badge-number')).to_have_count(0)
        page.locator('#oh-analysis > summary').click()
        group = page.locator('.oh-co-group[data-company="Example Engineering"]')
        group.locator('summary').click()
        expect(group.locator('.oh-worker-row .staff-badge-number')).to_be_visible()
        page.locator('#oh-views [data-oh-view="assets"]').click()
        table = page.locator('#oh-list')
        expect(table.locator('.staff-badge-number')).to_have_text('Badge no. 003')
        table.locator('[data-open="co:Example Engineering"]').click()
        drawer = page.locator('#dbody')
        for item in ('.chip', 'td[data-open^="p:"]'):
            expect(drawer.locator(item).locator('.staff-store-use')).to_have_text(use)
            expect(drawer.locator(item + ' .staff-badge-number')).to_have_text('Badge no. 003')
        page.locator('#dclose').click()
        holder.locator('.oh-product-title').click()
        expect(drawer.locator('.stock-holders .staff-badge-number')).to_have_text('Badge no. 003')
        page.locator('#dclose').click()
        page.locator('.oh-gear-tools button[aria-controls="oh-filter-block"]').click()
        selector = page.locator('#oh-holder')
        expect(selector.get_by_role('option', name='Alex Smith · Example Engineering · Badge no. 003')).to_have_count(1)
        selector.select_option(value='["Example Engineering","Alex Smith"]')
        expect(page.locator('#oh-context-title .staff-badge-number')).to_have_text('Badge no. 003')
        expect(tag).to_be_visible()
        page.goto(host + '/#people')
        person = page.locator('.pp-entry').filter(has_text='Alex Smith')
        if role == 'client':
            expect(person.locator('.staff-badge-number')).to_have_count(0)
            expect(person.locator('.staff-store-use')).to_have_text(use)
            person.click()
            expect(drawer.locator('h3')).to_have_text('Alex Smith')
            expect(drawer.locator('.staff-badge-number')).to_have_count(0)
            expect(drawer.locator('.dh .staff-store-use')).to_have_text(use)
        else:
            expect(person.locator('.staff-badge-number')).to_be_visible()
            expect(person.locator('.staff-store-use')).to_have_text(use)
            person.click()
            expect(drawer.locator('h3 .staff-badge-number')).to_have_text('Badge no. 003')
            expect(drawer.locator('.dh .staff-store-use')).to_have_text(use)
        assert not errors, errors
    finally:
        context.close()


if __name__ == '__main__':
    site = PortalHTTPCase()
    site.setUp()
    try:
        publish(site.root)
        # Reconcile an existing saved dashboard from the scoped, dated register.
        facts_path = site.root / 'qr-report-data.json'
        facts = json.loads(facts_path.read_text())
        for asset in facts['hires']:
            asset.update(date='2026-11-28', time='17:30')
        worker = next(row for row in facts['hires'] if row['hirer'] == 'Alex Smith')
        facts['draws'].append(dict(worker, date='2026-11-26', time='06:00', quantity=1, returned=0))
        facts_path.write_text(json.dumps(facts))
        host = 'http://%s:%s' % site.httpd.server_address
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=shutil.which('chromium'))
            for width, height, role in ((390,844,'store'), (390,844,'client'), (1440,900,'testmanager'),
                                       (1440,900,'client'), (3840,2160,'store')):
                exercise(browser, host, width, height, role)
            browser.close()
    finally:
        site.doCleanups()
    print('Worker badge checks passed for phone, desktop and 4K')
