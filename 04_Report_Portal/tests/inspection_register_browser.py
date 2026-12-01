"""Exercise the delivered MMG register, using real scoped HTTP requests and a temporary ledger."""
import base64
import datetime as dt
import io
import json
import os
import re
import shutil
import uuid
from pathlib import Path
from unittest.mock import patch
from PIL import Image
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
    append('tool', 'TEST-LEAD-202', 'Extension Lead - 240V')
    inventory[-1]['barcode']=''
    append('cons', 'SLING-SKU', 'Sling - Endless - Round - 2T - 3M', 1)
    append('tool', 'ZINI-TEST-RADIO', 'Motorola Radio')
    inventory[-1].update(owner='MMG',barcode='')
    data.setdefault('mmg_asset_barcodes', {})['ZINI-TEST-RADIO']='SD010/002'
    append('tool', 'ZINI-TEST-PACK', 'Motorola Radio Battery')
    inventory[-1].update(owner='MMG',barcode='')
    data['mmg_asset_barcodes']['ZINI-TEST-PACK']='SD010/003'
    append('tool','TOOL-PACK-004','Milwaukee M18 battery 5.0 Ah')
    inventory[-1].update(barcode='',family='Cordless Equipment',product='Power Tool Battery')
    append('tool','CHARGER-005','M18 battery charger 240V')
    inventory[-1].update(barcode='',family='Electrical',product='Battery Charger')
    def picture(size, colour):
        encoded = io.BytesIO()
        Image.new('RGB', (size, size), colour).save(encoded, format='PNG')
        return 'data:image/png;base64,' + base64.b64encode(encoded.getvalue()).decode()

    light = 'Earth Leakage Power Pack Device - 15A'
    index = len(data['pics'])
    data['pics'].append(picture(20, '#334455'))
    data.setdefault('detail_pics', {})[str(index)] = picture(55, '#446688')
    data['tools'][light.upper()] = dict(name=light, pic=index, var='TEST-RG', own='Coates')
    data['assets'].append(dict(i='TEST-RG-301', dk=light.upper(), own='Coates'))
    data['utilisation']['variants'].append(dict(name=light, variant='TEST-RG', assets=[{'id':'TEST-RG-301'}], pic=index))
    stock = len(data['cpics'])
    data['cpics'].append(picture(24, '#ddeeff'))
    data['clines'].append(dict(sku='SLING-SKU', name='Sling - Endless - Round - 2T - 3M', cp=stock))
    updated = html[:marker.start(2)] + json.dumps(data).replace('<',r'\u003c') + html[marker.end(2):]
    path.write_text(updated)
    return updated


def check_tag_calendar(browser, host, root):
    context = browser.new_context(viewport={'width': 390, 'height': 850}, reduced_motion='reduce')
    try:
        context.add_cookies([{'name': 's', 'value': server._session('client'), 'url': host}])
        page = context.new_page()
        page.clock.install(time=dt.datetime.fromisoformat('2026-11-30T23:55:00+10:00'))
        pane = page.locator('#v-registers')
        guide = pane.locator('[data-ir="tag-guide"]')
        for date, selected in [('2026-11-30', 'yellow'), ('2026-12-01', 'red')]:
            with patch('inspection_store._now', return_value=dt.datetime.fromisoformat(date + 'T00:01:00+10:00')):
                if selected == 'yellow':
                    server.inspection_store.submit(root, 'inspection', {
                        'request_id': str(uuid.uuid4()), 'asset_id': 'rental:charger-005', 'inspected_on': '2026-11-01',
                        'result': 'pass', 'inspector': 'Test Controller', 'due_on': '2026-11-30'})
                    page.goto(host + '/?register=electrical#registers')
                else:
                    page.clock.fast_forward(6 * 60 * 1000)
                expect(guide).to_be_visible()
                periods = guide.locator('.ir-tag-period')
                expect(periods).to_have_count(4)
                for colour, span in [('red', 'Dec.*Feb'), ('green', 'Mar.*May'),
                                     ('blue', 'Jun.*Aug'), ('yellow', 'Sep.*Nov')]:
                    period = guide.locator(f'.ir-tag-period[data-colour="{colour}"]')
                    expect(period).to_contain_text(re.compile(colour, re.I))
                    expect(period).to_contain_text(re.compile(span, re.I | re.S))
                expect(guide.locator('[aria-current="date"]')).to_have_attribute('data-colour', selected)
                pane.get_by_role('searchbox').fill('TEST-LEAD-202')
                badge = pane.locator('.ir-open [data-state="declared"]')
                expect(badge).to_have_attribute('data-colour', 'yellow')
                expect(badge).to_contain_text(re.compile('yellow', re.I))
                expect(pane.locator('[data-ir="coates"] .ir-declaration')).to_have_attribute('data-colour', 'yellow')
                pane.get_by_role('searchbox').fill('CHARGER-005')
                outcome = pane.locator('.ir-open .ir-pill')
                expect(outcome).to_have_attribute('data-state', 'due' if selected == 'yellow' else 'overdue')
                expect(pane.locator('.ir-open .ir-pill[data-colour]')).to_have_count(0)
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    finally:
        context.close()


