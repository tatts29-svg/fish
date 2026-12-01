import json
from unittest.mock import patch

import test_qr_reports
from test_swms import PortalHTTPCase
from report_delivery import publication_revision


class StaffWorkerNumbers(PortalHTTPCase):
    endpoint = '/staff/onhire/worker-numbers'

    def setUp(self):
        super().setUp()
        self.sample = test_qr_reports.ScopedReports()
        self.sample.setUp()
        self.addCleanup(self.sample.doCleanups)
        self.sample.dir = self.root
        self.sample.person['barcode'] = '003'
        self.sample.save()
        (self.root / 'report.html').write_text('<html><head></head><body></body></html>')

    def numbers(self, role='store'):
        status, headers, body = self.request('GET', self.endpoint, role)
        self.assertEqual(status, 200)
        self.assertEqual(headers['Cache-Control'], 'no-store')
        payload = json.loads(body)
        self.assertEqual(payload['revision'], publication_revision(self.root))
        self.assertEqual(payload['onhire_only'], role == 'client')
        return payload['workers']

    def test_staff_see_exact_number_only_for_unique_current_holder(self):
        self.assertEqual(self.request('GET', self.endpoint)[0], 401)
        self.assertEqual(self.request('GET', self.endpoint, 'testmanager')[0], 200)
        original = self.sample.person
        other = dict(original, name='Absent Worker', hirer='Absent Worker', person_id='other', barcode='S-004')
        self.sample.roster['people'].append(other)
        self.sample.save()
        self.assertEqual(self.numbers(), [{'company':'A Ltd', 'worker':'Alex Smith', 'number':'003', 'person_record':False}])
        self.assertEqual(self.numbers('client'), self.numbers('store'))
        for role in ('client','store','testmanager'):
            body = self.request('GET', '/', role)[2]
            self.assertIn(b'/staff/onhire/worker-numbers', body)
            self.assertNotIn(b'"003"', body)
            self.assertNotIn(b'>003<', body)
        self.sample.roster['disabled_pairs'] = [['alex smith', 'a ltd']]
        self.sample.save()
        self.assertEqual(self.numbers(), [])
        self.sample.roster['disabled_pairs'] = []
        self.sample.roster['blocked_barcodes'] = ['003']
        self.sample.save()
        self.assertEqual(self.numbers(), [])
        self.sample.roster['blocked_barcodes'] = []
        other['barcode'] = '003'
        self.sample.save()
        self.assertEqual(self.numbers(), [])

    def test_manager_also_sees_verified_people_with_only_recorded_activity(self):
        person = dict(self.sample.person, hirer='Prior Holder', name='Prior Holder', person_id='stable-P', barcode='090')
        absent = dict(person, hirer='Absent', name='Absent', person_id='stable-N', barcode='099')
        self.sample.roster['people'].extend([person, absent])
        fact = dict(self.sample.a, hirer='Prior Holder')
        self.sample.facts['workers'].append(fact)
        self.sample.facts['draws'].append(dict(self.sample.facts['draws'][0], **fact))
        self.sample.save()
        self.assertEqual([r['number'] for r in self.numbers()], ['003'])
        self.assertEqual([r['number'] for r in self.numbers('client')], ['003'])
        self.assertEqual({(r['number'], r['person_record']) for r in self.numbers('testmanager')},
                         {('003', False), ('090', True)})

    def test_overview_role_scopes_and_refresh_keep_manager_activity_private(self):
        def overview(role):
            code, headers, result = self.request("GET", self.endpoint, role)
            self.assertEqual((code, headers["Cache-Control"]), (200, "no-store"))
            return json.loads(result)["overview_activity"]

        former = dict(self.sample.a, hirer="Earlier Worker")
        self.sample.facts["workers"].append(former)
        draw = dict(former, date="2026-11-26", time="17:00", quantity=2, returned=0, name="Gloves")
        self.sample.facts["draws"].append(draw)
        self.sample.save()
        manager = overview("testmanager")
        self.assertEqual(manager["worker_scope"], "all_workers")
        self.assertIn("Earlier Worker", [row["name"] for row in manager["workers"]])
        for role in ("client", "store"):
            scoped = overview(role)
            self.assertEqual(scoped["worker_scope"], "current_holders")
            self.assertNotIn("Earlier Worker", [row["name"] for row in scoped["workers"]])
            self.assertEqual(scoped["companies"], manager["companies"])
            self.assertNotIn(b"Earlier Worker", self.request("GET", "/", role)[2])
        self.sample.facts["draws"].remove(draw)
        self.sample.save()
        self.assertNotIn("Earlier Worker", [row["name"] for row in overview("testmanager")["workers"]])

    def test_store_use_is_independent_of_badges_and_follows_report_scope(self):
        def rows(role):
            status, headers, body = self.request('GET', self.endpoint, role)
            self.assertEqual((status, headers['Cache-Control']), (200, 'no-store'))
            return {(r['company'], r['worker']): r for r in json.loads(body)['store_use']}

        former = dict(self.sample.a, hirer='Earlier Worker')
        self.sample.facts['workers'].append(former)
        self.sample.facts['draws'].append(dict(former, date='2026-11-26', time='17:00', quantity=2, returned=0, name='Gloves'))
        self.sample.save()
        company = self.sample.a['company']
        current = rows('client')
        self.assertEqual(current[(company,'Alex Smith')]['active_days'], 2)
        self.assertEqual(current[(company,'Alex Smith')]['mean_gap_days'], 1)
        self.assertFalse(current[(company,'Alex Smith')]['person_record'])  # two employers share the name
        self.assertNotIn((company,'Earlier Worker'), current)
        self.assertEqual(rows('store'), current)
        self.assertEqual(rows('testmanager')[(company,'Earlier Worker')]['active_days'], 1)
        untimed = dict(self.sample.a, hirer='Onsite Worker')
        self.sample.facts['workers'].append(untimed)
        self.sample.facts['hires'].append(dict(untimed, date='2026-11-26', time='', item='T-123'))
        self.sample.save()
        self.assertIsNone(rows('client')[(company,'Onsite Worker')]['active_days'])

    def test_confirmed_alias_and_conflicting_register_evidence(self):
        self.sample.person['barcodes'] = ['21993-100001']
        self.sample.save()
        with patch('worker_register.holder_claims', return_value={('', '21993-100001', True)}):
            self.assertEqual(self.numbers()[0]['number'], '21993-100001')
        with patch('worker_register.holder_claims', return_value={('profile-1','003',True),('profile-2','003',True)}):
            self.assertEqual(self.numbers(), [])
        with patch('worker_register.holder_claims', return_value={('', 'retired', True)}):
            self.assertEqual(self.numbers(), [])

    def test_display_collisions_do_not_leak_one_holders_number(self):
        self.sample.facts['hires'].append(dict(self.sample.facts['hires'][0], hirer='Alex-Smith', item='A-2'))
        self.sample.save()
        self.assertEqual(self.numbers(), [])
