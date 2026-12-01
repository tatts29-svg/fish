"""Check rated and unrated names in a published MMG dashboard, including the saved-copy upgrade."""
import json
import re
import shutil
from io import BytesIO

from PIL import Image, ImageChops

from playwright.sync_api import expect, sync_playwright

from staff_worker_numbers_browser import PortalHTTPCase, publish, server


def seeded_page(path):
    page = path.read_text()
    snapshot = re.search(r'(<script type="text/plain" id="report-snapshot">const D=)(.*?)(</script>)', page, re.S)
    data = json.loads(snapshot[2])
    company = next(c for c in data['return_followup']['companies'] if c['company'] == 'Example Engineering')
    worker = next(w for w in company['holders'] if w['holder'] == 'Alex Smith')
    trainee = {'holder': 'Sam Jones'}
    company['holders'].append(trainee)
    original = next(row for row in data['onhire'] if row['who'] == 'Alex Smith')
    data['onhire'].append(dict(original, who='Sam Jones', item='HALF-TEST', pk='sam-test'))
    data['onhire'].append(dict(original, who='Taylor Green', item='ONE-TEST', pk='taylor-test'))
    for entity, returned in ((company, 6), (worker, 0), (trainee, 3)):
        metric = {'eligible': 8, 'same': returned}
        entity['current'] = {'shift': metric, 'calendar_day': metric, 'by_due': {'eligible': 0, 'same': 0}}
    other = next(c for c in data['return_followup']['companies'] if c != company)
    other['current'] = {'shift': {'eligible': 8, 'same': 9}}
    for holder in other['holders']:
        holder['current'] = {'calendar_day': {'eligible': 4, 'same': 4}}
    alex = next(p for p in data['people'] if p['name'] == 'Alex Smith')
    alex['rating'] = 3.5
    data['people'].append(dict(alex, name='Sam Jones', key='sam-test', rating=4))
    data['people'].append(dict(alex, name='Taylor Green', key='taylor-test', rating=1))
    next(p for p in data['people'] if p['name'] == 'Other Worker')['rating'] = None
    return page[:snapshot.start(2)] + json.dumps(data).replace('<', '\\u003c') + page[snapshot.end(2):]


def expect_building(container):
    rating = container.locator('.mmg-building-rating')
    expect(rating).to_contain_text('Building return rating')
    expect(rating).not_to_contain_text(re.compile(r'Starting star|(?:out of|/)\s*5'))
    outlines = rating.locator('.stars .star-shell')
    expect(outlines).to_have_count(5)
    expect(outlines.first).to_have_css('fill', 'none')
    assert outlines.first.evaluate('e => getComputedStyle(e).stroke') not in ('none', 'transparent')
    expect(rating.locator('.star-earned')).to_have_count(0)


def snapshot(stars):
    return Image.open(BytesIO(stars.screenshot(animations='allow'))).convert('RGB')


def assert_pixels(stars, score):
    # Check interior samples on both sides of each centre, and the outline itself
    # on unfilled slots. A CSS filter on a clipped nested SVG previously painted all five.
    image = snapshot(stars)
    width, height = image.size
    for slot in range(5):
        for fraction in (.38, .62):
            sample = image.getpixel((int(width * (slot + fraction) / 5), int(height * .48)))
            r, g, b = sample
            orange = r > 145 and r - g > 30 and g - b > 12
            assert orange == (slot + fraction < score), (score, slot, fraction, sample)
        if slot >= score:
            box = image.crop((round(width * slot / 5), 0, round(width * (slot + 1) / 5), height))
            neutral_outline = sum(n for n, rgb in box.getcolors(box.width * box.height) if min(rgb) > 80 and max(rgb) - min(rgb) < 65)
            assert neutral_outline >= 6, (score, slot, 'missing outline', neutral_outline)


def glow_phase(stars, high):
    # Wait for the browser's own repeating animation without pausing, seeking or
    # speeding up the clock. Stay beyond the entrance and at least six seconds in.
    handle = stars.element_handle()
    stars.page.wait_for_function('''([stars, high]) => {
        const a = stars.getAnimations({subtree:true}).find(a => a.animationName === 'mmg-star-glow');
        if (!a || a.currentTime < 6100 || a.playState !== 'running' || a.playbackRate !== 1) return false;
        const progress = a.effect.getComputedTiming().progress;
        return high ? progress >= .46 && progress <= .51 : progress >= .01 && progress <= .065;
    }''', arg=[handle, high], timeout=16000)
    return snapshot(stars)


