"""Exercise the delivered MMG register, using real scoped HTTP requests and a temporary ledger."""
import datetime as dt
import json
import re
import shutil
from pathlib import Path
from playwright.sync_api import expect, sync_playwright
from staff_worker_numbers_browser import PortalHTTPCase, publish, server


def seed_report(root):
    publish(root)
    path = root / 'report.html'
    html = path.read_text()
    marker = re.search(r'(<script type="text/plain" id="report-snapshot">const D=)(.*?)(</script>)', html, re.S)
    data = json.loads(marker[2])
    inventory = data['stocktake']['rows']
    def append(kind, code, title, stock=1):
        row = next((x for x in inventory if x['kind'] == kind), inventory[0]).copy()
        row.update(kind=kind, key=code, name=title, expected=stock, owner='Coates' if kind=='tool' else 'MMG', storage_unit='Test store',
                   barcode='COA~0321' if kind=='tool' else '')
        inventory.append(row)
    append('tool', 'TEST-RG-301', 'Earth Leakage Power Pack Device - 15A')
    append('cons', 'SLING-SKU', 'Sling - Endless - Round - 2T - 3M', 1)
    updated = html[:marker.start(2)] + json.dumps(data).replace('<',r'\u003c') + html[marker.end(2):]
    path.write_text(updated)
    return updated


def exercise(browser, host, role, width):
    context = browser.new_context(viewport={'width':width, 'height':850}, reduced_motion='reduce')
    try:
        context.add_cookies([{'name':'s', 'value':server._session(role), 'url':host}])
        page = context.new_page()
        page.set_default_timeout(5000)
        errors, calls = [], []
        page.on('pageerror',lambda error:errors.append(str(error)))
        page.on('request',lambda req:calls.append(req.url) if '/inspections/' in req.url else None)
        page.goto(host+'/#overview')
        expect(page.get_by_role('tab',name='Registers',exact=True)).to_have_count(1)
        assert not calls, 'Registers must load when opened.'
        if width < 900:
            page.locator('#section-picker').select_option('registers')
        else:
            page.get_by_role('tab',name='Registers',exact=True).click()
        pane=page.locator('#v-registers')
        expect(pane).to_be_visible()
        expect(pane.get_by_role('link',name='Download Excel')).to_have_attribute('href','/inspections/register.xlsx')
        search=pane.get_by_role('searchbox')
        search.fill('TEST-RG-301')
        row=pane.locator('.ir-open')
        expect(row).to_have_count(1)
        expect(row).to_contain_text('Coates asset no. TEST-RG-301')
        expect(row).to_contain_text('Scan barcode COA~0321')
        search.fill('COA~0321')
        expect(row).to_contain_text('Coates asset no. TEST-RG-301')
        row.click()
        dlg=pane.locator('dialog')
        if role=='store':
            dlg.get_by_role('button',name='Record inspection').click()
            yesterday=(dt.datetime.now(dt.timezone(dt.timedelta(hours=10))).date()-dt.timedelta(days=1)).isoformat()
            dlg.get_by_label('Inspection date').fill(yesterday)
            dlg.get_by_label('Inspection result').select_option('pass')
            dlg.get_by_label('Inspected by').fill('Test Controller')
            dlg.get_by_label('Tag or certificate reference').fill('TAG-301')
            dlg.get_by_label('Notes or follow-up').fill('Inspection fixture')
            dlg.get_by_role('button',name='Save inspection').click()
            expect(dlg.get_by_role('status')).to_have_text('Inspection recorded.')
        expect(dlg.locator('.ir-history')).to_contain_text('TAG-301')
        expect(dlg.get_by_role('button',name='Record inspection')).to_have_count(1 if role=='store' else 0)
        dlg.get_by_role('button',name='Close asset details').click()
        expect(row).to_contain_text('Due date unrecorded')
        search.fill('')
        pane.get_by_role('button',name='Lifting and rigging',exact=True).click()
        if role=='store':
            line=pane.locator('.ir-stock-row').filter(has_text='SLING-SKU')
            expect(line).to_be_visible()
            line.get_by_role('button',name='Add physical item').click()
            dlg.get_by_label('Individual asset mark').fill('SLING-TAG-007')
            dlg.get_by_role('button',name='Add asset',exact=True).click()
            expect(dlg.get_by_role('status')).to_have_text('Asset added.')
            dlg.get_by_role('button',name='Close asset details').click()
        expect(pane.locator('.ir-open').filter(has_text='SLING-TAG-007')).to_be_visible()
        if role=='client':
            expect(pane.get_by_role('button',name='Add an asset')).to_have_count(0)
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        page.reload()
        expect(pane).to_be_visible()
        if role=='client':
            page.goto(host+'/?static=1#registers')
            expect(page.locator('#v-registers')).to_have_count(0)
        assert not errors, errors
    finally:
        context.close()


if __name__=='__main__':
    case=PortalHTTPCase()
    case.setUp()
    try:
        original=seed_report(case.root)
        host='http://%s:%s' % case.httpd.server_address
        with sync_playwright() as playwright:
            browser=playwright.chromium.launch(executable_path=shutil.which('chromium'))
            exercise(browser,host,'store',390)
            exercise(browser,host,'client',1440)
            browser.close()
        assert (case.root/'report.html').read_text()==original
        print('Mobile store submission, desktop client view, stock-line enrolment and saved-dashboard navigation passed.')
    finally:
        case.doCleanups()
