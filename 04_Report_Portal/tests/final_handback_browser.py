"""Exercise final-shift flags in the signed-in dashboard with invented stock and site times."""
import datetime as dt
import re
import shutil

from playwright.sync_api import expect, sync_playwright

from staff_worker_numbers_browser import PortalHTTPCase, publish, server


AEST = dt.timezone(dt.timedelta(hours=10))
MONDAY = dt.date(2026, 11, 30)


def stock_rows(sheet, stale):
    first = [cell.value for cell in sheet[2]]
    columns = {cell.value: cell.column for cell in sheet[1]}
    date_col = sheet.max_column + 1
    sheet.cell(1, date_col, 'ON_HIRE_DATE')
    sheet.cell(1, date_col + 1, 'ON_HIRE_TIME')
    sheet.cell(2, date_col, MONDAY - dt.timedelta(days=1))
    sheet.cell(2, date_col + 1, dt.time(22, 30))
    # T1 retains its missing issue date. T2 is another asset in T0's product group.
    if not stale:
        sheet.append(first)
        sheet.cell(4, columns['ITEM_NUMBER']).value = 'T2'
        sheet.cell(4, columns['ITEM_BARCODE']).value = 'B2'
        sheet.cell(4, date_col, MONDAY)
        sheet.cell(4, date_col + 1, dt.time(7))
    sheet.append(first)
    row = sheet.max_row
    sheet.cell(row, columns['ITEM_NUMBER']).value = 'BACK'
    sheet.cell(row, columns['ITEM_STATUS']).value = 'Available'
    sheet.cell(row, date_col, MONDAY - dt.timedelta(days=2))


def exercise(browser, site, *, width, as_at, stale=False, before=False):
    context = browser.new_context(viewport={'width': width, 'height': 930},
                                  timezone_id='America/New_York', reduced_motion='reduce')
    try:
        host = 'http://%s:%s' % site.httpd.server_address
        context.add_cookies([{'name': 's', 'value': server._session('client'), 'url': host}])
        page = context.new_page()
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.clock.set_fixed_time(as_at)
        page.goto(host + '/#onhire')
        gear = page.locator('#oh-gear')
        older = gear.locator('.oh-gear-piece').filter(has=page.get_by_text('T0', exact=True))
        expect(older).to_have_count(1)
        summary = page.locator('.oh-final-review')
        if before:
            expect(summary).not_to_be_visible()
            expect(gear.locator('.oh-final-flag')).to_have_count(0)
            return

        expect(summary).to_be_visible()
        assert summary.evaluate("(el) => getComputedStyle(el).animationName") == 'none'
        expect(summary).to_contain_text('Final shift returns', ignore_case=True)
        expect(older).to_have_attribute('data-final-issue', 'earlier')
        flag = older.locator('.oh-final-flag')
        expect(flag).to_be_visible()
        expect(flag).to_have_text('Issued before the final shifts')
        expect(gear.locator('.oh-final-flag')).to_have_count(1)
        expect(gear.locator('.oh-gear-company[data-earlier-count="1"]')).to_have_count(1)
        expect(gear.locator('.oh-gear-holder[data-earlier-count="1"]')).to_have_count(1)
        unknown = gear.locator('.oh-gear-piece').filter(has=page.get_by_text('T1', exact=True))
        expect(unknown).to_have_attribute('data-final-issue', 'unknown')
        expect(unknown.locator('.oh-final-flag')).to_have_count(0)
        expect(unknown).to_contain_text('Issue timing unconfirmed')
        if stale:
            expect(summary).to_contain_text('Check the latest rental stock')
            expect(summary).to_contain_text('23:00')
        else:
            today = gear.locator('.oh-gear-piece').filter(has=page.get_by_text('T2', exact=True))
            expect(today).to_have_attribute('data-final-issue', 'final')
            expect(today.locator('.oh-final-flag')).to_have_count(0)
        expect(gear.get_by_text('BACK', exact=True)).to_have_count(0)
        assert flag.evaluate("(el) => getComputedStyle(el).animationName") == 'none'
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')

        label = flag.text_content()
        page.locator('#oh-q').fill('T0')
        expect(gear.locator('.oh-gear-piece')).to_have_count(1)
        expect(flag).to_have_text(label)
        if not stale:
            page.locator('#oh-q').fill('T2')
            expect(gear.locator('.oh-gear-piece')).to_have_count(1)
            expect(gear.locator('.oh-final-flag')).to_have_count(0)
        page.locator('#oh-q').fill('')
        expect(flag).to_have_text(label)
        assert not errors, errors
    finally:
        context.close()


