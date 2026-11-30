import base64
import copy
import json
import unittest

from inspection_photos import attach
from report_delivery import WebReport


def picture(label):
    return 'data:image/png;base64,' + base64.b64encode(label.encode()).decode()


class InspectionPhotos(unittest.TestCase):
    def setUp(self):
        self.data = {
            'job': {'title': 'MMG Dugald River'},
            'pics': [picture('radio'), picture('larger radio'), picture('tool battery')],
            'detail_pics': {'0': picture('radio detail')},
            'tool_photo_sources': {'0': {'reference': 'Handset model reference', 'supplier': 'Catalogue'}},
            'tools': {'RADIO MODEL A': {'name': 'Radio · model A', 'pic': 1}},
            'assets': [{'i': 'RAD-01', 'dk': 'RADIO MODEL A'}],
            'utilisation': {'variants': [
                {'name': 'Portable radio', 'aliases': ['Radio model A'], 'assets': [{'id': 'RAD-01'}], 'pic': 0},
                {'name': 'Battery 18V', 'assets': [{'id': 'PACK-02'}], 'pic': 2}]},
            'clines': [{'sku': 'S-01', 'name': 'Round sling 1 tonne', 'cp': 0}],
            'consumable_usage': {'rows': [{'sku': 'S-01', 'name': 'SLING,ENDLESS,1T'}]},
            'cpics': [picture('one-tonne sling')]}

    def web(self):
        return WebReport(('<script>const D=' + json.dumps(self.data) + ';</script>').encode())

    def test_exact_catalogue_pairs_and_manual_enrolments(self):
        web = self.web()
        rows = [{'id': 'rental:rad-01', 'source_ref': 'RAD-01', 'description': 'radio model A'},
                {'id': 'rental:prior', 'source_ref': 'ARCHIVED', 'description': 'Battery 18V'},
                {'id': 'site:123', 'source_ref': 'S-01', 'description': 'SLING,ENDLESS,1T'}]
        line = {'source_ref': 'S-01', 'description': 'Round sling 1 tonne'}
        register = {'assets': rows, 'stock_lines': [line]}
        detail = {'asset': copy.deepcopy(rows[0])}
        attach(register, web.inspection_pictures)
        attach(detail, web.inspection_pictures)
        self.assertEqual(rows[0], detail['asset'])
        self.assertIn('Handset model reference', rows[0]['photo_caption'])
        for row, label in zip(rows + [line], ['radio', 'tool battery', 'one-tonne sling', 'one-tonne sling']):
            self.assertEqual(web.images[row['photo_url'].removeprefix('/report-media/')][1], label.encode())
        self.assertEqual(web.images[rows[0]['photo_detail_url'].split('/')[-1]][1], b'radio detail')
        self.assertNotIn('photo_detail_url', line)

    def test_ambiguous_mismatched_and_unverified_media_are_omitted(self):
        self.data['utilisation']['variants'].extend([
            {'name': 'Portable radio', 'assets': [{'id': 'OTHER'}], 'pic': 1},
            {'name': 'Battery 18V', 'assets': [{'id': 'PACK-02'}], 'picture_conflict': True}])
        self.data['clines'] += [{'sku': 'S-01', 'name': 'Another sling', 'cp': 1}]
        self.data['cpics'].append('https://example.com/unknown.png')
        self.data['detail_pics']['0'] = '/report-media/' + '0' * 64 + '.png'
        register = {'assets': [
            {'id': 'rental:prior', 'source_ref': 'OLD', 'description': 'Portable radio'},
            {'id': 'rental:rad-01', 'source_ref': 'RAD-01', 'description': 'Battery 18V'},
            {'id': 'rental:pack-02', 'source_ref': 'PACK-02', 'description': 'Battery 18V'},
            {'id': 'site:new', 'source_ref': 'S-01', 'description': 'Round sling 1 tonne'}]}
        web = self.web()
        attach(register, web.inspection_pictures)
        self.assertTrue(all('photo_url' not in row for row in register['assets']))
        known = {'asset': {'id': 'rental:rad-01', 'source_ref': 'RAD-01', 'description': 'Radio model A'}}
        attach(known, web.inspection_pictures)
        self.assertIn('photo_url', known['asset'])
        self.assertNotIn('photo_detail_url', known['asset'])

    def test_legacy_snapshot_and_incomplete_optional_photo_data(self):
        del self.data['utilisation']
        self.data['assets'].append({'i': [], 'dk': 'RADIO MODEL A'})
        self.data['consumable_usage']['rows'].append({'sku': {}})
        self.data['clines'].append({'sku': {}, 'cp': True})
        self.data['detail_pics'] = 'invalid'
        web = self.web()
        result = {'asset': {'id': 'rental:rad-01', 'description': 'Radio model A', 'source_ref': 'RAD-01'}}
        attach(result, web.inspection_pictures)
        self.assertEqual(web.images[result['asset']['photo_url'].split('/')[-1]][1], b'larger radio')
        self.data['job']['title'] = 'Another site'
        attach(result, self.web().inspection_pictures)
        self.assertNotIn('photo_url', result['asset'])
