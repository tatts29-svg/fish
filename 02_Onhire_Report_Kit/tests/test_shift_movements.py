import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import openpyxl
import shift_movements as moves


SCHEDULE = 'MMG test'
DAY = '25/11/2026'


def movement(key='11', item='A', day=DAY, issued='17:59:59', end=DAY, returned='18:00:00', quantity=1):
    return dict(PRODUCT_CATEGORY='Rental', TRANSACTION_ID=key, QUANTITY=quantity, TRAN_START_DATE=day,
                TRAN_START_TIME=issued, TRAN_END_DATE=end, TRAN_END_TIME=returned, **{'SKU/ITEM_NUMBER':item})


def read(rows, lo='2026-11-25T17:45:00', hi='2026-11-26T06:00:00', pull='2026-11-26T06:00:00', prior=None, **extra):
    ref = dict(period=(datetime.fromisoformat(lo), datetime.fromisoformat(hi)),
               schedule=SCHEDULE, requested=datetime.fromisoformat(pull), **extra)
    def source(path, *, required, source_tabs):
        source_tabs.update(('TRANSACTION_CHARGES', 'TRANSACTION_WITHOUT_CHARGES', 'CUSTOMER_CONTRACTOR_EQUIP'))
        return rows

    with patch.object(moves, 'rental_transactions', side_effect=source):
        return moves.snapshot('file', ref, SCHEDULE, prior)