def held_duration(browser):
    snapshot = dt.datetime(2026, 11, 29, 7, 5)

    def prepare(sheet):
        stock_rows(sheet, stale=False)
        columns = {cell.value: cell.column for cell in sheet[1]}
        for row, minute in ((2, 4), (4, 5)):
            sheet.cell(row, columns['ON_HIRE_DATE']).value = snapshot.date() - dt.timedelta(days=1)
            sheet.cell(row, columns['ON_HIRE_TIME']).value = dt.time(7, minute)

    site = PortalHTTPCase()
    site.setUp()
    try:
        publish(site.root, pulled_at=snapshot, prepare_rental=prepare)
        host = 'http://%s:%s' % site.httpd.server_address
        for width, motion in ((390, 'reduce'), (1440, 'no-preference')):
            page = browser.new_page(viewport={'width':width,'height':880}, reduced_motion=motion,
                                    timezone_id='America/New_York')
            try:
                page.context.add_cookies([{'name':'s','value':server._session('client'),'url':host}])
                page.goto(host + '/#onhire')
                holder = page.locator('.oh-gear-holder[data-holder="Alex Smith"]')
                note = holder.locator('.oh-held-note')
                expect(note).to_have_text('Held over 24 hours · 1 asset at the rental snapshot')
                expect(holder).to_have_attribute('data-aged-assets','1')
                expect(holder.locator('h4')).to_contain_text('Alex Smith')
                expect(holder.locator('.oh-shift-badge')).to_have_accessible_name('Day shift')
                expect(holder.locator('[data-report-action="print"]')).to_be_enabled()
                expect(holder.locator('[data-held-over-day] .oh-gear-id')).to_have_text('T0')
                expect(holder.locator('[data-held-over-day] .oh-hire-age')).to_have_text('Held over 24 hours')
                expect(holder.locator('.oh-gear-piece:not([data-held-over-day]) .oh-gear-id')).to_have_text('T2')
                expect(holder.locator('.oh-gear-piece:not([data-held-over-day]) .oh-hire-age')).to_have_text('1 day on hire')
                expect(page.locator('[data-holder="Other Worker"][data-aged-assets]')).to_have_count(0)
                expect(page.locator('.oh-gear-company[data-aged-assets]')).to_have_count(0)
                holder.scroll_into_view_if_needed()
                pulse = "(el) => getComputedStyle(el,'::after').animationName"
                if motion == 'no-preference':
                    expect(holder).to_have_class(re.compile(r'liquid-inview'))
                    assert holder.evaluate(pulse) == 'oh-held-border-pulse'
                    assert holder.evaluate("(el) => getComputedStyle(el,'::after').animationIterationCount") == 'infinite'
                else:
                    assert holder.evaluate(pulse) == 'none'
                page.emulate_media(forced_colors='active')
                assert holder.evaluate(pulse) == 'none'
                page.emulate_media(media='print', forced_colors='none')
                assert holder.evaluate(pulse) == 'none'
                page.emulate_media(media='screen')
                page.locator('#oh-q').fill('T2')
                expect(page.locator('[data-aged-assets]')).to_have_count(0)
                page.locator('#oh-q').fill('')
                expect(note).to_be_visible()
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            finally:
                page.close()
    finally:
        site.doCleanups()


if __name__ == '__main__':
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=shutil.which('chromium'))
        for stale in (True, False):
            site = PortalHTTPCase()
            site.setUp()
            try:
                pulled_at = dt.datetime(2026, 11, 29, 23) if stale else dt.datetime(2026, 11, 30, 9)
                publish(site.root, pulled_at=pulled_at, prepare_rental=lambda sheet: stock_rows(sheet, stale))
                if stale:
                    # Model the tagged, already published renderer with no final-shift feature.
                    # Opening it over HTTP must upgrade its presentation without rewriting the export.
                    saved_report = site.root / 'report.html'
                    old, helpers = re.subn(rb'<script data-final-handback>.*?</script>', b'',
                                           saved_report.read_bytes(), count=1, flags=re.S)
                    old = re.sub(rb'<style data-mmg-name-ratings(?:="[^"]*")?>.*?</style>', b'',
                                 old, count=1, flags=re.S)
                    old, renderers = re.subn(rb'(<script data-onhire-gear>).*?(</script>)',
                                             rb'\1/* existing register */\2', old, count=1, flags=re.S)
                    assert helpers == renderers == 1
                    saved_report.write_bytes(old)
                    exercise(browser, site, width=390, as_at=dt.datetime(2026, 11, 29, 23, 45, tzinfo=AEST),
                             stale=True, before=True)
                for width in (390, 1440):
                    exercise(browser, site, width=width, as_at=dt.datetime(2026, 11, 30, 9, 15, tzinfo=AEST),
                             stale=stale)
                if stale:
                    assert saved_report.read_bytes() == old
            finally:
                site.doCleanups()
        held_duration(browser)
        browser.close()
    print('Final-shift handback and 24-hour holding checks passed on phone and desktop')
