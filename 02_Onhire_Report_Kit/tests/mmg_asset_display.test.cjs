const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const template = fs.readFileSync(path.join(__dirname, '..', 'showcase_page.html'), 'utf8');
const rules = template.slice(template.indexOf('const mmgAssetBarcodes='), template.indexOf("$('#hire-checks').hidden="));

test('equipment displays the marked reference while exact lookup supports both identifiers', () => {
  const data = {
    assets: [
      {i: 'ZINI-TEST-01', b: 'TEST/007', mmg_owned: true},
      {i: 'ZINI-TEST-02', b: 'ZINI-TEST-02', mmg_owned: true},
      {i: 'ZINI-TEST-03', b: 'ZINI-TEST-04', mmg_owned: true},
      {i: 'SITE-TEST-04', b: 'PRIVATE'},
      {i: 'COATES-TEST-05', b: 'LOCAL-05'},
    ],
    mmg_asset_barcodes: {'ZINI-TEST-01': 'TEST/007', 'ZINI-TEST-02': 'ZINI-TEST-02', 'ZINI-TEST-03': 'ZINI-TEST-04'},
    onhire: [{item: 'SITE-TEST-04', own: 'MMG'}],
  };
  const api = vm.runInNewContext(rules + '\n({assetReference,equipmentBarcode,matchingAssetKeys,stocktakeReference})',
    {D: data, mmgDugaldRiver: true});
  assert.equal(api.assetReference('ZINI-TEST-01'), 'MMG asset reference TEST/007');
  for (const id of ['ZINI-TEST-02', 'ZINI-TEST-03', 'SITE-TEST-04']) {
    assert.equal(api.assetReference(id), 'MMG asset reference not recorded');
    assert.equal(api.equipmentBarcode(id, data.assets.find(a => a.i === id).b), '');
    assert.equal(api.stocktakeReference({kind:'tool', key:id}), 'MMG asset reference not recorded');
  }
  assert.deepEqual([...api.matchingAssetKeys('test/007')], ['ZINI-TEST-01']);
  assert.deepEqual([...api.matchingAssetKeys('zini-test-01')], ['ZINI-TEST-01']);
  assert.equal(api.matchingAssetKeys('ZINI-TEST-04'), undefined);
  assert.equal(api.assetReference('COATES-TEST-05'), 'COATES-TEST-05');
  assert.equal(api.equipmentBarcode('COATES-TEST-05', 'LOCAL-05'), 'LOCAL-05');
});
