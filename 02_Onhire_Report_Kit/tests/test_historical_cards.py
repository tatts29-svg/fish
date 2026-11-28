import json
import sys
import tempfile
import unittest
from unittest.mock import patch
from datetime import date, datetime
from pathlib import Path

import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_minmax
import build_shut_history
import build_store_ops
import build_tool_holding
import historical_cards as cards
from historical_sources import counter_period, sales_days


START = datetime(2026, 11, 25, 5)


def series(days, through=None):
    bins = []
    cutoff = through or START + len(days) * cards.DAY - cards.SECOND
    for offset, (tools, cons) in enumerate(days):
        for i in range(48):
            low = START + offset * cards.DAY + i * cards.HALF_HOUR
            high = low + cards.HALF_HOUR
            span = [{'start': low.isoformat(), 'end': high.isoformat()}]
            bins.append(dict(start=low.isoformat(), end=high.isoformat(), covered_intervals=span,
                             consumable_covered_intervals=span, issued=tools if i == 0 else 0,
                             consumable_units=cons if i == 0 else 0))
    return dict(shifts=[dict(bins=bins)], as_at=cutoff.isoformat(), consumable_as_at=cutoff.isoformat())


class HistoricalCards(unittest.TestCase):
    def rates(self, movements, kind):
        return cards.current_rate(movements, kind, 3, START.date())

    def test_current_examples_source_cutoff_and_interior_zero_days(self):
        m = series([(2,0), (88,86), (201,271), (99,50)], datetime(2026,11,29,0,40))
        tools, cons = [self.rates(m, k) for k in ('tools','cons')]
        self.assertEqual((tools['issues'], tools['daily'], tools['per_day']), (291,[2,88,201],97))
        self.assertEqual((cons['units'], cons['days'], cons['status'], cons['per_day']), (357,2,'building',None))
        self.assertEqual(cons['first_operating_day'],'2026-11-26')
        r = self.rates(series([(2,3), (0,0), (4,6)]), 'cons')
        self.assertEqual((r['per_day'], r['daily']), (3, [3,0,6]))

    def test_coverage_and_consumable_gaps_are_independent(self):
        m = series([(2,3)] * 4)
        m['consumable_partial_source'] = True
        gap = m['shifts'][0]['bins'][50]
        gap['consumable_covered_intervals'] = [{'start': gap['start'], 'end': '2026-11-26T06:29:59'}]
        tools, cons = [self.rates(m, k) for k in ('tools','cons')]
        self.assertEqual(tools['per_day'],2)
        self.assertEqual((cons['days'],cons['per_day'],cons['gap_days']), (3,None,['2026-11-26']))
        self.assertEqual(cons['status'],'incomplete_coverage')
        m['consumable_as_at'] = ''
        self.assertEqual(self.rates(m, 'cons')['status'],'unavailable')

    def test_leading_partial_pre_activity_and_trailing_half_days(self):
        m = series([(0,0), (2,0), (2,2), (2,2), (2,2), (2,2)], datetime(2026,11,30,7,45))
        for i in (5, 55):
            m['shifts'][0]['bins'][i]['covered_intervals'] = []
            m['shifts'][0]['bins'][i]['consumable_covered_intervals'] = []
        for kind in ('tools', 'cons'):
            r = self.rates(m,kind)
            self.assertEqual((r['per_day'], r['days'], r['first_operating_day'], r['last_operating_day']),
                             (2,3,'2026-11-27','2026-11-29'))

    def test_legacy_provenance_is_specific_and_current_rates_stay_separate(self):
        hours = {k:[round(x/21,2) for x in v] for k,v in cards.VERIFIED_COUNTS.items()}
        sh = {'tools': [{'label':'Oct 2025','days':3,'daily':[48,153,106],'per_day':102.3},
                        {'label':'new','days':3,'first_operating_day':'2026-11-25',
                         'last_operating_day':'2026-11-27','per_day':999}]}
        out = cards.build({'hours':hours}, sh, series([(2,0)]*3), opening=START.date())
        self.assertEqual((out['scope']['clock_denominator_days'], out['scope']['historical_counts']['total']), (21,7194))
        self.assertEqual(out['ranges']['tools'][2]['n'],102)
        self.assertEqual(out['range_sources']['tools'][0]['first_operating_day'],'2025-10-15')
        hours['issue'][1]+=1
        sh['tools'][0]['daily'] = [1,2,3]
        out = cards.build({'hours':hours},sh,{})
        self.assertIsNone(out['scope']['clock_denominator_days'])
        self.assertNotIn('first_operating_day',out['range_sources']['tools'][0])
        self.assertEqual(out['current_comparison']['cons']['status'],'unavailable')

    def test_source_generator_emits_only_whole_sample_days(self):
        with tempfile.TemporaryDirectory() as root:
            source = Path(root) / 'tx.xlsx'
            out = Path(root) / 'ops.json'
            wb = openpyxl.Workbook()
            ref = wb.active
            ref.title = 'REFERENCE_INFO'
            ref.append(['REPORT_PERIOD','REQUESTED_DATE/TIME (LOCAL TIME)'])
            ref.append(['25/11/2026 08:00:00 - 30/11/2026 14:00:00', '30/11/2026 08:00 PM'])
            for name in ['TRANSACTION_CHARGES', 'TRANSACTION_WITHOUT_CHARGES', 'CUSTOMER_CONTRACTOR_EQUIP']:
                sheet = wb.create_sheet(name)
                sheet.append(['TRANSACTION_ID','PRODUCT_CATEGORY','TRAN_START_DATE','TRAN_START_TIME','QUANTITY','SKU/ITEM_NUMBER'])
                for day in range(25,31):
                    sheet.append([day,'Rental',f'{day}/11/2026','10:05:00',1,'gear-a'])
                    sheet.append([day,'Rental',f'{day}/11/2026','10:05:00',2,'gear-b'])
                    sheet.append([1000+day,'Service',f'{day}/11/2026','10:05:00',1,'service'])
            wb.save(source)
            wb.close()
            observations = build_shut_history.tool_days(build_tool_holding,source)
            self.assertEqual(observations, [(date(2026,11,day),3) for day in range(26,30)])
            sales = Path(root) / 'sales.xlsx'
            workbook = openpyxl.Workbook()
            workbook.active.title = 'REFERENCE_INFO'
            workbook.active.append(['REQUESTED_DATE/TIME (LOCAL TIME)'])
            workbook.active.append(['30/11/2026 08:00 PM'])
            workbook.create_sheet('SALES_STOCK').append(['SALES_DATE','SALES_TIME','SALES_QUANTITY','COMPANY_NAME'])
            workbook.save(sales)
            workbook.close()
            data, ndays, _ = build_store_ops.build(out, [(source, sales)], [])
            self.assertEqual(ndays,4)
            self.assertEqual(data['clock_scope']['clock_periods'][0],cards.period('Nov 2026',date(2026,11,26),date(2026,11,29)))
            self.assertEqual(json.loads(out.read_text())['clock_scope']['historical_counts']['issues'],8)
            self.assertEqual(cards.whole_dates(START, START+cards.DAY-cards.SECOND), (START.date(),START.date()))

    def test_archived_clock_replaces_only_the_identified_short_october_sample(self):
        legacy = {'hours': {k: [round(n / 21, 2) for n in v] for k, v in cards.VERIFIED_COUNTS.items()}}
        rows = {}
        for kind, periods in cards.VERIFIED_DAILY.items():
            rows[kind] = [{'label': label, 'days': len(values), 'per_day': round(sum(values) / len(values), 1),
                           'daily': values} for label, (_, values) in periods.items()]
        counts = {'first': '2025-10-15', 'last': '2025-10-21', 'hours': {k: [1] * 24 for k in ('issue','return','sale')},
                  'tools': [4, 4, 4, 3, 3, 3, 3], 'cons': [4, 5, 5, 5, 4, 4, 4],
                  'tallies': {'people': 17, 'companies': 11, 'day_people': 14, 'night_people': 8,
                              'day_units': 18, 'night_units': 13}}
        wide = {'label': 'Oct 2025', 'schedule': 'September Shutdown 2025', 'start': '2025-10-15T05:00:00',
                'end': '2025-10-22T04:59:59', 'counter_period': counts}
        ops, history = cards.reconciled_inputs(legacy, rows, [wide])
        self.assertEqual(ops['clock_scope']['clock_denominator_days'], 25)
        self.assertEqual(ops['clock_scope']['historical_counts']['issues'], 686 + 1711 + 24)
        self.assertEqual(ops['per_day']['units'], round((1697 + 1092 + 31) / 25, 1))
        self.assertEqual(ops['shift']['day']['people'], round((736 + 14) / 25, 1))
        self.assertEqual((history['tools'][0]['daily'], history['tools'][0]['per_day']), (counts['tools'], 3.4))
        self.assertEqual(history['cons'][0], rows['cons'][0])
        self.assertEqual(cards.reconciled_inputs(ops, history, [wide]), (ops, history))
        self.assertEqual(cards.reconciled_inputs(legacy, rows, [{**wide, 'end': '2025-10-18T04:59:59'}]), (legacy, rows))
        newer = {**legacy, 'clock_scope': {'clock_shuts': 4, 'clock_denominator_days': 32}}
        revised_ranges = {'tools': [{**rows['tools'][0], 'daily': [90, 90, 90]}]}
        self.assertEqual(cards.reconciled_inputs(newer, revised_ranges, [wide]), (newer, revised_ranges))
        self.assertEqual(cards.reconciled_inputs(None, None, [wide]), (None, None))

    def test_archive_counts_complete_days_and_keeps_late_return_out_of_shift_totals(self):
        wb = openpyxl.Workbook()
        ref = wb.active
        ref.title = 'REFERENCE_INFO'
        ref.append(['REPORT_PERIOD', 'PROJECT SCHEDULE', 'REQUESTED_DATE/TIME (LOCAL TIME)', 'HIRER'])
        ref.append(['01/10/2025 05:00:00 - 31/10/2025 04:59:59', 'September Shutdown 2025', '29/11/2026 01:04 AM'])
        for name in ('TRANSACTION_CHARGES', 'TRANSACTION_WITHOUT_CHARGES', 'CUSTOMER_CONTRACTOR_EQUIP'):
            sheet = wb.create_sheet(name)
            sheet.append(['PRODUCT_CATEGORY','TRANSACTION_ID','SKU/ITEM_NUMBER','QUANTITY','HIRER_NAME',
                          'EMPLOYER_NAME','TRAN_START_DATE','TRAN_START_TIME','TRAN_END_DATE','TRAN_END_TIME'])
            sheet.append(['Rental', '1', 'asset', 1, 'Person A', 'Company', '15/10/2025', '06:00',
                          '24/10/2025', '11:00'])
            sheet.append(['Consumable', '2', 'sku', 4, 'Person A', 'Company', '16/10/2025', '04:59'])
        lo = datetime(2025, 10, 15, 5)
        hi = datetime(2025, 10, 22, 5) - cards.SECOND
        result = counter_period(wb, lo, hi)
        self.assertEqual(result['tools'], [1] + [0] * 6)
        self.assertEqual(result['cons'], [4] + [0] * 6)
        self.assertEqual((result['hours']['issue'][6], result['hours']['sale'][4], sum(result['hours']['return'])), (1,1,0))
        self.assertEqual(result['tallies'], {'people':1, 'companies':1, 'day_people':1, 'night_people':1,
                                             'day_units':0, 'night_units':4})
        self.assertNotIn('Person A', json.dumps(result))
        ref['D2'] = 'scoped'
        self.assertIsNone(counter_period(wb, lo, hi))
        ref['D2'] = None
        wb['TRANSACTION_CHARGES']['H2'] = None
        self.assertIsNone(counter_period(wb, lo, hi))
        wb.close()

    def test_sales_history_clips_declared_period_and_pull_or_first_recorded_day(self):
        rows = [dict(SALES_DATE=f'{d}/11/2026', SALES_TIME='06:01 AM', COMPANY_NAME='site', SALES_QUANTITY=5)
                for d in range(25,30)]
        ref = {'REPORT_PERIOD':'25/11/2026 08:00:00 - 30/11/2026 14:00:00',
               'REQUESTED_DATE/TIME (LOCAL TIME)':'29/11/2026 12:00 PM'}
        self.assertEqual(sales_days(lambda _: (ref,rows), None), [(date(2026,11,i),5) for i in (26,27,28)])
        del ref['REPORT_PERIOD']
        self.assertEqual(sales_days(lambda _: (ref,rows), None)[0], (date(2026,11,25),5))

    def test_sales_reader_releases_file_on_success_and_missing_sheet(self):
        load = openpyxl.load_workbook
        opened = []

        def track(*args, **kwargs):
            workbook = load(*args, **kwargs)
            opened.append(workbook)  # Keep a reference so GC cannot hide a leaked handle.
            return workbook

        with tempfile.TemporaryDirectory() as folder, patch.object(openpyxl, 'load_workbook', side_effect=track):
            for has_sales in (True, False):
                with self.subTest(has_sales=has_sales):
                    path = Path(folder) / 'sales.xlsx'
                    wb = openpyxl.Workbook()
                    wb.active.title = 'REFERENCE_INFO'
                    wb.active.append(['HELPER'])
                    wb.active.append(['example'])
                    if has_sales:
                        wb.create_sheet('SALES_STOCK').append(['SALES_QUANTITY'])
                    wb.save(path)
                    wb.close()
                    if has_sales:
                        self.assertEqual(build_minmax._rows(path), ({'HELPER':'example'}, []))
                    else:
                        with self.assertRaises(KeyError):
                            build_minmax._rows(path)
                    self.assertIsNone(opened[-1]._archive.fp)
                    path.unlink()
