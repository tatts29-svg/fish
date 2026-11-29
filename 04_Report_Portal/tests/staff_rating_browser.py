"""Check rated and unrated names in a published MMG dashboard, including the saved-copy upgrade."""
import json
import re
import shutil

from playwright.sync_api import expect, sync_playwright

from staff_worker_numbers_browser import PortalHTTPCase, publish, server


def seeded_page(path):
    page = path.read_text()
    snapshot = re.search(r'(<script type="text/plain" id="report-snapshot">const D=)(.*?)(</script>)', page, re.S)
    data = json.loads(snapshot[2])
    company = next(c for c in data['return_followup']['companies'] if c['company'] == 'Example Engineering')
    worker = next(w for w in company['holders'] if w['holder'] == 'Alex Smith')
    for entity, returned in ((company, 7), (worker, 6)):
        metric = {'eligible': 8, 'same': returned}
        entity['current'] = {'shift': metric, 'calendar_day': metric, 'by_due': {'eligible': 0, 'same': 0}}
    other = next(c for c in data['return_followup']['companies'] if c != company)
    other['current'] = {'shift': {'eligible': 8, 'same': 9}}
    for holder in other['holders']:
        holder['current'] = {'calendar_day': {'eligible': 4, 'same': 4}}
    next(p for p in data['people'] if p['name'] == 'Alex Smith')['rating'] = 3.5
    return page[:snapshot.start(2)] + json.dumps(data).replace('<', '\\u003c') + page[snapshot.end(2):]


def exercise(browser, host, width, reduced_motion):
    ctx = browser.new_context(viewport={'width': width, 'height': 900}, reduced_motion=reduced_motion)
    try:
        ctx.add_cookies([{'name':'s','value':server._session('testmanager'),'url':host}])
        page = ctx.new_page()
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(host + '/#onhire')
        company = page.locator('.oh-gear-company[data-company="Example Engineering"]')
        worker = company.locator('[data-holder="Alex Smith"]')
        rating = worker.locator('h4 .oh-name-rating')
        expect(company.locator('h3 .oh-name-rating')).to_have_accessible_name('Same-shift return rating this shutdown: 4.5 out of 5')
        expect(company.locator('h3 .stars svg')).to_have_attribute('width', '90')
        expect(rating).to_have_accessible_name('Same-shift return rating this shutdown: 4 out of 5')
        expect(worker.locator('.oh-gear-record .stars')).to_have_count(0)
        expect(worker.locator('h4 .staff-badge-number')).to_have_text('Badge no. 003')
        expect(page.locator('.oh-gear-company').nth(1).locator('h3 .stars')).to_have_count(0)
        expect(page.locator('[data-holder="Other Worker"] h4 .stars')).to_have_count(0)
        expect(page.locator('[data-holder="Other Worker"] .oh-gear-record')).to_contain_text('Same-shift returns need issue and return times.')
        star = rating.locator('.stars')
        assert star.bounding_box()['width'] >= 100
        expected_motion = 'none' if reduced_motion == 'reduce' else 'mmg-rating-appear'
        assert star.evaluate('(e) => getComputedStyle(e).animationName') == expected_motion
        assert 'drop-shadow' in star.evaluate('(e) => getComputedStyle(e).filter')
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        page.emulate_media(media='print')
        assert star.evaluate('(e) => [getComputedStyle(e).animationName, getComputedStyle(e).filter]') == ['none', 'none']
        page.emulate_media(media='screen')
        page.goto(host + '/#people')
        entry = page.locator('.pp-entry').filter(has_text='Alex Smith')
        expect(entry.locator('.stars')).to_have_accessible_name('3.5 out of 5')
        assert entry.locator('.stars').bounding_box()['width'] >= 100
        assert entry.locator('.pp-identity').bounding_box()['x'] + entry.locator('.pp-identity').bounding_box()['width'] <= entry.locator('.pp-rating').bounding_box()['x'] + 1
        entry.click()
        expect(page.locator('#dbody .stars')).to_have_accessible_name('3.5 out of 5')
        assert page.locator('#dbody .stars').bounding_box()['width'] >= 130
        assert not errors, errors
    finally:
        ctx.close()


if __name__ == '__main__':
    site = PortalHTTPCase()
    site.setUp()
    try:
        publish(site.root)
        path = site.root / 'report.html'
        page = seeded_page(path)
        path.write_text(page)
        host = 'http://%s:%s' % site.httpd.server_address
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=shutil.which('chromium'))
            for width in (320, 768, 1440, 3840):
                exercise(browser, host, width, 'no-preference')
            # Keep the previous final-handback script: this is the version that used tiny stars.
            old = re.sub(r'<style data-mmg-name-ratings>.*?</style>', '', page, count=1, flags=re.S)
            old = re.sub(r'(<script data-onhire-gear>).*?(</script>)', r'\1/* saved renderer */\2', old, count=1, flags=re.S)
            path.write_text(old)
            exercise(browser, host, 390, 'reduce')
            assert path.read_text() == old
            browser.close()
    finally:
        site.doCleanups()
    print('Verified name ratings on 320, 390, 768, 1440 and 3840px screens, reduced motion, print and saved dashboards')
