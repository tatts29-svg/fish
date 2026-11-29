import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mmg_asset_barcodes as barcodes
import qr_facts
from variant_history import unique_assets


def asset(item, barcode='', owner='MMG', **extra):
    return dict(ITEM_NUMBER=item, ITEM_BARCODE=barcode, OWNER=owner, **extra)


def transaction(item, barcode, owner=''):
    return {'PRODUCT_CATEGORY': 'Rental', 'SKU/ITEM_NUMBER': item, 'LATEST_BARCODE': barcode,
            'ITEM_OWNER': owner}


def verified(rows, *, transactions=(), stocktake=(), prior=(), sales=(), history=()):
    rental, _, _ = unique_assets(rows)
    return barcodes.build(rows, rental, sales, transactions, stocktake, prior, history=history)


class MmgBarcodes(unittest.TestCase):
    def test_explicit_foreign_project_is_ineligible_even_if_schedule_labels_match(self):
        self.assertFalse(barcodes.matching_project({'project': 'Other mine'}, 'project'))
        self.assertTrue(barcodes.matching_project({'project': 'MMG Dugald River Mine'}, 'project'))
        self.assertTrue(barcodes.matching_project({}, 'project'))

    def test_exact_source_pairs_and_current_mmg_ownership(self):
        rows = [asset('TOOL-001', 'SD8877/023'), asset('TOOL-002', 'TOOL-002'),
                asset('TOOL-003'), asset('TOOL-004', owner='Coates'), asset('TOOL-005'),
                asset('TEST-TOOL-0042', owner='MMG AUSTRALIA LIMITED')]
        tx = [transaction('TOOL-002', 'SD8877/002'), transaction('002', 'SD0003/002'),
              transaction('TOOL-004', 'SD8877/004'), transaction('TOOL-005', 'TOOL-005')]
        sightings = [('tool', 'TOOL-003', 'SD8877/003', 'MMG')]
        history = [{'item': 'TEST-TOOL-0042', 'mmg_barcode': 'LAB7777/042'}]
        actual, learned = verified(rows, transactions=tx, stocktake=sightings, history=history)
        self.assertEqual(actual, {'TOOL-001': 'SD8877/023', 'TOOL-002': 'SD8877/002',
                                  'TOOL-003': 'SD8877/003', 'TEST-TOOL-0042': 'LAB7777/042'})
        later = [dict(row, ITEM_BARCODE=row['ITEM_NUMBER']) for row in rows]
        self.assertEqual(verified(later, prior=learned, history=history)[0], actual)
        self.assertNotIn('TOOL-003', verified([dict(row, OWNER='Coates') for row in later], prior=learned)[0])

    def test_physical_numeric_and_alphanumeric_tags_are_literal_and_survive_rebuild(self):
        rows = [asset('ZINI001', '002049'), asset('ZINI002'), asset('ZINI003', 'ZINI004'),
                asset('ZINI005', 'RIG-7', SKU_NUMBER='RIG-7'), asset('ZINI006', 'N/A'),
                asset('ZINI007', '0000'), asset('ZINI008', 'DRILL7'), asset('ZINI009', 'ZINI009'),
                asset('ZINI010', 'ZINI010', PRODUCT_VARIANT='Drill7')]
        tx = [transaction('ZINI002', 'MMG-A17/002'), transaction('ZINI009', 'ZINI009')]
        actual, learned = verified(rows, transactions=tx)
        self.assertEqual(actual, {'ZINI001': '002049', 'ZINI002': 'MMG-A17/002'})
        fresh = [dict(row, ITEM_BARCODE=row['ITEM_NUMBER']) for row in rows]
        self.assertEqual(verified(fresh, prior=learned)[0], actual)
        repeated, _ = verified([*rows, asset('DIFFERENT', '002049')], transactions=tx)
        self.assertNotIn('ZINI001', repeated)

    def test_collisions_with_other_asset_sku_unassigned_barcode_and_non_rental_category(self):
        cases = [
            ([asset('OTHER', 'SD01/001')], [], []),
            ([asset('sd01/001', owner='Coates')], [], []),
            ([asset('', 'SD01/001')], [], []),
            ([asset('tool-a')], [], []),
            ([], [], [{'SKU_NUMBER': 'SD01/001'}]),
            ([], [], [{'SKU_NUMBER': 'CON', 'SKU_BARCODE': 'sd01/001'}]),
            ([], [dict(transaction('TOOL-A', 'SD01/001'), PRODUCT_CATEGORY='Consumable')], []),
            ([], [transaction('TOOL-A', 'SD01/001', owner='Coates')], []),
            ([asset('TOOL-A', 'SD01/001', owner='Coates')], [], []),
        ]
        for extra, tx, sales in cases:
            with self.subTest(extra=extra, tx=tx, sales=sales):
                self.assertEqual(verified([asset('TOOL-A', 'SD01/001'), *extra],
                                          transactions=tx, sales=sales)[0], {})

    def test_conflict_survives_pull_but_repeated_agreement_is_valid(self):
        row = asset('TOOL-F', 'SD8877/003')
        result, learned = verified([row, row], transactions=[transaction('TOOL-F', 'SD8877/003')])
        self.assertEqual(result, {'TOOL-F': 'SD8877/003'})
        new = asset('TOOL-F', 'SD8877/004')
        result, disputed = verified([new], prior=learned)
        self.assertEqual(result, {})
        self.assertEqual(verified([asset('TOOL-F')], prior=disputed)[0], {})

    def test_scoped_history_requires_eligible_owner_and_drops_withdrawn_label(self):
        owners = {('MMG1', 'DRILL'): {'MMG'}}
        facts = {'hires': [{'item': 'MMG1', 'name': 'Drill'}],
                 'movements': [{'item': 'MMG1', 'name': 'Drill', 'event_key': 'coates'},
                               {'item': 'MMG1', 'name': 'Drill', 'event_key': 'mmg'},
                               {'item': 'MMG1', 'name': 'Other description', 'event_key': 'unknown'},
                               {'item': 'withdrawn', 'name': 'Old', 'source_owner': 'MMG',
                                'mmg_barcode': 'SD99/009', 'event_key': 'old'}]}
        qr_facts.apply_asset_labels(facts, owners, {'coates': {'Coates'}}, lambda name, owner: name,
                                    {'MMG1': 'SD0010/002'})
        self.assertEqual(facts['hires'][0]['mmg_barcode'], 'SD0010/002')
        self.assertEqual([r.get('mmg_barcode') for r in facts['movements']],
                         [None, 'SD0010/002', None, None])

    def test_prior_private_snapshots_without_observation_arrays_revalidate_confirmed_rental_rows(self):
        old = {'hires': [{'item': 'LAB001', 'source_owner': 'MMG', 'mmg_barcode': '00123'},
                         {'item': 'LAB002', 'source_owner': '', 'mmg_barcode': 'SD7777/002'},
                         {'item': 'LAB003', 'source_owner': 'Coates', 'mmg_barcode': 'SD7777/003'}],
               'movements': [{'item': 'LAB004', 'source_owner': 'MMG', 'mmg_barcode': 'ZINI-004'}]}
        rows = [asset('LAB001'), asset('LAB002'), asset('LAB003'), asset('LAB004')]
        seen = barcodes.prior_observations(old)
        self.assertEqual(verified(rows, prior=seen)[0], {'LAB001':'00123'})
        self.assertEqual(verified([dict(r, OWNER='Coates') for r in rows], prior=seen)[0], {})
        self.assertEqual(verified([*rows, asset('OTHER', '00123')], prior=seen)[0], {})
        old['mmg_asset_barcode_observations'] = []
        self.assertEqual(barcodes.prior_observations(old), [])

    def test_private_seed_import_merges_idempotently_and_conflicts_leave_last_good_register(self):
        record = dict(item='TEST-ASSET-42', mmg_barcode='LAB-0042', source_kind='RENTAL_STOCK',
                      source_schedule='MMG Shutdown July 2026', source_requested='2026-09-01T09:00')
        payload = dict(project=barcodes.PROJECT, schema=1, entries=[record])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / barcodes.PRIVATE_SEED
            self.assertEqual(barcodes.merge_seed(tmp, payload), dict(received=1, added=1, total=1))
            first = path.read_bytes()
            self.assertEqual(barcodes.merge_seed(tmp, payload)['added'], 0)
            for invalid in (dict(payload, project='Elsewhere'), dict(payload, entries=[]),
                            dict(payload, entries=[dict(record, mmg_barcode='LAB-0043')]),
                            dict(payload, entries=[dict(record, item='OTHER-ASSET-43')]),
                            dict(payload, entries=[dict(record, source_kind='SKU_NUMBER')]),
                            dict(payload, entries=[dict(record, source_schedule='Other job')])):
                with self.assertRaises(ValueError):
                    barcodes.merge_seed(tmp, invalid)
                self.assertEqual(path.read_bytes(), first)
            addition = dict(payload, entries=[dict(record, item='LAB-ASSET-45', mmg_barcode='NEW-045')])
            with patch.object(barcodes.os, 'replace', side_effect=OSError('failed write')), self.assertRaises(OSError):
                barcodes.merge_seed(tmp, addition)
            self.assertEqual(path.read_bytes(), first)
            self.assertEqual(list(Path(tmp).iterdir()), [path])
            self.assertEqual(barcodes.merge_seed(tmp, addition)['total'], 2)
            history = barcodes.load_seed(path)
            rows = [asset('TEST-ASSET-42'), asset('LAB-ASSET-45', owner='Coates')]
            self.assertEqual(verified(rows, history=history)[0], {'TEST-ASSET-42':'LAB-0042'})
            self.assertEqual(verified(rows)[0], {})
