"""SDS navigation on a generated dashboard, including the standalone print edition."""
import json
import re
import shutil
from playwright.sync_api import expect, sync_playwright
from staff_worker_numbers_browser import PortalHTTPCase, publish, server


def publish_sheets(root):
    publish(root)
    path = root / 'report.html'
    html = path.read_text()
    match = re.search(r'(<script type="text/plain" id="report-snapshot">const D=)(.*?)(</script>)', html, re.S)
    data = json.loads(match[2])
    url = 'https://example.test/supplier-sheet.pdf'
    qr = ('29:1fdcb07f,1046c241,17460e5d,1755d55d,175ce05d,105d8641,1fd5557f,162b00,117619f9,'
          'ca7f1ff,2f0e8c1,92029db,17caca82,1bb27c7f,17c7ed0d,1990aae3,3678a82,1428fc7b,'
          '7e73965,7af7d73,1d71ebf9,173711,1fd9ef5d,10429f10,17569bfa,17407321,1749228f,104a6b0b,1fd7ad7a')
    data['sds'] = [{'status': 'verified', 'document_type': 'sds', 'product': 'Example lubricant',
                    'name': 'Example lubricant', 'code': 'MMG-101', 'supplier': 'Example supplier',
                    'url': url, 'file': '/sds/example.pdf', 'qr': qr}]
    path.write_text(html[:match.start(2)] + json.dumps(data).replace('<', r'\u003c') + html[match.end(2):])


def exercise(browser, host, role, width):
    context = browser.new_context(viewport={'width': width, 'height': 850}, reduced_motion='reduce')
    try:
        context.add_cookies([{'name': 's', 'value': server._session(role), 'url': host}])
        page = context.new_page()
        page.set_default_timeout(5000)
        errors, requests = [], []
        page.on('pageerror', lambda err: errors.append(str(err)))
        page.route('**/inspections/register', lambda route: (requests.append(route.request.url), route.abort()))
        page.goto(host + '/#sds')
        pane = page.locator('#v-sds')
        entry = pane.get_by_role('heading', name='Example lubricant')
        expect(entry).to_be_visible()
        assert page.url.endswith('/?register=sds#registers') and not requests
        expect(page.locator('#section-picker')).to_have_value('registers')
        expect(page.locator('#tab-sds')).to_have_count(0)
        expect(page.locator('.ir-actions')).to_be_hidden()
        expect(page.locator('[data-category="sds"] .ir-nav-count')).to_have_text('1')
        expect(pane.locator('a[href="/sds/example.pdf"]')).to_be_visible()
        pane.locator('#sds-q').fill('absent')
        expect(entry).to_have_count(0)
        page.evaluate("dispatchEvent(new Event('beforeprint'))")
        page.emulate_media(media='print')
        expect(entry).to_be_visible()
        expect(page.locator('.ir-categories')).to_be_hidden()
        expect(page.locator('#v-overview')).to_be_hidden()
        page.evaluate("dispatchEvent(new Event('afterprint'))")
        page.emulate_media(media='screen')
        expect(entry).to_have_count(0)
        pane.locator('#sds-q').fill('MMG-101')
        pane.locator('[data-sds-qr]').click()
        expect(page.locator('#sds-qr-dialog')).to_be_visible()
        page.locator('#sds-qr-dialog button').click()
        page.locator('[data-category="height"]').click()
        expect(pane).to_be_hidden()
        expect(page.locator('[data-ir="status"]')).to_have_attribute('data-error', 'true')
        page.go_back()
        expect(entry).to_be_visible()
        if page.locator('#section-picker').is_visible():
            page.locator('#section-picker').select_option('overview')
        else:
            page.locator('#tab-overview').click()
        expect(pane).to_be_hidden()
        page.go_back()
        expect(entry).to_be_visible()
        page.goto(host + '/?static=1')
        expect(page.locator('#v-registers')).to_have_count(0)
        expect(page.locator('main > #v-sds .sds-entry h3')).to_have_text('Example lubricant')
        page.emulate_media(media='print')
        expect(page.locator('main > #v-sds .sds-entry h3')).to_be_visible()
        assert not errors, errors
    finally:
        context.close()


if __name__ == '__main__':
    case = PortalHTTPCase()
    case.setUp()
    try:
        publish_sheets(case.root)
        host = 'http://%s:%s' % case.httpd.server_address
        with sync_playwright() as playwright:
            with playwright.chromium.launch(executable_path=shutil.which('chromium')) as browser:
                for role, width in [('store', 1440), ('client', 390)]:
                    exercise(browser, host, role, width)
    finally:
        case.doCleanups()
