import base64
import copy
import hashlib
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

    def test_offline_coates_reference_for_saved_and_current_registers(self):
        name = 'Leaf/Debris Blower - Battery - Greener Choice'
        base = {'id': 'rental:blower', 'source_ref': 'BLOWER', 'description': name, 'owner': 'Coates'}

        def resolved(**changes):
            web = self.web()
            row = {**base, **changes}
            attach({'asset': row}, web.inspection_pictures)
            return row, web

        # A saved dashboard may have no variant record for the asset.
        row, web = resolved(description=name.lower())
        for field in ('photo_url', 'photo_detail_url'):
            key = row[field].removeprefix('/report-media/')
            mime, data = web.images[key]
            self.assertEqual(mime, 'image/webp')
            self.assertEqual(key, hashlib.sha256(data).hexdigest() + '.webp')
        self.assertIn('Coates', row['photo_caption'])
        for changes in ({'owner': 'MMG'}, {'description': 'Leaf/Debris Blower - Battery'},
                        {'description': name + ' kit'}, {'id': 'site:123'},
                        {'source_ref': 'RAD-01', 'id': 'rental:rad-01'}):
            self.assertNotIn('photo_url', resolved(**changes)[0])

        group = {'name': name, 'assets': [{'id': 'BLOWER'}], 'pic': None}
        self.data['utilisation']['variants'].append(group)
        self.assertEqual(resolved()[0]['photo_url'], row['photo_url'])
        group['pic'] = 0
        self.assertNotEqual(resolved()[0]['photo_url'], row['photo_url'])
        group['picture_conflict'] = True
        self.assertNotIn('photo_url', resolved()[0])
        self.data['job']['title'] = 'Another site'
        self.assertNotIn('photo_url', resolved()[0])

    def test_range_photo_note_requires_distinct_sling_skus_with_the_same_image(self):
        self.data['cpics'].extend([picture('one-tonne sling'), picture('another sling')])
        self.data['clines'].extend([
            {'sku': 'S-02', 'name': 'Sling, endless, 1 tonne, 3 m', 'cp': 1},
            {'sku': 'B-01', 'name': 'Sling bag', 'cp': 0},
            {'sku': 'S-03', 'name': 'Sling, endless, 2 tonnes, 2 m', 'cp': 2},
            {'sku': 'S-03', 'name': 'Sling, endless, 2 tonnes, 2 m', 'cp': 2}])
        result = {'stock_lines': [{'source_ref': line['sku'], 'description': line['name']}
                                  for line in self.data['clines']],
                  'assets': [{'id': 'site:new', 'source_ref': 'S-01', 'description': 'SLING,ENDLESS,1T'}]}
        attach(result, self.web().inspection_pictures)
        first, second, bag, unique, duplicate = result['stock_lines']
        self.assertEqual(first['photo_url'], second['photo_url'])
        self.assertIn('Check the sling tag', first['photo_caption'])
        self.assertEqual(first['photo_caption'], second['photo_caption'])
        self.assertEqual(first['photo_caption'], result['assets'][0]['photo_caption'])
        for other in (bag, unique, duplicate):
            self.assertNotIn('photo_caption', other)
