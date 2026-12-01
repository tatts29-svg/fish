import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook

PORTAL = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(PORTAL), str(PORTAL.parent / '02_Onhire_Report_Kit')]
import stocktake_store as store


class StocktakeCompletionTests(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.root = Path(area.name)
        self.workbooks = self.root / 'job/kit/Data_SiteIQ'
        self.workbooks.mkdir(parents=True)
        self.stamp = dt.datetime(2026, 11, 30, 7, 15)
        self.sales = [('zero', 0, ''), ('movement only', 0, 'Company'), ('zero', 4, 'Company'),
                      ('positive', 5, ''), ('negative', -1, ''), ('missing', None, ''), ('conflict', 0, ''), ('conflict', 5, '')]
        self.tools = [('failed', 'failed BASEPLAN'), ('mixed', 'Failed Baseplan'), ('mixed', 'On Hire'),
                      ('okay', 'Available for Hire'), ('other', 'Failed inspection')]
        self.data = [{'kind': 'cons', 'key': name, 'name': name, 'expected': qty, 'checks': []}
                     for name, qty in [('zero', 0), ('movement only', 0), ('positive', 5), ('negative', -1), ('missing', 0), ('conflict', 0)]]
        self.data.extend({'kind': 'tool', 'key': name, 'name': name, 'expected': 1, 'status': 'Available for Hire'}
                         for name in ('failed', 'okay', 'mixed', 'other'))

    def workbook(self, sheet, stamp, rows, schedule=None):
        book = Workbook()
        reference = book.active
        reference.title = 'REFERENCE_INFO'
        reference.append(['PROJECT SCHEDULE', 'REQUESTED_DATE/TIME'])
        reference.append([schedule or store.MMG_SCHEDULE, stamp])
        data = book.create_sheet(sheet)
        data.append(['SKU_NUMBER', 'AVAILABLE_QUANTITY', 'COMPANY_NAME'] if sheet == 'SALES_STOCK'
                    else ['ITEM_NUMBER', 'ITEM_STATUS'])
        for row in rows:
            data.append(row)
        stage = self.workbooks / 'new.xlsx'
        book.save(stage)
        book.close()
        stage.replace(self.workbooks / (sheet + '.xlsx'))

    def publish(self, delta=0, path=None):
        time = self.stamp + dt.timedelta(minutes=delta)
        self.workbook('SALES_STOCK', time, self.sales)
        self.workbook('RENTAL_STOCK', time, self.tools)
        data = {'asat': time.strftime('%d %b %Y %H:%M'), 'sales_asat': time.isoformat(),
                'stocktake': {'schedule': store.MMG_SCHEDULE, 'rows': self.data,
                              'rounds': [{'carry_forward': {'status': 'accepted'}},
                                         {'start': '2026-11-25', 'end': '2026-12-03'}]}}
        stage = self.root / 'new.html'
        stage.write_text('const D=' + json.dumps(data) + ';')
        stage.replace(path or self.root / 'report.html')

    def selected(self, path=None):
        return {row['item_id'] for row in store.approved_completions(self.root, report_path=path)}

    def test_verify_current_items_and_keep_physical_variance(self):
        self.data[0]['checks'] = [{'round': 1, 'quantity': 2, 'sighted': '2026-11-30T07:13'}]
        self.publish()
        self.assertEqual(self.selected(), {'zero', 'failed'})
        self.assertEqual(store.all_entries(self.root), [])
        figures = store.completion_summary(self.root)
        self.assertEqual(figures['zero_available']['approved_new'], 0)
        self.assertEqual(figures['zero_available']['already_counted'], 1)
        self.assertEqual(figures['zero_available']['physical_variance'], 1)
        self.assertEqual(figures['failed_baseplan']['approved_new'], 1)
        self.assertEqual(self.selected(), {'zero', 'failed'})

    def test_newly_eligible_and_requalifying_lines_follow_each_verified_publication(self):
        self.publish()
        self.assertEqual(self.selected(), {'zero', 'failed'})
        self.data[0]['expected'] = 4
        self.sales[0] = ('zero', 4, '')
        self.tools[0] = ('failed', 'Available for Hire')
        self.tools.append(('new tool', 'Failed Baseplan'))
        self.data.append({'kind': 'tool', 'key': 'new tool', 'status': 'Failed Baseplan'})
        self.sales.append(('new sku', '0', ''))
        self.data.append({'kind': 'cons', 'key': 'new sku', 'expected': 0})
        staged = self.root / 'staged-report.html'
        self.publish(1, staged)
        self.assertEqual(self.selected(staged), {'new sku', 'new tool'})
        self.workbook('SALES_STOCK', self.stamp, [('zero', 0, '')])
        self.workbook('RENTAL_STOCK', self.stamp, [('failed', 'Failed Baseplan')])
        self.assertEqual(self.selected(), {'zero', 'failed'})
        self.publish(1)
        self.assertEqual(self.selected(), {'new sku', 'new tool'})
        self.data[0]['expected'] = 0
        self.sales[0] = ('zero', 0, '')
        self.tools[0] = ('failed', 'Failed Baseplan')
        self.publish(2)
        self.assertEqual(self.selected(), {'zero', 'failed', 'new sku', 'new tool'})
        self.assertEqual(store.completion_summary(self.root)['zero_available']['eligible'], 2)
        self.publish(1)
        self.assertEqual(self.selected(), set())

    def test_preview_evaluates_first_publication_without_creating_ledger(self):
        draft = self.root / 'staged-report.html'
        self.publish(path=draft)
        self.assertEqual(self.selected(draft), {'zero', 'failed'})
        self.assertFalse((self.root / 'stocktake.sqlite3').exists())

    def test_dashboard_upgrade_reopens_an_existing_frozen_approval_list(self):
        self.publish()
        stamp = self.stamp.isoformat(timespec='minutes')
        conn = store.connect(self.root)
        try:
            with conn:
                for reason in ('zero_available', 'failed_baseplan'):
                    conn.execute('INSERT INTO closeout_approvals VALUES (?,?,?,?,?,?,?)',
                                 (store.MMG_SCHEDULE, reason, '2026-11-30', stamp, '[]', stamp, '[]'))
        finally:
            conn.close()
        self.assertEqual(self.selected(), {'zero', 'failed'})
        self.assertEqual(store.all_entries(self.root), [])

    def test_unverifiable_source_waits_for_current_matching_workbook(self):
        self.publish()
        self.workbook('RENTAL_STOCK', self.stamp, self.tools, schedule='Other shutdown')
        self.assertEqual(self.selected(), {'zero'})
        self.workbook('RENTAL_STOCK', self.stamp, self.tools)
        self.assertEqual(self.selected(), {'zero', 'failed'})
        self.workbook('RENTAL_STOCK', self.stamp + dt.timedelta(minutes=1), self.tools)
        self.assertEqual(self.selected(), {'zero'})
        self.publish(1)
        self.assertEqual(self.selected(), {'zero', 'failed'})

    def test_later_pull_of_same_shutdown_can_qualify_new_lines_after_approval_day(self):
        self.publish()
        (self.workbooks / 'RENTAL_STOCK.xlsx').unlink()
        self.assertEqual(self.selected(), {'zero'})
        self.stamp = dt.datetime(2026, 12, 1, 7, 15)
        self.publish()
        self.assertEqual(self.selected(), {'zero', 'failed'})
