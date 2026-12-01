import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import qr_reports as qr
from functools import partial
from qr_staff_returns import historical_projection
from rental_return_patterns import staff_report


class ScopedReports(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.a = dict(hirer='Alex Smith', employer='A LTD', company='A Ltd', hirer_id='')
        self.b = dict(hirer='Alex Smith', employer='B LTD', company='B Ltd', hirer_id='')
        self.other = dict(hirer='Other Worker', employer='A LTD', company='A Ltd', hirer_id='')
        self.facts = dict(schema=1, project=qr.MMG_PROJECT, schedule=qr.MMG_SCHEDULE, asat='2026-11-28T05:30', sales_asat='2026-11-28T04:45',
                          transactions_asat='2026-11-28T05:00', period_start='2026-11-24T05:00:00', period_end='2026-11-28T04:59:59',
                          hires=[], movements=[], draws=[], workers=[self.a,self.b,self.other]);
        for who, asset in [(self.a,'A-1'),(self.b,'B-CONFIDENTIAL'),(self.other,'OTHER-PRIVATE')]:
            self.facts['hires'].append(dict(who,item=asset,name='Battery',date='2026-11-25',time='06:00'))
        for i, day in enumerate(['25','25','25','25','26']):
            self.facts['movements'].append(dict(self.a,item=f'A-{i}',name='Battery',start='2026-11-25',start_time='06:00:00',
                                                end='2026-11-'+day,end_time='11:00:00'))
        self.facts['movements'].append(dict(self.b,item='B-MOVEMENT',name='Other company tool',start='2026-11-25',start_time='06:00:00',end='',end_time=''))
        self.facts['draws']=[dict(self.a,name='Gloves',quantity=5,returned=1,date='2026-11-25'), dict(self.a,name='Gloves',quantity=3,returned=0,date=''),
                             dict(self.b,name='B-CONSUMABLE',quantity=112,returned=0,date='2026-11-25')]
        self.person=dict(hirer='Alex Smith',name='Alex Smith',company='A LTD',barcode='00-aA',person_id='stable-A')
        self.roster={'schedule':qr.MMG_SCHEDULE,'people':[self.person]}
        self.save()

    def save(self):
        for name, data in [('qr-report-data.json',self.facts),('qr-identities.json',self.roster)]:
            (self.dir/name).write_text(json.dumps(data),encoding='utf-8')

    def test_company_selector_and_selected_company_projection(self):
        directory = qr.companies(self.dir)['companies']
        self.assertEqual([r['name'] for r in directory],['A Ltd','B Ltd'])
        self.assertTrue(all(set(r)=={'id','name'} for r in directory))
        a = qr.company(self.dir,directory[0]['id'])
        self.assertEqual(a['hire_count'],2)
        self.assertEqual(a['hires'][0]['count'],2)
        serialized=json.dumps(a)
        self.assertEqual({item['holder'] for group in a['hires'] for item in group['items']},
                         {'Alex Smith', 'Other Worker'})
        crew = {g['holder']: g['return_rating'] for g in a['return_groups']}
        own = qr.personal(self.dir, self.person['barcode'])['returns']
        self.assertEqual(crew['Alex Smith'], {k: own[k] for k in ('score', 'rating_eligible', 'same_shift')})
        self.assertEqual(crew['Other Worker'], dict(score=None, rating_eligible=0, same_shift=0))
        for secret in ('B-CONFIDENTIAL','B-MOVEMENT','B-CONSUMABLE','barcode','hirer_id','movements'):
            self.assertNotIn(secret,serialized)
        self.assertIsNone(qr.company(self.dir,'A Ltd'))

    def test_company_does_not_credit_an_ambiguous_holder_with_another_workers_returns(self):
        from build_onhire_workbook import person_name
        from store_frequency import by_worker
        self.facts['workers'] += [dict(self.a, hirer_id='First'), dict(self.a, hirer_id='Second')]
        self.save()
        report = qr.company(self.dir, qr.companies(self.dir)['companies'][0]['id'])
        unknown = next(g for g in report['return_groups'] if g['holder'] is None)
        self.assertEqual([row['item'] for row in unknown['items']], ['A-1'])
        self.assertNotIn('return_rating', unknown)
        self.assertNotIn('store_frequency', unknown)
        self.assertNotIn(('A Ltd','Alex Smith'), by_worker(self.facts, person_name))

    def test_crew_rating_requires_one_source_employer_even_for_a_named_hirer_id(self):
        held = self.facts['hires'][0]
        held['hirer_id'] = 'shared'
        for row in self.facts['movements']:
            if row['company'] == held['company']:
                row.update(hirer_id='shared', employer='A LTD OPERATIONS')
        for raw_employer in ('A LTD', ''):
            with self.subTest(raw_employer=raw_employer):
                held['employer'] = raw_employer
                self.save()
                report = qr.company(self.dir, qr.companies(self.dir)['companies'][0]['id'])
                group = next(g for g in report['return_groups'] if g['holder'] == 'Alex Smith')
                self.assertNotIn('return_rating', group)
                self.assertNotIn('store_frequency', group)

    def test_worker_store_use_uses_timed_operating_days_across_scoped_sources(self):
        from build_onhire_workbook import person_name
        from store_frequency import by_worker
        self.facts['hires'] = [dict(self.a,item='A1',name='Drill',date='2026-11-25',time='06:00'),
                               dict(self.other,item='Y',name='Drill',date='2026-11-26',time='')]
        self.facts['movements'] = [dict(self.a,item='M',name='Gear',start='2026-11-24',start_time='18:00',
                                        end='2026-11-25',end_time='05:59')]
        self.facts['draws'] = [dict(self.a,name='Discs',date='2026-11-25',time='06:00',quantity=40,returned=2,
                                    return_date='2026-11-27',return_time='22:10:30'),
                               dict(self.other,name='Brush',date='2026-11-28',time='04:46',quantity=1,returned=0),
                               dict(self.b,name='Discs',date='2026-11-26',time='08:15',quantity=1,returned=0)]
        self.save()
        expected = {'active_days':3, 'last_at':'2026-11-27T22:10', 'mean_gap_days':1.5}
        personal = qr.personal(self.dir, '00-aA')
        company = qr.company(self.dir, qr.companies(self.dir)['companies'][0]['id'])
        groups = {g['holder']:g for g in company['return_groups']}
        self.assertEqual(personal['store_frequency'], expected)
        self.assertEqual(groups['Alex Smith']['store_frequency'], expected)
        self.assertNotIn('store_frequency', groups['Other Worker'])
        self.assertEqual(by_worker(self.facts, person_name), {
            ('A Ltd','Alex Smith'): expected,
            ('B Ltd','Alex Smith'): {'active_days':1,'last_at':'2026-11-26T08:15','mean_gap_days':None}})
        for scope, target in [('worker',dict(worker='Alex Smith',items=['A1'])), ('company',{})]:
            report = qr.staff_onhire(self.dir, dict(scope=scope,company='A Ltd',**target), holdings_only=True)
            self.assertEqual(next(g['store_frequency'] for g in report['return_groups'] if g['holder']=='Alex Smith'), expected)
            if scope=='worker':
                self.assertEqual(report['store_frequency'], expected)

    def test_frequency_with_incomplete_sources_and_late_recorded_return(self):
        from build_onhire_workbook import person_name
        from store_frequency import by_worker
        self.facts.update(asat='', sales_asat='', period_end='2026-11-25T23:59:59',
                          shift_opening_date='2026-11-24')
        self.facts['movements'] = [dict(self.a,item='A1',name='Gear',start='2026-11-25',start_time='08:00',
                                        end='2026-11-26',end_time='08:00')]
        self.facts['hires'][2]['time'] = '23:30'
        self.facts['draws'][0].update(date='2026-11-27',time='08:00')
        self.assertEqual(by_worker(self.facts, person_name), {('A Ltd','Alex Smith'):
                         {'active_days':2,'last_at':'2026-11-26T08:00','mean_gap_days':1.0}})
        self.facts['transactions_asat'] = ''
        self.assertFalse(by_worker(self.facts, person_name))
        self.save()
        self.assertIsNone(qr.personal(self.dir, '00-aA')['store_frequency'])

    def test_staff_schedule_evidence_is_excluded_from_both_public_reports(self):
        self.facts["schedule_register"] = [{"billing":{"reference":"STAFF-PROFORMA"},
                                            "stock_observation":{"source":"STAFF-STOCK-SOURCE"}}]
        self.save()
        companies = qr.companies(self.dir)
        outputs = [companies, qr.company(self.dir, companies["companies"][0]["id"]), qr.personal(self.dir, self.person["barcode"])]
        for report in outputs:
            self.assertTrue(report)
            packed = json.dumps(report)
            for key in ("schedule_register", "STAFF-PROFORMA", "STAFF-STOCK-SOURCE"):
                self.assertNotIn(key, packed)

    def test_legacy_mmg_item_copies_never_become_physical_markings(self):
        mine = self.facts['hires'][0]
        mine.update(item='ZINI-EXAMPLE-007', source_owner='MMG', mmg_barcode='ZINI-EXAMPLE-007')
        self.facts['hires'].append(dict(mine, item='ZINI-EXAMPLE-008', mmg_barcode='ZINI-OTHER'))
        self.facts['hires'].append(dict(mine, item='COATES-123', source_owner='Coates', mmg_owned=True, mmg_barcode='SD777/001'))
        self.save()
        report = qr.personal(self.dir, self.person['barcode'])
        assets = {a['item']:a for group in report['hires'] for a in group['items']}
        for key in ('ZINI-EXAMPLE-007','ZINI-EXAMPLE-008'):
            self.assertTrue(assets[key]['mmg_owned'])
            self.assertNotIn('mmg_barcode', assets[key])
        self.assertNotIn('mmg_owned', assets['COATES-123'])
        self.assertNotIn('mmg_barcode', assets['COATES-123'])

    def test_mmg_asset_labels_follow_personal_and_company_scope(self):
        company_id = qr.companies(self.dir)['companies'][0]['id']
        original_revision = qr.company(self.dir, company_id)['return_list_revision']
        labels = ['QA8801/091', 'QA8801/092', 'QA8801/093']
        for row, label in zip(self.facts['hires'], labels):
            row.update(mmg_barcode=label, source_owner='MMG')
        self.facts['movements'][4].update(mmg_barcode='QA8802/094', source_owner='MMG')
        self.facts['movements'][0]['source_owner'] = 'MMG AUSTRALIA LIMITED'
        self.facts['mmg_asset_barcode_observations'] = [['tool', 'STAFF-ONLY', 'SD9999/999', 'MMG']]
        self.save()
        company = qr.company(self.dir, company_id)
        self.assertEqual(company['return_list_revision'], original_revision)
        worker = qr.personal(self.dir, self.person['barcode'])
        for report in (company, worker):
            packed = json.dumps(report)
            self.assertNotIn(labels[1], packed)
            self.assertNotIn('SD9999/999', packed)
            self.assertEqual(report['handover']['latest_return']['items'][0]['mmg_barcode'], 'QA8802/094')
            self.assertEqual(report['hires'][0]['items'][0]['item'], 'A-1')
        fallback = next(row for row in worker['rental_history'] if row['item'] == 'A-0')
        self.assertTrue(fallback['mmg_owned'])
        self.assertNotIn('mmg_barcode', fallback)
        self.assertEqual(company['handover']['oldest']['mmg_barcode'], labels[0])
        self.assertNotIn(labels[2], json.dumps(worker))
        self.assertEqual({row['mmg_barcode'] for group in company['return_groups'] for row in group['items']},
                         {labels[0], labels[2]})
        self.assertIsNone(qr.personal(self.dir, labels[0]))

    def test_staff_report_uses_company_and_full_current_worker_selection(self):
        company = qr.staff_onhire(self.dir, {'scope':'company', 'company':'A Ltd'})
        target = {'scope':'worker', 'company':'A Ltd', 'worker':'Alex Smith', 'items':['A-1']}
        worker = qr.staff_onhire(self.dir, target)
        self.assertEqual(company['hire_count'], 2)
        self.assertEqual(worker['hire_count'], 1)
        self.assertEqual(worker['returns']['issues'], 5)
        self.assertEqual(worker['company'], 'A Ltd')
        self.assertEqual(worker['assigned_number'], self.person['barcode'])
        for secret in ('B-CONFIDENTIAL','B-MOVEMENT','B-CONSUMABLE','OTHER-PRIVATE','stable-A'):
            self.assertNotIn(secret, json.dumps(worker))
        self.facts['hires'].append(dict(self.a, item='A-2', name='Drill', date='2026-11-26', time='07:00'))
        self.save()
        self.assertIsNone(qr.staff_onhire(self.dir, target))
        self.assertIsNone(qr.staff_onhire(self.dir, dict(target, company='B Ltd')))
        self.assertIsNone(qr.staff_onhire(self.dir, dict(target, worker='Other Worker')))
        self.assertEqual(qr.staff_onhire(self.dir, dict(target, items=['A-2','A-1']))['hire_count'], 2)
        # A confirmed SiteIQ holder can use the staff export before they receive a badge.
        self.facts['hires'][2]['hirer_id'] = 'native-single'
        self.save()
        unlinked = qr.staff_onhire(self.dir, dict(target, worker='Other Worker', items=['OTHER-PRIVATE']))
        self.assertEqual(unlinked['name'], 'Other Worker')

    def test_staff_report_declines_ambiguous_or_unrecorded_holders(self):
        target = {'scope':'worker', 'company':'A Ltd', 'worker':'Alex Smith', 'items':['A-1']}
        self.roster['people'].append(dict(self.person, barcode='other-badge',person_id='different-person'))
        self.save()
        with self.assertRaisesRegex(qr.AmbiguousOnHireHolder, "A Ltd company report"):
            qr.staff_onhire(self.dir, target)
        self.roster['people'] = []
        self.facts['hires'][0]['hirer_id'] = 'first'
        self.facts['movements'][0]['hirer_id'] = 'second'
        self.save()
        scoped = qr.staff_onhire(self.dir, target)
        self.assertEqual(scoped['hire_count'], 1)
        self.assertEqual(scoped['returns']['issues'], 0)
        self.facts['hires'][0]['hirer'] = '(unconfirmed)'
        self.save()
        self.assertIsNone(qr.staff_onhire(self.dir, dict(target, worker='(Unconfirmed)')))

    def test_staff_declines_two_register_profiles_absent_from_active_badge_directory(self):
        from openpyxl import Workbook
        from worker_register import FILE
        target = dict(scope='worker', company='A Ltd', worker='Alex Smith', items=['A-1'])
        self.roster['people'] = []
        self.save()
        book = Workbook()
        sheet = book.active
        sheet.title = 'Worker register'
        sheet.append(['Company','Worker','Assigned barcode','SiteIQ profile ID','Status'])
        sheet.append(['A LTD','Alex Smith','fake-tag-one','synthetic-id-1','Profile confirmed'])
        sheet.append(['A LTD','Alex Smith','fake-tag-two','synthetic-id-2','Profile confirmed'])
        ref = book.create_sheet('REFERENCE_INFO')
        ref.append(['Project','Project schedule'])
        ref.append([qr.MMG_PROJECT,qr.MMG_SCHEDULE])
        path = self.dir / FILE
        book.save(path)
        with self.assertRaisesRegex(qr.AmbiguousOnHireHolder, 'More than one'):
            qr.staff_onhire(self.dir, target)
        self.assertIsNotNone(qr.staff_onhire(self.dir, {'scope':'company','company':'A Ltd'}))
        self.facts['hires'][0]['hirer_id'] = 'synthetic-id-2'
        self.facts['movements'][0]['hirer_id'] = 'synthetic-id-2'
        self.save()
        result = qr.staff_onhire(self.dir, target)
        self.assertEqual(result['returns']['issues'], 1)
        self.assertEqual(result['hires'][0]['count'], 1)
        self.facts['hires'][0]['hirer_id'] = ''
        self.roster['disabled_pairs'] = [['alex - smith','a ltd']]
        self.save()
        sheet.delete_rows(3)
        book.save(path)
        with self.assertRaises(qr.AmbiguousOnHireHolder):
            qr.staff_onhire(self.dir, target)
        self.roster['disabled_pairs'] = []
        self.save()
        with self.assertRaisesRegex(qr.AmbiguousOnHireHolder, 'could not be linked'):
            qr.staff_onhire(self.dir, target)
        # A confirmed profile still supports a report when every current hire carries its native ID.
        self.facts['hires'][0]['hirer_id'] = 'synthetic-id-1'
        self.save()
        self.assertEqual(qr.staff_onhire(self.dir, target)['hire_count'], 1)
        self.facts['hires'][0]['hirer_id'] = ''
        self.save()
        sheet['E2'] = 'Assigned'
        book.save(path)
        book.close()
        self.assertEqual(qr.staff_onhire(self.dir, target)['hire_count'], 1)

    def test_per_asset_age_uses_full_recorded_clock_and_local_pull_in_both_scopes(self):
        d = self.facts
        d['asat']='2026-11-28T05:30'
        d['rental_pulled_at']='2026-11-28T05:30:10'
        d['hires']=[dict(self.a, item=item, date=date, time=time, name='Drill', **extra)
                    for item,date,time,extra in [
                        ('A','2026-11-27','23:30',{}),
                        ('B','2026-11-27','05:30',{'issue_clock':'05:30:11'}),
                        ('C','2026-11-27','05:30',{'issue_clock':'05:30:10'}),
                        ('D','2026-11-25','05:30',{}),
                        ('E','2026-11-27','',{}),
                        ('F','2026-11-28','05:30',{'issue_clock':'05:30:11'}),
                        ('G','2026-11-27','05:30',{'issue_clock':'05:30:09'}),
                        ('H','2026-11-27','05:30',{}),
                    ]]
        self.save()
        worker=qr.personal(self.dir, '00-aA')
        company=qr.company(self.dir, next(c['id'] for c in qr.companies(self.dir)['companies'] if c['name']=='A Ltd'))
        expected={'A':(0,'recent'), 'B':(0,'recent'),'C':(1,'extended'),'D':(3,'long'),'E':(None,None),
                  'F':(None,None),'G':(1,'extended'),'H':(1,'extended')}
        for groups in (worker['hires'],company['hires'],company['return_groups']):
            result={i['item']:(i['on_hire_days'],i['hire_age_band']) for g in groups for i in g['items']}
            self.assertEqual(result,expected)
            self.assertEqual({i['item'] for g in groups for i in g['items'] if i['held_over_24h']}, {'D', 'G'})
            self.assertNotIn('issue_clock',json.dumps(groups))

    def test_directory_and_crew_sort_by_display_name_with_unconfirmed_last(self):
        for holder,company,item in [('unconfirmed','A Ltd','a-unknown'),('Éloise Ames','A Ltd','a-eloise'),
                                   ('Zulu Scott','A Ltd','a-zulu'),('Another','Éarth Mining','e'),
                                   ('Another','Company unrecorded','u')]:
            self.facts['hires'].append(dict(hirer=holder,employer=company.upper(),company=company,hirer_id='',
                                            item=item,date='2026-11-25',time='06:00',name='Wrench'))
        self.save()
        directory=qr.companies(self.dir)['companies']
        self.assertEqual([c['name'] for c in directory],['A Ltd','B Ltd','Éarth Mining','Company unrecorded'])
        self.assertEqual(directory[0]['id'],hashlib.sha256((qr.MMG_SCHEDULE+'\0A Ltd').encode()).hexdigest()[:32])
        groups=qr.company(self.dir,directory[0]['id'])['return_groups']
        self.assertEqual([g['holder'] for g in groups],['Alex Smith','Éloise Ames','Other Worker','Zulu Scott',None])
        self.assertEqual(groups[-1]['items'][0]['item'],'a-unknown')

    def test_shift_badges_are_scoped_to_the_named_holder_and_current_shutdown(self):
        # Multiple equipment rows in one pickup window support only one observed shift.
        def issue(person, day, clock):
            return dict(person,item="T",name="Tool",start="2026-11-"+day,start_time=clock,end="",end_time="")
        self.facts["hires"][0].update(date="2026-11-27", time="17:30")
        self.facts["hires"][2].update(date="2026-11-27", time="05:30")
        self.facts["hires"].append(dict(self.a,hirer="",item="unassigned",name="Tool",date="2026-11-27",time="20:00"))
        moves=[issue(self.a,d,h) for d,h in [("25","17:30"),("26","00:10"),("26","18:00")]]
        self.facts["movements"]=[*moves,issue(self.other,"27","17:29"),issue(self.b,"28","05:10")]
        self.save()
        def reports():
            key=next(c["id"] for c in qr.companies(self.dir)["companies"] if c["name"]=="A Ltd")
            return qr.personal(self.dir,self.person["barcode"]),qr.company(self.dir,key)
        worker,company=reports()
        groups={row["holder"]:row["shift_evidence"] for row in company["return_groups"]}
        self.assertEqual(worker["shift_evidence"],groups["Alex Smith"])
        self.assertEqual([worker["shift_evidence"][k] for k in ("source","shift","sample","night_shifts")],
                         ["pattern","night",3,3])
        self.assertEqual([groups["Other Worker"][k] for k in ("source","shift","sample")], ["last_issue","day",1])
        self.assertIsNone(groups[None])
        self.facts["movements"].append(issue(self.a,"27","05:30"))
        self.facts["hires"][0]["time"]="05:30"
        self.save()
        worker,company=reports()
        self.assertEqual([worker["shift_evidence"][k] for k in ("source","shift","day_shifts","night_shifts")],
                         ["last_issue","day",1,2])
        self.facts["hires"][0]["shift_evidence"]={"source":"roster","shift":"night","shift_date":"2026-11-27",
                                                  "private_assignment_id":"MUST STAY PRIVATE"}
        self.save()
        worker,company=reports()
        self.assertEqual(worker["shift_evidence"]["source"],"roster")
        self.assertEqual(worker["shift_evidence"]["shift"],"night")
        self.assertNotIn("MUST STAY PRIVATE",json.dumps([worker,company]))
        self.assertEqual([g["shift_evidence"]["source"] for g in company["return_groups"] if g["holder"]=="Other Worker"],["last_issue"])

    def test_shift_patterns_are_scoped_by_badge_and_company_before_aggregation(self):
        extra = dict(self.other, item='A-extra', name='Tool', start='2026-11-25', start_time='21:00',
                     end='2026-11-26', end_time='04:15')
        self.facts['movements'].append(extra)
        self.save()
        worker = qr.personal(self.dir, '00-aA')
        company_key = next(c['id'] for c in qr.companies(self.dir)['companies'] if c['name']=='A Ltd')
        company = qr.company(self.dir, company_key)
        self.assertEqual(worker['return_patterns']['shift'], {'same': 4, 'eligible': 5})
        self.assertEqual(company['return_patterns']['shift'], {'same': 5, 'eligible': 6})
        self.assertEqual(company['return_patterns']['calendar_day'], {'same': 4, 'eligible': 6})
        for report in (worker, company):
            self.assertEqual(report['return_patterns'], report['story'][0]['return_patterns'])
            self.assertNotIn('A-extra', json.dumps(report['return_patterns']))

    def test_shift_stars_include_overnight_hires_and_exclude_date_only_and_next_shift(self):
        # Both handovers belong to the new shift, while midnight stays inside the night shift.
        times = [
            ("25", "18:00:00", "26", "05:59:59"),
            ("25", "23:00:00", "26", "00:10:00"),
            ("26", "06:00:00", "26", "17:59:59"),
            ("26", "17:59:59", "26", "18:00:00"),
            ("26", "05:59:59", "26", "06:00:00"),
            ("25", "", "25", ""),
            ("25", "07:30", "25", ""),
        ]
        self.facts["movements"] = [
            dict(self.a, item=str(index), name="Light",
                 start="2026-11-"+start, start_time=issued, end="2026-11-"+end, end_time=returned)
            for index, (start, issued, end, returned) in enumerate(times)]
        def results():
            self.save()
            worker = qr.personal(self.dir, self.person["barcode"])
            company_id = next(row["id"] for row in qr.companies(self.dir)["companies"] if row["name"] == "A Ltd")
            return worker["returns"], qr.company(self.dir, company_id)["return_rating"]
        for rating in results():
            self.assertEqual((rating["same_shift"], rating["rating_eligible"], rating["score"]), (3, 5, 3.5))
            self.assertEqual((rating["same_day"], rating["eligible"]), (5, 7))
        self.facts["movements"][0]["start_time"] = ""
        for rating in results():
            self.assertEqual((rating["same_shift"], rating["rating_eligible"], rating["score"]), (2, 4, None))
            self.assertEqual(rating["eligible"], 7)

    def test_crew_return_list_revision_tracks_published_shift_instructions(self):
        company_id = qr.companies(self.dir)['companies'][0]['id']
        before = qr.company(self.dir, company_id)
        self.facts['return_instruction'] = dict(day_shift_date='2026-11-30', night_shift_date='2026-11-30',
            night_finish_date='2026-12-01', day_store_finish='18:00', night_store_finish='06:00',
            timezone='AEST', snapshot_stage='before_final_shifts')
        self.save()
        revised = qr.company(self.dir, company_id)
        self.assertEqual(before['return_groups'], revised['return_groups'])
        self.assertNotEqual(before['return_list_revision'], revised['return_list_revision'])
        self.facts['return_instruction']['private_note'] = 'Excluded from scoped reports'
        self.save()
        same = qr.company(self.dir, company_id)
        self.assertNotIn('private_note', same['return_instruction'])
        self.assertEqual(same['return_list_revision'], revised['return_list_revision'])
        self.facts['return_instruction']['late_return_collection_date'] = '2026-12-01'
        self.save()
        for report in (qr.company(self.dir, company_id), qr.personal(self.dir, self.person['barcode'])):
            self.assertEqual(report['return_instruction']['late_return_collection_date'], '2026-12-01')
            self.assertNotIn('private_note', report['return_instruction'])
        self.facts['return_instruction']['late_return_collection_date'] = '2026-12-02'
        self.save()
        self.assertNotIn('late_return_collection_date', qr.company(self.dir, company_id)['return_instruction'])

    def test_exact_person_only_and_score_discloses_denominator(self):
        a=qr.personal(self.dir,'00-aA'); raw=json.dumps(a)
        self.assertEqual(a['assigned_number'], '00-aA')
        for secret in ('B-CONFIDENTIAL','B-MOVEMENT','B-CONSUMABLE','OTHER-PRIVATE','Other Worker','stable-A'):
            self.assertNotIn(secret,raw)
        self.assertEqual(a['hire_count'],1)
        self.assertEqual((a['returns']['eligible'],a['returns']['same_day'],a['returns']['score']),(5,4,4.0))
        self.assertFalse(a['returns']['due_dates_available'])
        self.assertEqual(a['consumable_summary']['units'],8)
        self.assertEqual(a['consumable_summary']['units_per_draw_day'],5)
        self.assertEqual(a['consumable_summary']['returned_units'],1)
        self.assertEqual(sum(row['consumable_returns'] for row in a['activity']),0)
        self.assertEqual(a['history'],[])
        for bad in ('00-AA','00-aA ','aA',' B LTD','Alex Smith','A-1',12,None):
            self.assertIsNone(qr.personal(self.dir,bad))

    def test_alias_opens_own_printed_number_only(self):
        self.person.update(barcode='00123-0456', barcodes=['alias-for-scan'])
        self.roster['people'].append(dict(self.person, name='Other Worker', hirer='Other Worker',
                                          barcode='private-other-badge', barcodes=[], person_id='other'))
        self.save()
        for entry in (self.person['barcode'], 'alias-for-scan'):
            worker = qr.personal(self.dir, entry)
            self.assertEqual(worker['assigned_number'], '00123-0456')
            self.assertNotIn('private-other-badge', json.dumps(worker))
            self.assertNotIn('alias-for-scan', json.dumps(worker))
        directory = qr.companies(self.dir)
        company = qr.company(self.dir, directory['companies'][0]['id'])
        for forbidden in ('00123-0456', 'alias-for-scan', 'private-other-badge', 'assigned_number'):
            self.assertNotIn(forbidden, json.dumps([directory, company]))

    def test_existing_personal_gear_remains_available_if_register_is_unreadable(self):
        from worker_register import FILE
        (self.dir / FILE).write_bytes(b'incomplete workbook')
        report = qr.personal(self.dir, self.person['barcode'])
        self.assertEqual(report['hire_count'], 1)
        self.assertNotIn('assigned_number', report)

    def test_open_short_and_impossible_records_do_not_create_a_return_score(self):
        records=self.facts['movements']; records[0]['end']='';records[1]['end']='2026-11-20';records[2]['start']='2026-11-20'
        records[3]['due']='2026-11-24'; self.save(); stats=qr.personal(self.dir,'00-aA')['returns']
        self.assertEqual((stats['eligible'],stats['same_day'],stats['score']),(2,1,None))
        self.assertEqual((stats['due_assessed'],stats['returned_by_due']),(0,0))  # due predates issue
        records[0]['due'] = '2026-11-25'  # still open
        records[2]['due'] = '2026-11-24'  # issued outside coverage
        records[3]['due'] = records[4]['due'] = '2026-11-25'
        self.save()
        stats = qr.personal(self.dir,'00-aA')['returns']
        self.assertEqual((stats['due_recorded'],stats['due_assessed'],stats['returned_by_due']),(3,2,1))
        company_id = next(row['id'] for row in qr.companies(self.dir)['companies'] if row['name']=='A Ltd')
        crew = qr.company(self.dir,company_id)['return_rating']
        self.assertEqual((crew['due_dates_available'],crew['due_assessed'],crew['returned_by_due']),(True,2,1))

    def test_duplicate_badges_or_same_employer_names_or_wrong_schedule_are_denied(self):
        for peer in [dict(self.person,barcode='different'),dict(self.person,company='B LTD')]:
            self.roster['people']=[self.person,peer]; self.save()
            self.assertIsNone(qr.personal(self.dir,'00-aA'))
        self.roster['people']=[self.person]; self.roster['schedule']='Other';self.save()
        self.assertIsNone(qr.personal(self.dir,'00-aA'))
        self.roster['schedule']=qr.MMG_SCHEDULE
        self.facts['workers'] += [dict(self.a,hirer_id='123'),dict(self.a,hirer_id='321')]; self.save()
        self.assertIsNone(qr.personal(self.dir,'00-aA'))

    def test_staff_projection_compares_matching_employer_and_verified_prior_worker(self):
        past = 'September shutdown'
        path = self.dir / 'qr_history' / (hashlib.sha256(past.encode()).hexdigest() + '.json')
        path.parent.mkdir()
        a = dict(self.facts['movements'][0], hirer='Alex Before', company='Old trading name', due='2026-11-25')
        b = dict(a, hirer='Other Alex', employer='ANOTHER EMPLOYER', company='A Ltd')
        path.write_text(json.dumps(dict(self.facts, schedule=past, hires=[], draws=[], workers=[a,b], movements=[a,b],
                                        transaction_only=True, asat='')), encoding='utf-8')
        build = lambda: staff_report(self.facts, str.title, partial(historical_projection, self.dir))
        company = build()['companies'][0]
        self.assertEqual(company['previous'][0]['shift'], {'eligible': 1, 'same': 1})
        self.assertEqual(company['previous'][0]['by_due'], {'eligible': 1, 'same': 1})
        self.assertEqual(company['holders'][0]['previous'], [])
        self.person['history'] = [dict(schedule=past, hirer='Alex Before', company='A LTD')]
        self.save()
        worker = build()['companies'][0]['holders'][0]
        self.assertEqual(worker['previous'][0]['shift'], {'eligible': 1, 'same': 1})
        for private in ('barcode', 'stable-A', '00-aA', 'Alex Before', 'A-1'):
            self.assertNotIn(private, json.dumps(build()))
        self.person['history'].append(dict(schedule=past, hirer='Other Alex', company='ANOTHER EMPLOYER'))
        self.save()
        self.assertEqual(build()['companies'][0]['holders'][0]['previous'], [])
        self.person['history'] = [dict(schedule=past, hirer='Other Alex', company='ANOTHER EMPLOYER')]
        self.save()
        self.assertEqual(build()['companies'][0]['holders'][0]['previous'], [])
        self.person['history'] = [dict(schedule=past, hirer='Alex Before', company='A LTD')]
        self.roster['people'].append(dict(self.person, hirer='Someone Else', person_id='someone-else', barcode='111'))
        self.save()
        self.assertEqual(build()['companies'][0]['holders'][0]['previous'], [])

    def test_prior_history_requires_an_explicit_verified_link_to_matching_snapshot(self):
        old='MMG Shutdown September'; folder=self.dir/'qr_history';folder.mkdir()
        filename=hashlib.sha256(old.encode()).hexdigest()+'.json'
        (folder/filename).write_text(json.dumps(dict(self.facts,schedule=old)))
        self.assertEqual(qr.personal(self.dir,'00-aA')['history'],[])
        self.person['history']=[{'schedule':old,'hirer':'Alex Smith','company':'A LTD'}]; self.save()
        history=qr.personal(self.dir,'00-aA')['history']
        self.assertEqual([(row['schedule'],row['eligible']) for row in history],[(old,5)])
        self.roster['people'].append(dict(name='Other',hirer='Other Worker',company='A LTD',person_id='other',barcode='123',history=self.person['history']))
        self.save(); self.assertEqual(qr.personal(self.dir,'00-aA')['history'],[])

    def test_shift_comparison_weights_completed_hires_and_uses_only_scoped_history(self):
        def chapter(same, eligible):
            return {'return_patterns': {'shift': {'same': same, 'eligible': eligible}}}
        current = chapter(2, 4)
        self.assertIsNone(qr._shift_comparison(current, [chapter(0, 0)]))
        self.assertEqual(qr._shift_comparison(current, [chapter(1, 2), chapter(9, 10), chapter(0, 0)]),
                         {'current': {'same': 2, 'eligible': 4}, 'earlier': {'same': 10, 'eligible': 12},
                          'shutdowns': 2})
        self.assertIsNone(qr.personal(self.dir, '00-aA')['shift_comparison'])

    def test_high_usage_requires_anonymised_comparators_in_same_period(self):
        self.assertEqual(qr.personal(self.dir,'00-aA')['consumable_summary']['benchmark']['status'],'insufficient')
        for i in range(10):
            self.facts['draws'].append(dict(self.other,hirer=f'PrivateComparator-{i}',name='Unlisted',quantity=2,
                                            returned=0,date='2026-11-26'))
        self.save(); personal=qr.personal(self.dir,'00-aA'); benchmark=personal['consumable_summary']['benchmark']
        self.assertEqual((benchmark['status'],benchmark['own_units']),('high',5))
        self.assertNotIn('threshold_units', benchmark)
        self.assertNotIn('reference_users', benchmark)
        self.assertNotIn('PrivateComparator', json.dumps(personal))
        self.assertNotIn('Unlisted', json.dumps(personal))

    def test_missing_sections_in_export_coverage_are_preserved(self):
        self.facts['transaction_periods'] = [{'start':'2026-11-24T05:00:00','end':'2026-11-25T00:00:00'},
                                             {'start':'2026-11-26T00:00:00','end':'2026-11-28T04:59:59'}]
        self.save(); personal=qr.personal(self.dir,'00-aA');self.assertEqual(personal['returns']['eligible'],0)
        self.assertEqual(personal['returns']['issues'],0);self.assertEqual(personal['returns']['returned'],1)

    def test_company_timeline_includes_returned_work_and_privately_scopes_every_aggregate(self):
        self.facts['hires'] = [r for r in self.facts['hires'] if r['company'] != 'A Ltd']
        self.save()
        selected = next(row['id'] for row in qr.companies(self.dir)['companies'] if row['name']=='A Ltd')
        report=qr.company(self.dir,selected)
        self.assertEqual(report['hire_count'],0)
        story=report['story'][0];self.assertTrue(story['current'])
        self.assertEqual((story['issues'], story['returned'], story['consumable_units'], story['consumable_returns']), (5,5,8,1))
        self.assertEqual(story['equipment'],[{'name':'Battery','issued':5,'returned':5}])
        self.assertEqual((story['first_date'], story['last_date'], story['activity_days']), ('2026-11-25','2026-11-26',2))
        serialized=json.dumps(story)
        for withheld in ('A-1','B-MOVEMENT','B-CONSUMABLE','B LTD','B Ltd','Other Worker','Alex Smith', 'hirer_id'):
            self.assertNotIn(withheld,serialized)

    def test_archives_must_prove_same_project_employer_and_scope(self):
        archived = self.dir/'qr_history';archived.mkdir()
        def put(label,data):
            path=archived/(hashlib.sha256(label.encode()).hexdigest()+'.json')
            path.write_text(json.dumps(dict(data,schedule=label)))
        old='MMG earlier works';other='Foreign site'; moved='Moved company'
        # Historical label differs; the raw legal employer is identical.
        earlier = dict(self.facts)
        for source in ('hires','draws','movements'):
            earlier[source] = [dict(r, company='Historic A Display') if r['employer']=='A LTD' else r
                               for r in self.facts[source]]
        put(old,earlier)
        only=dict(self.other,hirer='Never disclose',company='Prior only',employer='PRIOR ONLY LEGAL')
        put('Another earlier MMG shut',dict(self.facts,hires=[],draws=[],movements=[dict(self.facts['movements'][0],**only)]))
        put(other,dict(self.facts,project='Not MMG Dugald'))
        put(moved,dict(self.facts,hires=[],draws=[],movements=[dict(self.facts['movements'][0],employer='DIFFERENT EMPLOYER WITH SAME DISPLAY')]))
        directory={row['name']:row['id'] for row in qr.companies(self.dir)['companies']}
        self.assertNotIn('Historic A Display',directory)
        history=qr.company(self.dir,directory['A Ltd'])['story']
        self.assertEqual([r['schedule'] for r in history],[qr.MMG_SCHEDULE,old]);self.assertTrue(history[0]['current']);self.assertFalse(history[1]['current'])
        prior=qr.company(self.dir,directory['Prior only']);self.assertEqual(prior['hire_count'],0)
        self.assertEqual([r['issues'] for r in prior['story']],[0,1]);self.assertNotIn('Never disclose',json.dumps(prior))
        personal=qr.personal(self.dir,'00-aA')
        self.assertEqual([s['schedule'] for s in personal['story']],[qr.MMG_SCHEDULE])
        self.assertNotIn('DIFFERENT EMPLOYER',json.dumps(history))
