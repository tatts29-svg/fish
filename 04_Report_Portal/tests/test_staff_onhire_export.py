import io
import json
from unittest.mock import patch

from pypdf import PdfReader
from reportlab import rl_config
import test_qr_reports

from test_swms import PortalHTTPCase
import qr_reports


class StaffOnhireExport(PortalHTTPCase):
    endpoint = '/staff/onhire/report.pdf'

    def setUp(self):
        super().setUp()
        self.target = {'scope': 'worker', 'company': 'A Ltd', 'worker': 'Alex Smith', 'items': ['asset-1']}
        self.headers = {'Content-Type': 'application/json', 'X-Portal': '1',
                        'Origin': 'http://%s:%s' % self.httpd.server_address}

    def post(self, user='testmanager', body=None, headers=None):
        return self.request('POST', self.endpoint, user, json.dumps(self.target if body is None else body).encode(),
                            self.headers if headers is None else headers)

    def test_dashboard_roles_and_scope_are_checked_before_rendering(self):
        with patch.object(qr_reports, 'staff_onhire', return_value={'name':'Alex "Smith" / QLD'}) as project, \
             patch('qr_report_pdf.render_pdf', return_value=b'%PDF-scoped') as render:
            self.assertEqual(self.post(user=None)[0], 401)
            self.assertEqual(self.post(headers=dict(self.headers, Origin='https://example.test'))[0], 403)
            self.assertEqual(self.post(body=dict(self.target, items=[]))[0], 400)
            self.assertEqual(self.post(body={'scope':'all','company':'A Ltd'})[0], 400)
            self.assertEqual(self.post(body=dict(self.target, badge='worker-badge'))[0], 400)
            self.assertEqual(self.request('GET', self.endpoint, 'testmanager')[0], 404)
            project.assert_not_called()
            self.assertEqual(self.post(user='client')[0], 200)
            project.assert_called_once_with(str(self.root), self.target, holdings_only=True, print_list=False)
            self.assertEqual(self.post(user='store')[0], 200)
            project.assert_called_with(str(self.root), self.target, holdings_only=False, print_list=False)
            code, headers, data = self.post()
            self.assertEqual((code, headers['Content-Type'], data), (200, 'application/pdf', b'%PDF-scoped'))
            self.assertEqual(headers['Content-Disposition'], 'attachment; filename="mmg-worker-Alex-Smith-QLD-report.pdf"')
            self.assertEqual(headers['Cache-Control'], 'no-store')
            self.assertEqual(project.call_args.args[1], self.target)
            self.assertEqual(render.call_count, 3)
            project.return_value = None
            self.assertEqual(self.post()[0], 409)
            self.assertEqual(render.call_count, 3)

    def test_download_contains_only_the_requested_company_or_workers_records(self):
        sample = test_qr_reports.ScopedReports()
        sample.setUp()
        self.addCleanup(sample.doCleanups)
        for filename in ('qr-identities.json', 'qr-report-data.json'):
            (self.root / filename).write_bytes((sample.dir / filename).read_bytes())
        with patch.object(rl_config, 'pageCompression', 0):
            company = self.post(body={'scope':'company', 'company':'A Ltd'})
            person = self.post(body=dict(self.target, items=['A-1']))
        for response in (company, person):
            self.assertEqual(response[0], 200)
            self.assertTrue(response[2].startswith(b'%PDF-'))
            self.assertIn(b'A-1', response[2])
            self.assertNotIn(b'B-CONFIDENTIAL', response[2])
            self.assertNotIn(b'B-CONSUMABLE', response[2])
        def extracted(response):
            return ' '.join(page.extract_text() for page in PdfReader(io.BytesIO(response[2])).pages)

        self.assertIn('00-aA', extracted(person))
        self.assertNotIn('00-aA', extracted(company))
        self.assertIn(b'OTHER-PRIVATE', company[2])
        self.assertNotIn(b'OTHER-PRIVATE', person[2])

    def test_client_exports_only_current_gear_for_the_selected_subject(self):
        sample = test_qr_reports.ScopedReports()
        sample.setUp()
        self.addCleanup(sample.doCleanups)
        row = sample.facts['hires'][0]
        row.update(item='ZINI-TEST-801', mmg_barcode='SD-801', source_owner='MMG')
        sample.save()
        for filename in ('qr-identities.json', 'qr-report-data.json'):
            (self.root / filename).write_bytes((sample.dir / filename).read_bytes())
        target = dict(self.target, items=['ZINI-TEST-801'])
        with patch.object(rl_config, 'pageCompression', 0):
            company = self.post(user='client', body={'scope':'company', 'company':'A Ltd'})
            worker = self.post(user='client', body=target)
        for response in (company, worker):
            self.assertEqual(response[0], 200)
            self.assertTrue(response[2].startswith(b'%PDF-'))
            self.assertIn(b'SD-801', response[2])
            for excluded in (b'ZINI-TEST-801', b'B-CONFIDENTIAL', b'00-aA', b'Gloves'):
                self.assertNotIn(excluded, response[2])
        self.assertIn(b'OTHER-PRIVATE', company[2])
        self.assertNotIn(b'OTHER-PRIVATE', worker[2])
        self.assertEqual(self.post(user='client',body=dict(target,items=['OTHER-PRIVATE']))[0], 409)
        code, _, status = self.request('GET', '/upload/status', 'client')
        self.assertEqual(code, 200)
        self.assertTrue(json.loads(status)['onhire_exports'])
        self.assertFalse(json.loads(status).get('qr_reports_staff', False))

    def test_all_roles_print_only_current_gear_for_the_selected_subject(self):
        self.endpoint = '/staff/onhire/print.pdf'
        sample = test_qr_reports.ScopedReports()
        sample.setUp()
        self.addCleanup(sample.doCleanups)
        sample.facts['hires'][0].update(item='ZINI-TEST-801', mmg_barcode='SD-801', source_owner='MMG')
        sample.save()
        for filename in ('qr-identities.json', 'qr-report-data.json'):
            (self.root / filename).write_bytes((sample.dir / filename).read_bytes())
        worker = dict(self.target, items=['ZINI-TEST-801'])
        company = {'scope':'company', 'company':'A Ltd'}
        self.assertEqual(self.post(user=None, body=company)[0], 401)
        with patch.object(qr_reports, '_personal_report', side_effect=AssertionError('generated worker history')), \
             patch.object(qr_reports, 'company', side_effect=AssertionError('generated company history')):
            for role in ('testmanager', 'store', 'client'):
                for target in (company, worker):
                    with self.subTest(role=role, subject=target['scope']):
                        status, headers, content = self.post(user=role, body=target)
                        self.assertEqual(status, 200)
                        self.assertIn('-on-hire.pdf', headers['Content-Disposition'])
                        pages = PdfReader(io.BytesIO(content)).pages
                        self.assertEqual(len(pages), 1)
                        text = pages[0].extract_text()
                        self.assertIn('SD-801', text)
                        for excluded in ('ZINI-TEST-801', 'B-CONFIDENTIAL', 'Gloves', 'Store activity'):
                            self.assertNotIn(excluded, text)
                        self.assertEqual('OTHER-PRIVATE' in text, target == company)
                        self.assertEqual('00-aA' in text, target == worker and role != 'client')
                self.assertEqual(self.post(user=role, body=dict(worker, items=['OTHER-PRIVATE']))[0], 409)

    def test_manager_only_private_asset_reference_import_is_idempotent_and_has_no_public_download(self):
        import server
        from mmg_asset_barcodes import PROJECT, PRIVATE_SEED
        endpoint = '/upload/mmg-asset-references'
        row = dict(item='TEST-ASSET-92', mmg_barcode='LAB-0092', source_kind='RENTAL_STOCK',
                   source_schedule='MMG Shutdown July 2026', source_requested='2026-09-01T09:00')
        payload = {'schema':1, 'project':PROJECT, 'entries':[row]}
        def submit(account='testmanager', body=None, headers=None):
            return self.request('POST', endpoint, account, json.dumps(payload if body is None else body).encode(),
                                self.headers if headers is None else headers)
        self.assertEqual(submit(None)[0], 401)
        self.assertEqual(submit('store')[0], 403)
        self.assertEqual(submit('client')[0], 403)
        self.assertEqual(submit(headers=dict(self.headers, Origin='https://other.example'))[0], 403)
        with server._build_lock:
            self.assertEqual(submit()[0], 409)
        self.assertFalse((self.root / PRIVATE_SEED).exists())
        self.assertEqual(submit(body=dict(payload, project='Another project'))[0], 400)
        for added in (1,0):
            code, headers, body = submit()
            self.assertEqual(code, 200)
            self.assertEqual(json.loads(body), {'received':1,'added':added,'total':1})
            self.assertEqual(headers['Cache-Control'], 'no-store')
        self.assertEqual(submit(body=dict(payload, entries=[dict(row, mmg_barcode='LAB-0093')]))[0], 400)
        self.assertEqual(json.loads((self.root / PRIVATE_SEED).read_bytes()), payload)
        for route in (endpoint, '/'+PRIVATE_SEED):
            self.assertEqual(self.request('GET', route, 'testmanager')[0], 404)
