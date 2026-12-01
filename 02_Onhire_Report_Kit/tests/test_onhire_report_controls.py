"""Check site-client discovery, control layout and report scope in the rendered MMG dashboard."""
import re
import shutil
import sys
import unittest
from pathlib import Path
from urllib.parse import urlsplit

from openpyxl import load_workbook

KIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KIT))
import build_showcase
from test_report_regressions import fixture, report, temporary_site

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipUnless(sync_playwright and shutil.which('chromium'), 'Chromium and Playwright needed')
class OnHireReportControls(unittest.TestCase):
    company = 'Example Engineering'
    worker = 'Worker 0'
    host = 'https://dashboard.test'

    @classmethod
    def setUpClass(cls):
        with temporary_site() as folder:
            fixture(folder, (cls.company, cls.company, 'Other Services'))
            for path in Path(folder, 'Data_SiteIQ').glob('*.xlsx'):
                book = load_workbook(path)
                book['REFERENCE_INFO']['C2'] = '06/11/2026 05:05 AM'
                book.save(path)
                book.close()
            data = build_showcase.build_data(report, folder)
            data['job']['schedule'] = 'MMG synthetic test shutdown'
            data['return_followup'] = {'companies': []}
            row = next(r for r in data['onhire'] if r['who'] == cls.worker)
            data['onhire'].append(dict(row, item='T0-EXTRA'))
            cls.html = build_showcase.render(data, {})
        playwright = sync_playwright().start()
        cls.addClassCleanup(playwright.stop)
        cls.browser = playwright.chromium.launch(executable_path=shutil.which('chromium'),
                                                args=['--no-sandbox', '--disable-dev-shm-usage'])
        cls.addClassCleanup(cls.browser.close)

    def open_page(self, width, *, served=False, status=None, static=False, standalone=False):
        ctx = self.browser.new_context(viewport={'width': width, 'height': 850},
                                       is_mobile=width <= 390, has_touch=width <= 390, reduced_motion='reduce')
        self.addCleanup(ctx.close)
        requests = []
        meta = '<meta name="mmg-onhire-exports" content="enabled">'
        html = self.html.replace('</head>', meta + '</head>', 1) if served else self.html

        def route(req):
            url = urlsplit(req.request.url)
            if url.netloc != 'dashboard.test':
                return req.abort()
            if url.path == '/':
                return req.fulfill(content_type='text/html', body=html)
            if url.path == '/upload/status':
                return req.fulfill(json=status) if status is not None else req.fulfill(status=503)
            if url.path in ('/staff/onhire/report.pdf', '/staff/onhire/print.pdf'):
                self.assertEqual(req.request.method, 'POST')
                self.assertEqual(req.request.headers.get('x-portal'), '1')
                requests.append((url.path, req.request.post_data_json))
                # Stop at the scope boundary before any print, email, or download handler runs.
                return req.fulfill(status=409, json={'error': 'Fixture stopped delivery.'})
            return req.fulfill(status=404)

        ctx.route('**/*', route)
        page = ctx.new_page()
        page.set_default_timeout(3500)
        target = self.host + ('/?static' if static else '/')
        if standalone:
            # An offline document has no portal origin. Some managed Chromium builds disallow file URLs.
            page.goto('about:blank#onhire')
            page.set_content(html, wait_until='domcontentloaded')
        else:
            page.goto(target + '#onhire', wait_until='domcontentloaded')
        return page, requests

    def check_controls(self, actions, requests, target, width):
        expect(actions.locator('button:visible')).to_have_count(3)
        for action in ('print', 'save', 'email'):
            button = actions.locator(f'button[data-report-action="{action}"]')
            expect(button).to_have_accessible_name(re.compile(action, re.I))
            button.scroll_into_view_if_needed()
            rect = button.bounding_box()
            self.assertGreaterEqual(rect['x'], -1)
            self.assertLessEqual(rect['x'] + rect['width'], width + 1)
            self.assertGreaterEqual(rect['height'], 44 if width <= 390 else 24)
            button.focus()
            button.press('Enter')
            dialog = button.page.locator('#oh-report-dialog')
            expect(dialog.get_by_role('alert')).to_have_text('Fixture stopped delivery.')
            self.assertEqual(len(requests), 1)
            path, result = requests.pop()
            self.assertEqual(path, '/staff/onhire/print.pdf' if action == 'print' else '/staff/onhire/report.pdf')
            if 'items' in result:
                result['items'].sort()
            self.assertEqual(result, target)
            dialog.locator('[data-report-close]').click()
            expect(button).to_be_focused()

    def test_live_client_can_export_from_cards_and_detail_drawers_with_status_offline(self):
        for width in (320, 390, 1280):
            with self.subTest(width=width):
                page, requests = self.open_page(width, served=True)
                expect(page.locator('html')).to_have_attribute('data-onhire-exports', '')
                expect(page.locator('#staff-qr')).to_be_hidden()
                page.locator('#oh-q').fill('T0-EXTRA')
                expect(page.locator('#oh-gear .oh-gear-piece')).to_have_count(1)
                company = {'scope': 'company', 'company': self.company}
                worker = dict(company, scope='worker', worker=self.worker, items=['T0', 'T0-EXTRA'])
                card = page.locator('#oh-gear .oh-gear-company')
                self.check_controls(card.locator(':scope > .oh-report-actions'), requests, company, width)
                self.check_controls(card.locator('.oh-gear-holder > .oh-report-actions'), requests, worker, width)

                page.locator('#gs-q').fill(self.company)
                page.locator(f'#gs-r [data-open="co:{self.company}"]').click()
                body = page.locator('#drawer #dbody')
                self.check_controls(body.locator('.oh-report-actions'), requests, company, width)
                body.locator('[data-open="p:WORKER 0"]').first.click()
                self.check_controls(body.locator('.oh-report-actions'), requests, worker, width)
                self.assertFalse(requests)

    def test_return_groups_and_asset_list_keep_the_selected_scope(self):
        page, requests = self.open_page(390, served=True)
        company = {'scope': 'company', 'company': self.company}
        worker = dict(company, scope='worker', worker=self.worker, items=['T0', 'T0-EXTRA'])
        disclosure = page.locator('#oh-analysis > summary')
        disclosure.click()
        page.locator('[data-oh-view="groups"]').click()
        group = page.locator(f'#oh-companies details[data-company="{self.company}"]')
        group.locator('summary').click()
        self.check_controls(group.locator('.oh-company-body > .oh-report-actions'), requests, company, 390)
        worker_link = page.get_by_role('button', name='View assets held by ' + self.worker)
        worker_row = group.locator('.oh-worker-row').filter(has=worker_link)
        self.check_controls(worker_row.locator(':scope > .oh-report-actions'), requests, worker, 390)
        worker_row.get_by_role('button', name='View assets held by ' + self.worker).click()
        self.check_controls(page.locator('#oh-context-actions .oh-report-actions'), requests, worker, 390)
        disclosure.click()
        page.locator(f'#oh-list [data-open="co:{self.company}"]').first.click()
        self.check_controls(page.locator('#drawer #dbody .oh-report-actions'), requests, company, 390)

    def test_capability_fallback_does_not_grant_admin_links(self):
        page, _ = self.open_page(390, status={'onhire_exports': True})
        expect(page.locator('#oh-gear .oh-report-actions button:visible').first).to_be_visible()
        expect(page.locator('#staff-qr')).to_be_hidden()
        self.assertTrue(page.locator('#staff-qr').evaluate('el => el.hidden'))

    def test_without_capability_and_in_offline_or_static_reports_controls_stay_hidden(self):
        for name, options in [('no capability', {'status': {}}), ('standalone document', {'standalone': True}),
                              ('static view', {'served': True, 'static': True, 'status': {'onhire_exports': True}})]:
            with self.subTest(source=name):
                page, requests = self.open_page(390, **options)
                if not options.get('static'):
                    expect(page.locator('#oh-gear .oh-gear-company').first).to_be_visible()
                expect(page.locator('#oh-gear .oh-report-actions button:visible')).to_have_count(0)
                self.assertFalse(requests)


if __name__ == '__main__':
    unittest.main()