class ShiftMovements(unittest.TestCase):
    def render(self, snap, pull='2026-11-26T06:00:00'):
        result = moves.report(snap, '2026-11-24', '2026-11-27', datetime.fromisoformat(pull))
        return {(s['day'],s['shift']):s for s in result['shifts']}

    def test_distinct_movement_times_half_hours_and_night_attribution(self):
        rows = [movement(quantity=2), movement(quantity=2), movement('22','B',issued='18:00:01',end='26/11/2026',returned='05:59:59'),
                movement('33','A',day='26/11/2026',issued='06:00:00',end='',returned=''),
                {**movement('999'), 'PRODUCT_CATEGORY':'Consumable'}]
        snap, why = read(rows)
        self.assertEqual(why, '')
        shifts = self.render(snap)
        day = shifts['2026-11-25','Day']
        self.assertEqual((day['issued'], day['returned'], day['covered_minutes']), (2,0,15))
        self.assertEqual((day['bins'][0]['issued'], day['bins'][-1]['issued']), (None,2))
        night = shifts['2026-11-25','Night']
        self.assertEqual((night['issued'], night['returned'], night['first_returned'], night['last_returned']),
                         (1,3,'2026-11-25T18:00:00','2026-11-26T05:59:59'))
        self.assertEqual(night['bins'][1]['issued'],0)
        self.assertEqual(shifts['2026-11-26','Day']['issued'],1)
        self.assertIsNone(shifts['2026-11-26','Night']['returned'])
        public = json.dumps(shifts['2026-11-25','Night'])
        self.assertNotIn('TRANSACTION_ID',public)
        self.assertNotIn(next(iter(snap['rentals'])),public)

    def test_refresh_replaces_revised_moved_deleted_and_preserves_older_windows(self):
        old, _ = read([movement(),movement('22','B',issued='17:46:15',end='',returned=''),
                       movement('33','C',issued='17:49:00',end='',returned='')],hi='2026-11-25T19:00:00')
        old = json.loads(json.dumps(old))   # prior deployed snapshot
        # Old 17:46 remains outside the new window, and 17:49 is reported
        # again with a corrected issue time. No earlier event is double-counted.
        new, _ = read([movement('33','C',issued='17:53:00',end='',returned='')],
                      lo='2026-11-25T17:50:00', hi='2026-11-25T19:00:00',prior=old)
        result = self.render(new)
        self.assertEqual((result['2026-11-25','Day']['issued'],result['2026-11-25','Night']['returned']), (2,0))
        replay, _ = read([movement('33','C',issued='17:53:00',end='',returned='')],
                         lo='2026-11-25T17:50:00',hi='2026-11-25T19:00:00',prior=new)
        self.assertEqual(replay,new)
        newer, _ = read([], lo='2026-11-25T20:00:00',hi='2026-11-25T23:00:00', prior=new)
        night = self.render(newer)['2026-11-25','Night']
        self.assertIsNone(night['bins'][3]['issued'])
        self.assertEqual(len(night['covered_intervals']),2)

    def test_malformed_future_duplicate_conflict_and_scope_keep_unknowns(self):
        rows = [movement('44',quantity=3), movement('44',quantity=1), movement('45',quantity=-1),
                movement('46',quantity=1, issued='16:00',returned='18:15'),movement('47',issued='18:12',returned=''),
                movement('48',issued='18:16',returned='18:40')]
        snap, _ = read(rows, pull='2026-11-25T18:20:00')
        self.assertEqual(snap['excluded'],2)
        night = self.render(snap)['2026-11-25','Night']
        self.assertEqual((night['issued'],night['returned']), (2,1))
        self.assertIsNone(night['bins'][1]['returned'])
        partial, reason = read([],prior=snap,scoped=True)
        self.assertEqual(partial,snap)
        self.assertTrue(reason)
        stale, reason = read([],prior=snap,pull='2026-11-24T00:00')
        self.assertEqual(stale,snap)
        self.assertTrue(reason)

    def test_return_outside_selected_hire_window_proves_only_the_recorded_point(self):
        source = [movement(issued='17:49:00', returned='20:57:12')]
        old, _ = read(source,hi='2026-11-25T18:59:59')
        night = self.render(old)['2026-11-25','Night']
        point = night['bins'][5]
        self.assertEqual((point['issued'],point['returned'],point['covered_minutes']), (None,1,0))
        self.assertIsNone(night['bins'][4]['returned'])
        # Refreshing the return's hour does not erase evidence of an older hire.
        later, _ = read([],lo='2026-11-25T20:00:00',hi='2026-11-25T21:59:59',prior=old)
        self.assertEqual(self.render(later)['2026-11-25','Night']['returned'],1)
        # When the hire-start selection is refreshed without that hire, the
        # authoritative replacement removes both the issue and its later return.
        removed, _ = read([],hi='2026-11-25T18:59:59',prior=later)
        self.assertEqual(self.render(removed)['2026-11-25','Night']['returned'],0)

    def test_consumable_issue_per_receipt_deduplicates_skus_and_keeps_gross(self):
        def sale(receipt, sku, qty, when, **fields):
            return {**movement(receipt, sku, issued=when, quantity=qty), 'PRODUCT_CATEGORY': 'Consumable', **fields}

        a = sale('sale-1', 'disc', 6, '17:59:29')
        b = sale('sale-1', 'pen', 2, '17:59:29')
        rows = [a, b, b, a, sale('sale-2', 'disc', 1.25, '18:00:04'),
                sale('sale-3', 'tape', 2.5, '18:00:04'),
                sale('credit', 'disc', -3, '18:01'), sale('return', 'tape', 8, '18:02', TRANSACTION_TYPE='Return'),
                sale('void', 'mask', 5, '18:02', TRANSACTION_STATUS='Void'), movement('equipment')]
        snapshot, reason = read(rows)
        self.assertFalse(reason)
        result = self.render(json.loads(json.dumps(snapshot)))
        day, night = (result['2026-11-25', shift] for shift in ('Day', 'Night'))
        self.assertEqual((day['consumable_issues'], day['consumable_units']), (1, 8))
        self.assertEqual((night['consumable_issues'], night['consumable_units']), (2, 3.75))
        self.assertEqual(night['first_consumable_issues'], '2026-11-25T18:00:04')
        self.assertEqual(night['last_consumable_issues'], night['first_consumable_issues'])
        self.assertEqual(night['bins'][0]['consumable_units'], 3.75)
        at = next(e for e in night['events'] if e['at'] == night['first_consumable_issues'])
        self.assertEqual((at['consumable_issues'], at['consumable_units'], at['issued']), (2, 3.75, 0))
        self.assertEqual(night['bins'][1]['consumable_issues'], 0)
        self.assertNotIn('sale-1', json.dumps(night))
        self.assertEqual(night['returned'], 1)  # No consumable end time is a rental return.

    def test_legacy_archives_and_refresh_retain_independent_draw_coverage(self):
        def sale(receipt, when, qty=3):
            return {**movement(receipt, issued=when, quantity=qty), 'PRODUCT_CATEGORY':'Consumable'}
        old, _ = read([movement()], hi='2026-11-25T18:59:59')
        legacy = {k:v for k,v in old.items() if not k.startswith('consumable')}
        recovered, _ = read([sale('a','20:45'),sale('b','20:54')], lo='2026-11-25T20:30', hi='2026-11-25T21:59:59', prior=legacy)
        night = self.render(recovered)['2026-11-25','Night']
        self.assertIsNone(night['bins'][0]['consumable_issues'])
        self.assertIsNone(night['events'][0]['consumable_issues'])
        self.assertEqual(night['bins'][0]['returned'], 1)
        self.assertEqual(night['consumable_covered_minutes'], 90)
        self.assertEqual(night['consumable_issues'], 2)
        self.assertEqual(night['bins'][6]['consumable_issues'], 0)
        # A changed receipt moves time; a deleted receipt vanishes; replay is idempotent.
        revised = [sale('a', '21:51', 2)]
        corrected, _ = read(revised, lo='2026-11-25T20:50', hi='2026-11-25T21:59:59', prior=recovered)
        replayed, _ = read(revised, lo='2026-11-25T20:50', hi='2026-11-25T21:59:59', prior=corrected)
        self.assertEqual(replayed, corrected)
        night = self.render(corrected)['2026-11-25','Night']
        self.assertEqual((night['consumable_issues'],night['consumable_units']), (1, 2))
        stale, why = read([], pull='2026-11-25T16:00', prior=corrected)
        self.assertEqual(stale, corrected)
        self.assertTrue(why)

    def test_uncertain_consumable_receipts_do_not_create_false_zeros(self):
        def sale(receipt, when, qty):
            return {**movement(receipt, issued=when, quantity=qty), 'PRODUCT_CATEGORY':'Consumable'}
        snapshot, _ = read([sale('bad','19:01', 4),sale('bad','19:01',3),
                            sale('known','19:41',2),sale('other','20:00',1)],
                           hi='2026-11-25T19:59:59', pull='2026-11-25T19:45:00')
        night = self.render(snapshot)['2026-11-25','Night']
        self.assertEqual(snapshot['consumable_excluded'], 1)
        self.assertEqual(night['bins'][1]['consumable_issues'], 0)
        self.assertIsNone(night['bins'][2]['consumable_issues'])
        self.assertEqual(night['bins'][2]['consumable_covered_minutes'], 0)
        self.assertEqual(night['bins'][3]['consumable_issues'], 1)
        self.assertIsNone(night['bins'][4]['consumable_issues'])
        self.assertEqual(night['consumable_covered_intervals'][-1]['end'], '2026-11-25T19:45:01')

    def test_staggered_receipt_lines_cross_midnight_and_narrow_refresh(self):
        def draw(sku, day, at, quantity):
            return {**movement('same', sku, day=day, issued=at, end='',returned='',quantity=quantity),
                    'PRODUCT_CATEGORY':'Consumable'}
        before = draw('mask', DAY, '23:59:58', 2)
        after = draw('disc', '26/11/2026', '00:00:01', 4)
        before_shift = draw('pen', DAY, '17:50:00', 3)
        # First two lines span midnight during the same operating night.
        first, _ = read([before, after, after])
        night = self.render(first)['2026-11-25','Night']
        self.assertEqual((night['consumable_issues'], night['consumable_units']), (1, 6))
        self.assertEqual(night['first_consumable_issues'], '2026-11-25T23:59:58')
        self.assertEqual(night['last_consumable_units'], '2026-11-26T00:00:01')
        self.assertEqual(night['bins'][12]['consumable_issues'], 0)
        # An earlier newly evidenced line anchors issue count on day shift; all
        # six night units still belong to their actual scan times.
        revised, _ = read([before_shift], lo='2026-11-25T17:45', hi='2026-11-25T17:59:59', prior=first)
        day, night = (self.render(revised)['2026-11-25', shift] for shift in ('Day', 'Night'))
        self.assertEqual((day['consumable_issues'], day['consumable_units']), (1, 3))
        self.assertEqual((night['consumable_issues'], night['consumable_units']), (0, 6))
        # A fresh post-midnight pull removes only that line, keeping earlier
        # lines of the same transaction intact. Reprocessing cannot double count.
        removed, _ = read([],lo='2026-11-26T00:00', hi='2026-11-26T00:10:00',prior=revised)
        night = self.render(removed)['2026-11-25','Night']
        self.assertEqual((night['consumable_issues'], night['consumable_units']), (0, 2))

    def test_real_partial_workbook_keeps_known_issues_without_claiming_zero(self):
        known = {**movement('previous','old',issued='18:25'), 'PRODUCT_CATEGORY': 'Consumable'}
        full, _ = read([known])
        known2 = {**movement('current','fresh',issued='19:05',quantity=4), 'PRODUCT_CATEGORY': 'Consumable'}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'partial.xlsx'
            wb = openpyxl.Workbook()
            sheet = wb.active
            sheet.title = 'TRANSACTION_CHARGES'
            keys = sorted(known2)
            sheet.append(keys)
            sheet.append([known2[k] for k in keys])
            wb.save(path)
            wb.close()
            reference = {'schedule': SCHEDULE, 'requested': datetime.fromisoformat('2026-11-26T06:00'),
                         'period': (datetime.fromisoformat('2026-11-25T17:45'),
                                    datetime.fromisoformat('2026-11-26T06:00'))}
            partial, why = moves.snapshot(path, reference, SCHEDULE, full)
        self.assertFalse(why)
        self.assertTrue(partial['consumable_partial_source'])
        night = self.render(partial)['2026-11-25', 'Night']
        self.assertEqual((night['consumable_issues'], night['consumable_units']), (2, 5))
        self.assertEqual(night['consumable_covered_minutes'], 0)
        self.assertEqual(night['bins'][0]['consumable_issues'], 1)
        self.assertIsNone(night['bins'][1]['consumable_issues'])
        self.assertEqual(night['bins'][2]['consumable_units'], 4)
