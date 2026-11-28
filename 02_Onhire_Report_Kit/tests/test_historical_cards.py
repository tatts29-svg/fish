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
from historical_sources import sales_days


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
