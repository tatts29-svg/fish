import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from inspection_catalog import CatalogueError, catalogue, classify, project
from upload_policy import MMG_SCHEDULE


class InspectionCatalogue(unittest.TestCase):
    def test_equipment_scope_distinguishes_mains_fall_protection_and_tool_tethers(self):
        cases = [
            ('Earth Leakage Power Pack Device - 15A', 'electrical', 'primary'),
            ('MILWAUKEE DUEL POWER M18 TOWER LIGHT', 'electrical', 'related'),
            ('Motorola radio battery', 'electrical', 'related'),
            ('Lanyard - Retractable', 'height', 'primary'),
            ('Tool Lanyard SWL 7kg', 'height', 'related'),
            ('Chain block 2T', 'lifting', 'primary'),
            ('Sling,Endless,Rnd,2T,3M', 'lifting', 'primary'),
        ]
        for description, group, priority in cases:
            with self.subTest(description=description):
                entry = classify(description)
                self.assertEqual((entry['category'], entry['priority']), (group, priority))
        for name in ('Chain lubricant', 'Safety holder – flogger', 'Socket Adaptor', 'Helmet Lift Front', 'Air hose whip'):
            self.assertIsNone(classify(name))

    def test_published_data_keeps_individual_ids_separate_from_stock_lines(self):
        def tool(key, name, owner, barcode):
            return dict(kind='tool', key=key, name=name, owner=owner, barcode=barcode,
                        who='Private test name', checks=[{'person': 'Private test name'}])
        report = {'utilisation': {'asat': '2026-11-29T07:00'}, 'sales_asat': '2026-11-29T07:01',
                  'stocktake': {'schedule': MMG_SCHEDULE, 'rows': [
                      tool('ZINI-A', 'Motorola radio battery', 'MMG', 'ZINI-A'),
                      tool('ZINI-B', 'Motorola radio', 'MMG AUSTRALIA LIMITED', 'SD44'),
                      tool('A003', 'Rope Lanyard - Single Tail', 'Coates', '123'),
                      tool('D004', 'Vernier digital 150mm', 'Third party', 'Verniers001'),
                      {'kind': 'cons', 'key': 'S002', 'name': 'SLING,ENDLESS,RND,2T,3M', 'expected': 0},
                      {'kind': 'cons', 'key': 'T003', 'name': 'TAPE,INS,ELEC,BLK', 'expected': None},
                      {'kind': 'cons', 'key': 'G004', 'name': 'Gloves, cotton', 'expected': 12}]},
                  'mmg_asset_barcodes': {'ZINI-A': 'SD0001/004'}}
        result = project(report)
        marked = {r['id']: r['physical_ref'] for r in result['assets']}
        self.assertEqual(marked, {'rental:zini-a': 'SD0001/004', 'rental:zini-b': '', 'rental:a003': 'A003',
                                  'rental:d004': 'Verniers001'})
        self.assertEqual(next(r['barcode'] for r in result['assets'] if r['id'] == 'rental:a003'), '123')
        self.assertEqual({r['source_ref']: r['available'] for r in result['stock_lines']}, {'S002': 0, 'T003': None})
        self.assertFalse(any('id' in row or 'physical_ref' in row for row in result['stock_lines']))
        self.assertNotIn('Private test name', json.dumps(result))
        self.assertEqual(result['as_at'], '2026-11-29T07:00')
        self.assertEqual(result['sales_as_at'], '2026-11-29T07:01')

    def test_original_report_and_next_publication_are_read_without_rebuilding(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            def publish(schedule, source_ref):
                payload = {'stocktake': {'schedule': schedule, 'rows': [
                    {'kind': 'tool', 'key': source_ref, 'name': 'Extension lead - 240V', 'owner': 'Coates'}]}}
                staged = root / 'new.html'
                staged.write_text('<script>const D=' + json.dumps(payload) + ';</script>')
                staged.replace(root / 'report.html')
            with self.assertRaises(CatalogueError):
                catalogue(root)
            for key in ('LEAD-001', 'LEAD-002'):
                publish(MMG_SCHEDULE, key)
                self.assertEqual([r['source_ref'] for r in catalogue(root)['assets']], [key])
            publish('Different job', 'LEAD-003')
            with self.assertRaises(CatalogueError):
                catalogue(root)