def check_motion(star, reduced_motion, location):
    star.scroll_into_view_if_needed()
    expect(star).to_have_class(re.compile('liquid-inview'))
    if reduced_motion == 'reduce':
        low = snapshot(star)
        star.page.wait_for_timeout(1150)
        assert ImageChops.difference(low, snapshot(star)).getbbox() is None, location
        return
    low = glow_phase(star, False)
    high = glow_phase(star, True)
    change = ImageChops.difference(low, high)
    changed = sum(n for n, rgb in change.getcolors(change.width * change.height) if max(rgb) >= 12)
    assert changed > low.width * low.height * .02, (location, low.size, changed, 'no visible glow')
    print(f'{location}: {changed} star pixels changed between low and high glow after six seconds', flush=True)


def exercise(browser, host, width, reduced_motion, *, sample_motion=False):
    ctx = browser.new_context(viewport={'width': width, 'height': 900}, device_scale_factor=2 if width <= 390 else 1, reduced_motion=reduced_motion)
    try:
        ctx.add_cookies([{'name':'s','value':server._session('testmanager'),'url':host}])
        page = ctx.new_page()
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(host + '/#onhire')
        company = page.locator('.oh-gear-company[data-company="Example Engineering"]')
        worker = company.locator('[data-holder="Alex Smith"]')
        rating = worker.locator('h4 .oh-name-rating')
        expect(company.locator('h3 .oh-name-rating')).to_have_accessible_name('Same-shift return rating this shutdown: 4 out of 5')
        expect(rating).to_have_accessible_name('Same-shift return rating this shutdown: 1 out of 5')
        half = company.locator('[data-holder="Sam Jones"] h4 .oh-name-rating')
        expect(half).to_have_accessible_name('Same-shift return rating this shutdown: 2.5 out of 5')
        for stars, score in [(rating.locator('.stars'), 1), (company.locator('h3 .stars'), 4),
                             (half.locator('.stars'), 2.5), (page.locator('[data-holder="Other Worker"] h4 .stars'), 0)]:
            assert_pixels(stars, score)
        expect(worker.locator('.oh-gear-record .stars')).to_have_count(0)
        expect(worker.locator('h4 .staff-badge-number')).to_have_text('Badge no. 003')
        for heading in (page.locator('.oh-gear-company').nth(1).locator('h3'), page.locator('[data-holder="Other Worker"] h4')):
            expect_building(heading)
        for unknown in ('', 'Holder unconfirmed', 'Store account', 'MMG Free Issue'):
            assert page.evaluate('name => window.MMGOnHireGear.buildingRating(name)', unknown) == ''
        expect(page.locator('[data-holder="Other Worker"] .oh-gear-record')).to_contain_text('Same-shift returns need issue and return times.')
        star = rating.locator('.stars')
        assert star.bounding_box()['width'] >= 100
        expected_motion = 'none' if reduced_motion == 'reduce' else 'mmg-rating-appear'
        assert star.evaluate('(e) => getComputedStyle(e).animationName') == expected_motion
        star.scroll_into_view_if_needed()
        expect(star).to_have_class(re.compile('liquid-inview'))
        halo = star.locator('.star-halo').first
        expect(halo).to_have_css('animation-name', 'none' if reduced_motion == 'reduce' else 'mmg-star-glow')
        if sample_motion:
            check_motion(star, reduced_motion, f'{width}px On hire')
        building = page.locator('[data-holder="Other Worker"] h4 .mmg-building-rating .stars')
        building.scroll_into_view_if_needed()
        shell = building.locator('.star-halo').first
        expect(shell).to_have_css('animation-name', 'none' if reduced_motion == 'reduce' else 'mmg-rating-outline')
        page.emulate_media(forced_colors='active')
        expect(shell).to_have_css('animation-name','none')
        page.emulate_media(forced_colors='none')
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        page.emulate_media(media='print')
        expect(halo).to_have_css('animation-name', 'none')
        expect(shell).to_have_css('animation-name', 'none')
        page.emulate_media(media='screen')
        page.goto(host + '/#people')
        expect(page.locator('.oh-gear-company[data-company="Example Engineering"] h3 .stars .star-halo').first).to_have_css('animation-name','none')
        entry = page.locator('.pp-entry').filter(has_text='Alex Smith')
        expect(entry.locator('.stars')).to_have_accessible_name('3.5 out of 5')
        assert entry.locator('.stars').bounding_box()['width'] >= 100
        assert entry.locator('.pp-identity').bounding_box()['x'] + entry.locator('.pp-identity').bounding_box()['width'] <= entry.locator('.pp-rating').bounding_box()['x'] + 1
        sam = page.locator('.pp-entry').filter(has_text='Sam Jones')
        taylor = page.locator('.pp-entry').filter(has_text='Taylor Green')
        assert_pixels(taylor.locator('.stars'), 1)
        assert_pixels(sam.locator('.stars'), 4)
        assert_pixels(entry.locator('.stars'), 3.5)
        if sample_motion:
            check_motion(entry.locator('.stars'), reduced_motion, f'{width}px People row')
        entry.click()
        detail = page.locator('#dbody')
        person_stars = detail.locator('.dh .stars')
        expect(person_stars).to_have_accessible_name('3.5 out of 5')
        assert person_stars.bounding_box()['width'] >= 130
        assert_pixels(person_stars, 3.5)
        if sample_motion:
            check_motion(person_stars, reduced_motion, f'{width}px worker drawer')
        detail.locator('[data-open^="co:"]').click()
        alex_chip = detail.locator('.chip').filter(has_text='Alex Smith').locator('.stars')
        assert_pixels(alex_chip, 3.5)
        assert_pixels(detail.locator('.chip').filter(has_text='Taylor Green').locator('.stars'), 1)
        assert_pixels(detail.locator('.chip').filter(has_text='Sam Jones').locator('.stars'), 4)
        if sample_motion:
            check_motion(alex_chip, reduced_motion, f'{width}px company worker chip')
        page.locator('#dclose').click()
        for person, score in ((sam, 4), (taylor, 1)):
            person.click()
            assert_pixels(detail.locator('.dh .stars'), score)
            page.locator('#dclose').click()
        new_worker = page.locator('.pp-entry').filter(has_text='Other Worker')
        expect_building(new_worker)
        assert_pixels(new_worker.locator('.stars'), 0)
        new_worker.click()
        details = page.locator('#dbody')
        expect_building(details.locator('.dh'))
        assert_pixels(details.locator('.dh .stars'), 0)
        details.locator('[data-open^="co:"]').click()
        expect(details.locator('.dh h3')).to_contain_text('Other Example')
        expect_building(details.locator('.dh'))
        unrated_chip = details.locator('.chip').filter(has_text='Other Worker')
        expect_building(unrated_chip)
        assert_pixels(unrated_chip.locator('.stars'), 0)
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
                exercise(browser, host, width, 'no-preference', sample_motion=width in (320,1440))
            for version in (2, 3):
                old = re.sub(r'<style data-mmg-name-ratings="4">.*?</style>',
                             f'<style data-mmg-name-ratings="{version}">/* previous version */</style>',
                             page, count=1, flags=re.S)
                assert old != page
                old = old.replace('  if (window.MMGOnHireGear?.drawStars) return window.MMGOnHireGear.drawStars(score,size);\n', '')
                assert 'MMGOnHireGear?.drawStars' not in old
                if version == 2:
                    old = old.replace('?.buildingRating?.(p.name)', '?.startingStar?.(p.name)')
                    assert '?.startingStar?.(p.name)' in old
                old = re.sub(r'(<script data-final-handback>).*?(</script>)', r'\1/* old helper */\2', old, count=1, flags=re.S)
                old = re.sub(r'(<script data-onhire-gear>).*?(</script>)', r'\1/* saved renderer */\2', old, count=1, flags=re.S)
                path.write_text(old)
                if version == 3:
                    exercise(browser, host, 390, 'no-preference', sample_motion=True)
                    exercise(browser, host, 1440, 'reduce', sample_motion=True)
                else:
                    exercise(browser, host, 390, 'reduce', sample_motion=True)
                assert path.read_text() == old
            browser.close()
    finally:
        site.doCleanups()
    print('Verified name ratings on 320, 390, 768, 1440 and 3840px screens, reduced motion, print and saved dashboards')
