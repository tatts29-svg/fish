import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

import inspection_catalog
import inspection_store as store


def handset(key, mark='', **changes):
    return {'id': 'rental:' + key, 'physical_ref': mark, 'source_ref': key, 'category': 'radio',
            'owner': 'MMG', 'description': 'Motorola radio', 'serial_applicable': True, 'registers': ['radio'], **changes}


class RadioLabelPhotos(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.rows = []
        self.enterContext(patch.object(inspection_catalog, 'catalogue', side_effect=lambda _: {
            'assets': self.rows, 'stock_lines': [], 'as_at': '2026-11-25'}))
        self.enterContext(patch.dict(os.environ, {'MMG_RADIO_LABELS_FILE': '', 'MMG_RADIO_LABELS': ''}))

    def labels(self, *rows):
        os.environ['MMG_RADIO_LABELS'] = json.dumps(rows)

    def test_marks_and_reviewed_history_without_inventing_assets_or_confirming_candidates(self):
        self.rows.extend([handset('alpha', 'SD8000/01'), handset('beta'), handset('gamma', 'SD8000/03')])
        self.labels({'mark': 'SD8000/01', 'serial': 'ABC0001'},
                    {'mark': 'SD8000/02', 'serial': 'ABC0002', 'source_ref': 'beta'},
                    {'mark': 'SD8000/03', 'candidate': 'ABC0003'},
                    {'mark': 'SD8000/04', 'serial': 'ABC0004', 'source_ref': 'absent'})
        register = store.view(self.folder)
        self.assertEqual(len(register['assets']), 3)
        records = register['radio_photo_records']
        self.assertEqual([row['status'] for row in records], ['matched'] * 3 + ['unlinked'])
        self.assertEqual(records[1]['match'], 'archived_reference')
        get = lambda key: store.view(self.folder, 'rental:' + key)['asset']
        self.assertEqual((get('alpha')['serial'], get('beta')['physical_ref']), ('ABC0001', 'SD8000/02'))
        self.assertEqual(get('gamma')['serial'], '')
        self.assertEqual(get('gamma')['radio_photo']['candidate'], 'ABC0003')
        self.rows[1]['in_inventory'] = False
        # A saved record can still be opened, but an archive crosswalk alone cannot
        # establish that a newly photographed handset is in the current inventory.
        with patch.object(store, '_catalogue', return_value={'assets': self.rows, 'stock_lines': []}):
            self.assertEqual(store.view(self.folder)['radio_photo_records'][1]['status'], 'unlinked')
        self.rows[0]['physical_ref'] = ''
        self.assertEqual(get('alpha')['serial'], '')
        self.rows.append(handset('late', 'SD8000/04'))
        self.assertEqual(get('late')['serial'], 'ABC0004')
        self.assertEqual(len(store.view(self.folder)['radio_photo_records']), 4)

    def test_conflicting_marks_or_serials_and_wrong_types_are_preserved(self):
        self.rows.extend([handset('direct', 'SD8000/01'), handset('archive'),
                          handset('othermark', 'SD7000/99'), handset('recorded', 'SD8000/03', serial='REC0123'),
                          handset('nonradio', 'SD8000/04', registers=['radio_battery'], serial_applicable=False),
                          handset('otherowner', owner='Coates'), handset('othermake', description='Other make radio'),
                          handset('serialclash', 'SD8000/07')])
        self.labels({'mark': 'SD8000/01', 'serial': 'PHOTO01', 'source_ref': 'archive'},
                    {'mark': 'SD8000/02', 'serial': 'PHOTO02', 'source_ref': 'othermark'},
                    {'mark': 'SD8000/03', 'serial': 'PHOTO03'}, {'mark': 'SD8000/04', 'serial': 'PHOTO04'},
                    {'mark': 'SD8000/05', 'serial': 'PHOTO05', 'source_ref': 'otherowner'},
                    {'mark': 'SD8000/06', 'serial': 'PHOTO06', 'source_ref': 'othermake'},
                    {'mark': 'SD8000/07', 'serial': 'REC0123'})
        data = store.view(self.folder)
        self.assertEqual([r['status'] for r in data['radio_photo_records']], ['ambiguous'] + ['conflict'] * 6)
        self.assertEqual([r['serial'] for r in data['assets'] if r['serial']], ['REC0123'])
        self.assertEqual(store.view(self.folder, 'rental:othermark')['asset']['physical_ref'], 'SD7000/99')

    def test_manual_correction_overrides_photo_and_uses_displayed_serial_as_edit_baseline(self):
        self.rows.append(handset('radio', 'SD8000/09'))
        self.labels({'mark': 'SD8000/09', 'serial': 'PHOTO09'})
        change = {'request_id': str(uuid4()), 'asset_id': 'rental:radio', 'previous_serial': 'PHOTO09', 'serial': 'EDIT09'}
        self.assertEqual(store.submit(self.folder, 'serial', change), store.submit(self.folder, 'serial', change))
        result = store.view(self.folder, 'rental:radio')
        self.assertEqual(result['asset']['serial'], 'EDIT09')
        self.assertEqual(result['asset']['radio_photo']['status'], 'conflict')
        self.assertEqual(len(result['serial_changes']), 1)

    def test_invalid_data_does_not_assign_a_serial_or_block_the_equipment_register(self):
        self.rows.append(handset('radio', 'SD8000/05'))
        self.labels({'mark': 'SD8000/05', 'serial': 'SAME'}, {'mark': 'SD8000/06', 'serial': 'SAME'})
        result = store.view(self.folder)
        self.assertEqual(result['radio_photo_records'], [])
        self.assertTrue(result['radio_photo_notice'])
        self.assertEqual(result['assets'][0]['serial'], '')