def exercise(browser, host, role, width):
    context = browser.new_context(viewport={'width':width, 'height':850}, reduced_motion='reduce')
    try:
        context.add_cookies([{'name':'s', 'value':server._session(role), 'url':host}])
        page = context.new_page()
        page.set_default_timeout(5000)
        errors, calls = [], []
        page.on('pageerror',lambda error:errors.append(error.stack or str(error)))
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
        expect(pane.locator('[data-category="other"]')).to_have_count(0)
        expect(pane.get_by_role('link',name='Download Excel')).to_have_attribute('href','/inspections/register.xlsx')
        search=pane.get_by_role('searchbox')
        search.fill('TEST-RG-301')
        row=pane.locator('.ir-open')
        expect(row).to_have_count(1)
        expect(row).to_contain_text('Coates asset no. TEST-RG-301')
        expect(row).to_contain_text('Scan barcode COA~0321')
        thumb = row.locator('img.ir-product-image')
        expect(thumb).to_have_js_property('naturalWidth', 20)
        expect(thumb).to_have_attribute('loading', 'lazy')
        expect(thumb).to_have_attribute('alt', '')
        if role == 'client':
            thumb_path = thumb.get_attribute('src')
            frame = row.locator('.ir-product-photo')
            initial = frame.bounding_box()
            page.route('**' + thumb_path, lambda route: route.fulfill(status=404, body=''))
            page.reload()
            search.fill('TEST-RG-301')
            expect(frame).to_have_attribute('aria-label', 'Product photo unavailable')
            expect(row.locator('img')).to_have_count(0)
            fallback = frame.bounding_box()
            assert (initial['width'], initial['height']) == (fallback['width'], fallback['height'])
            page.unroute('**' + thumb_path)
        search.fill('COA~0321')
        expect(row).to_contain_text('Coates asset no. TEST-RG-301')
        row.click()
        dlg=pane.locator('dialog[data-ir="dialog"]')
        detail_image = dlg.locator('.ir-product-photo-detail img')
        expect(detail_image).to_have_js_property('naturalWidth', 55)
        expect(detail_image).to_have_attribute('alt', re.compile('Product reference.*Earth Leakage'))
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
        for code in ['SD010/002','SD010/003','TOOL-PACK-004']:
            search.fill(code)
            expect(row).to_have_count(0)
        search.fill('TEST-LEAD-202')
        expect(row.locator('.ir-photo-missing')).to_have_attribute('aria-label', 'Product photo unavailable')
        expect(row.locator('img')).to_have_count(0)
        if role=='store':
            expect(row.locator('.ir-pill')).to_contain_text('Coates compliant')
            expect(row.locator('.ir-pill')).to_have_attribute('data-colour','yellow')
        expect(pane.locator('[data-ir="coates"]')).to_contain_text('Electrical test ID')
        expect(pane.locator('[data-ir="coates"]')).to_contain_text('Electrical tester')
        expect(pane.locator('[data-ir="coates"]')).to_contain_text('Test Register Controller')
        row.click()
        expect(dlg.locator('.ir-declaration')).to_contain_text('Coates compliant')
        expect(dlg.get_by_role('heading',name='Workbook details')).to_be_visible()
        expect(dlg.locator('.ir-facts')).to_contain_text('TEST-CHECK-18')
        if role=='store':
            expect(dlg).to_contain_text('No individual inspection result recorded.')
            expect(dlg.locator('[data-ir="detail"] > .ir-pill')).to_have_attribute('data-colour','yellow')
            expect(dlg.locator('[data-ir="detail"] > .ir-pill')).to_contain_text('Coates compliant')
            dlg.get_by_role('button',name='Record inspection').click()
            dlg.get_by_label('Inspection date').fill(yesterday)
            dlg.get_by_label('Inspection result').select_option('fail')
            dlg.get_by_label('Inspected by').fill('Test Site Inspector')
            dlg.get_by_role('button',name='Save inspection').click()
            expect(dlg.get_by_role('status')).to_have_text('Inspection recorded.')
        expect(dlg.locator('[data-ir="detail"] > .ir-pill')).to_have_text('Failed')
        expect(dlg.locator('[data-ir="detail"] > .ir-pill[data-colour]')).to_have_count(0)
        dlg.get_by_role('button',name='Close asset details').click()
        expect(row.locator('.ir-pill')).to_have_text('Failed')
        expect(row.locator('.ir-pill[data-colour]')).to_have_count(0)
        followup=pane.get_by_role('button',name='Failed · 1')
        followup.click()
        expect(followup).to_have_attribute('aria-pressed','true')
        expect(row).to_have_count(1)
        pane.get_by_role('button',name='Clear filters').click()
        pane.get_by_role('button',name='Radios',exact=True).click()
        expect(pane.locator('[data-ir="tag-guide"]')).to_be_hidden()
        expect(pane.locator('[data-ir="metrics"]')).to_contain_text('Serial to add')
        labels=pane.locator('[data-ir="radio-labels"]')
        search.fill('DEMO456')
        expect(row).to_have_count(0)
        expect(labels.locator('li')).to_be_visible()
        expect(labels.locator('li')).to_contain_text('SD010/099')
        expect(labels.locator('li')).to_contain_text('Inventory link pending')
        search.fill('DEMO123')
        expect(row).to_have_count(1)
        expect(labels.locator('li')).to_contain_text('Provisional reading DEMO123')
        row.click()
        expect(dlg.get_by_role('heading',name='Handset label')).to_be_visible()
        expect(dlg).to_contain_text('Provisional reading · DEMO123')
        if role=='store':
            dlg.get_by_role('button',name='Add serial number',exact=True).click()
            dlg.get_by_label('Serial number on the equipment').fill('MOTOROLA-TEST-766')
            dlg.get_by_role('button',name='Save serial number',exact=True).click()
            expect(dlg.get_by_role('status')).to_have_text('Serial number saved.')
        else:
            expect(dlg.get_by_role('button',name='Edit serial number')).to_have_count(0)
        expect(dlg).to_contain_text('MOTOROLA-TEST-766')
        expect(dlg.locator('[data-ir="detail"] > .ir-pill')).to_contain_text('MMG testing confirmed · November 2026')
        expect(dlg).to_contain_text('No individual inspection result recorded.')
        dlg.get_by_role('button',name='Close asset details').click()
        pane.get_by_role('button',name='Radio batteries',exact=True).click()
        expect(pane.locator('[data-ir="tag-guide"]')).to_be_hidden()
        expect(row).to_have_count(0)
        search.fill('SD010/003')
        expect(row).to_have_count(1)
        expect(row).to_contain_text('MMG asset mark SD010/003')
        expect(row).not_to_contain_text('Serial')
        expect(pane.locator('[data-ir="metrics"]')).to_contain_text('Asset mark recorded')
        expect(pane.get_by_label('Serial number',exact=True)).not_to_be_visible()
        expect(pane.locator('[data-ir="guide"]')).to_contain_text('Yellow tag')
        expect(pane.locator('[data-ir="guide"]')).to_contain_text('November 2026')
        row.click()
        expect(dlg.get_by_role('button',name='Add serial number')).to_have_count(0)
        if role=='store':
            dlg.get_by_role('button',name='Record inspection').click()
            expect(dlg.locator('[name="serial"]')).to_have_count(0)
            dlg.get_by_label('Inspection date').fill(yesterday)
            dlg.get_by_label('Inspection result').select_option('pass')
            dlg.get_by_label('Inspected by').fill('Test Pack Controller')
            dlg.get_by_role('button',name='Save inspection').click()
            expect(dlg.get_by_role('status')).to_have_text('Inspection recorded.')
        expect(dlg.locator('.ir-history')).to_contain_text('Test Pack Controller')
        dlg.get_by_role('button',name='Close asset details').click()
        pane.get_by_role('button',name='Battery gear',exact=True).click()
        expect(pane.locator('[data-ir="tag-guide"]')).to_be_hidden()
        expect(row).to_contain_text('MMG asset mark SD010/003')
        expect(row).not_to_contain_text('Serial')
        search.fill('TOOL-PACK-004')
        expect(row).to_have_count(1)
        expect(row).not_to_contain_text('Serial')
        row.click()
        expect(dlg.get_by_role('button',name='Add serial number')).to_have_count(0)
        dlg.get_by_role('button',name='Close asset details').click()
        search.fill('CHARGER-005')
        expect(row).to_contain_text('Serial to add')
        row.click()
        expect(dlg.get_by_role('button',name='Add serial number')).to_have_count(1 if role=='store' else 0)
        dlg.get_by_role('button',name='Close asset details').click()
        search.fill('')
        catalogue=page.request.get(host+'/inspections/register').json()
        eligible=[a for a in catalogue['assets'] if 'battery' in a['registers'] and a['serial_applicable']]
        recorded=sum(bool(a.get('serial')) for a in eligible)
        for label,expected in [('Serial recorded',recorded),('Serial to add',len(eligible)-recorded)]:
            expect(pane.locator('.ir-metric').filter(has_text=label).locator('dd')).to_have_text(str(expected))
        pane.get_by_label('Serial number',exact=True).select_option('needed')
        expect(row.filter(has_text='TOOL-PACK-004')).to_have_count(0)
        expect(row.filter(has_text='SD010/003')).to_have_count(0)
        search.fill('MOTOROLA-TEST-766')
        pane.get_by_label('Serial number',exact=True).select_option('needed')
        expect(row).to_have_count(0)
        pane.get_by_label('Serial number',exact=True).select_option('recorded')
        expect(row).to_have_count(1)
        expect(row).to_contain_text('SD010/002')
        pane.get_by_role('button',name='Clear filters').click()
        if role=='store':
            pane.get_by_role('button',name='Add an asset',exact=True).click()
            dlg.get_by_label('Equipment description').fill('Milwaukee M18 battery 5.0 Ah')
            dlg.get_by_label('Individual asset mark').fill('PACK-LOG-007')
            expect(dlg.locator('[name="serial"]')).to_have_count(0)
            dlg.get_by_role('button',name='Add asset',exact=True).click()
            expect(dlg.get_by_role('status')).to_have_text('Asset added.')
            expect(dlg.get_by_role('button',name='Add serial number')).to_have_count(0)
            dlg.get_by_role('button',name='Close asset details').click()
        for section in ('Height safety','Lifting and rigging'):
            pane.get_by_role('button',name=section,exact=True).click()
            expect(pane.locator('[data-ir="tag-guide"]')).to_be_visible()
            declaration=pane.locator('[data-ir="coates"]')
            expect(declaration).to_contain_text('Coates')
            expect(declaration).to_contain_text('Inspector')
            expect(declaration).to_contain_text('Test Rigging Inspector')
        if role=='store':
            line=pane.locator('.ir-stock-row').filter(has_text='SLING-SKU')
            expect(line).to_be_visible()
            expect(line.locator('img.ir-product-image')).to_have_js_property('naturalWidth', 24)
            line.get_by_role('button',name='Add physical item').click()
            expect(dlg.locator('select[name="category"] option[value="other"]')).to_have_count(0)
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
            page.goto(host+'/?register=other#registers')
            expect(pane.locator('[data-ir="title"]')).to_have_text('Electrical test and tag')
            expect(page).to_have_url(host+'/?register=electrical#registers')
            for key,label in [('radio','Radios'),('radio_battery','Radio batteries'),('battery','Battery gear'),('constructor','Electrical test and tag')]:
                page.goto(host+'/?register='+key+'#registers')
                expect(pane.locator('[data-ir="title"]')).to_have_text(label)
            context.clear_cookies()
            page.goto(host+'/?register=radio_battery#registers')
            page.locator('input[name="username"]').fill('client')
            page.locator('input[name="password"]').fill('test-password')
            page.locator('form[action^="/login"] button[type="submit"]').click()
            expect(pane.locator('[data-ir="title"]')).to_have_text('Radio batteries')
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
        fixture=case.root/'inspection-source.json'
        declarations={group:{'label':'Coates compliant','category':group,'company':'Coates','inspector':'Test Rigging Inspector','month':'2026-11'} for group in ('height','lifting')}
        declarations['electrical']={'label':'Coates compliant','category':'electrical','company':'Coates','inspector':'Test Register Controller','test_no':'TEST-CHECK-18','month':'2026-11'}
        fixture.write_text(json.dumps({'assets':{'rental:test-lead-202':{'category':'electrical','workbook_evidence':{'electrical_test_no':'TEST-CHECK-18','inspection_month':'2026-11'}}},
                                       'stock_lines':{},'mmg_asset_ids':['rental:zini-test-radio'],
                                       'coates_asset_ids':['rental:test-lead-202'],
                                       'coates_declarations':declarations}))
        host='http://%s:%s' % case.httpd.server_address
        readings=json.dumps([{'mark':'SD010/002','candidate':'DEMO123'},{'mark':'SD010/099','serial':'DEMO456'}])
        with patch.dict(os.environ,{'MMG_REGISTER_WORKBOOK_FILE':str(fixture),'MMG_RADIO_LABELS':readings}), sync_playwright() as playwright:
            browser=playwright.chromium.launch(executable_path=shutil.which('chromium'))
            check_tag_calendar(browser,host,case.root)
            exercise(browser,host,'store',390)
            exercise(browser,host,'client',1440)
            browser.close()
        assert (case.root/'report.html').read_text()==original
        print('Mobile and desktop register checks passed, including owner declarations, handset serials, battery pack markings and sling enrolment.')
    finally:
        case.doCleanups()
