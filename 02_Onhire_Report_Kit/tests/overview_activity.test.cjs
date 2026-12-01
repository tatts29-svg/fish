const { test } = require('node:test');
const assert = require('node:assert/strict');
const { summarize } = require('../mmg_overview_activity.js');

test('shows the shutdown headcount independently of the named workers visible to this role', () => {
  const data = { overview_activity: { distinct_store_users: 12, worker_scope: 'current_holders',
    workers: [{ name: 'A. Example', company: 'Example', active_days: 2 }] } };
  assert.equal(summarize(data).distinctStoreUsers, 12);
  assert.equal(summarize(data, { distinct_store_users: 0, workers: [] }).distinctStoreUsers, 0);
  for (const value of [undefined, null, -1]) {
    assert.equal(summarize(data, { distinct_store_users: value, workers: data.overview_activity.workers }).distinctStoreUsers, null);
  }
});

test('counts rental issues in the recorded window and consumable quantities in compatible units', () => {
  const data = {
    tools: { DRILL: { name: 'Drill' } },
    utilisation: {
      variants: [{ history_key: 'one', name: 'Drill' }, { history_key: 'two', name: 'DRILL' }],
      insights: { interval: { start: '2026-01-01', end: '2026-01-03', days: [
        { variants: { one: { issues: 3, used: 2, peak: 1 }, two: { issues: 1 } } },
        { variants: { one: { issues: 2 }, other: { issues: 11 } } }
      ] } }
    },
    stock_categories: { consumables: { products: [
      { name: 'Cloth', issued: 8, unit: 'EA', available: 200 }, { name: 'Cloth', issued: 2, unit: 'ea' },
      { name: 'Cloth', issued: 3, unit: 'box' }, { name: 'Unused', issued: 0 }, { name: 'Unknown' }
    ] } },
    clines: [{ name: 'Cloth' }]
  };
  const view = summarize(data);
  assert.equal(view.tools[0].count, 6);
  assert.equal(view.tools[0].key, 'DRILL');
  assert.equal(view.toolEnd, '2026-01-03');
  assert.deepEqual(view.consumables.map(r => [r.name, r.count, r.unit]), [['Cloth', 10, 'ea'], ['Cloth', 3, 'box']]);
  const evidence = { tools: [{ name: 'Drill', count: 9 }], tools_through: '2026-01-05' };
  assert.equal(summarize(data, evidence).tools[0].count, 9);
  assert.equal(summarize(data, evidence).toolEnd, '2026-01-05');
  assert.deepEqual(summarize(data, { tools: [] }).tools, []);
});

test('uses completed calendar-date pairs, preserves tied ranks and separates small samples', () => {
  const records = [
    { company: 'North', same: 5, eligible: 10 }, { company: 'South', same: 4, eligible: 8 },
    { company: 'East', same: 5, eligible: 5 }, { company: 'West', same: 0, eligible: 6 },
    { company: 'New', same: 0, eligible: 2 }, { company: 'No dates', same: 0, eligible: 0 },
    { company: 'Invalid', same: 6, eligible: 5 }
  ];
  const data = { return_followup: { companies: [{ company: 'Fallback', current: {
    calendar_day: { same: 1, eligible: 5 }, shift: { same: 5, eligible: 5 }
  }, previous: [{ calendar_day: { same: 3, eligible: 3 } }] }] } };
  const model = summarize(data, { companies: records });
  assert.equal(model.companyScope, 'all');
  assert.deepEqual(model.companies.best.map(r => [r.name, r.rank]), [['East', 1], ['North', 2], ['South', 2], ['West', 4]]);
  assert.equal(model.companies.lowest[0].name, 'West');
  assert.deepEqual(model.companies.small.map(r => [r.name, r.rank, r.eligible]), [['New', null, 2]]);
  assert.deepEqual(summarize(data, { companies: [] }).companies.best, []);
  const fallback = summarize(data);
  assert.equal(fallback.companyScope, 'current-holders');
  assert.equal(fallback.companies.best[0].percent, 20);
});

test('counts store days for the permitted population without multiplying a worker by their assets', () => {
  const data = {
    onhire: [{ who: 'Sam', co: 'North', store_frequency: { active_days: 4 } },
      { who: 'Sam', co: 'North', store_frequency: { active_days: 4 } }],
    people: [{ name: 'Sam', co: 'North', key: 'SAM', iss: 100 }, { name: 'Other', co: 'North', key: 'OTHER', iss: 200 }]
  };
  assert.equal(summarize(data).workerScope, 'current-holders');
  assert.deepEqual(summarize(data).workers.map(r => [r.key, r.count]), [['SAM', 4]]);
  const evidence = { worker_scope: 'all_workers', workers: [
    { name: 'Sam', company: 'North', active_days: 4 }, { name: 'Other', company: 'North', active_days: 4 }
  ] };
  const report = summarize(data, evidence);
  assert.equal(report.workerScope, 'all');
  assert.deepEqual(report.workers.map(r => r.rank), [1, 1]);
  assert.deepEqual(summarize(data, { worker_scope: 'current_holders', workers: [] }).workers, []);
});

test('honours the approved closeout including zero outstanding and uses the physical asset reference', () => {
  const row = { desc: 'Radio', item: 'ZINI-001', own: 'MMG', who: 'Sam', pk: 'SAM', co: 'North', days: 0 };
  const data = { onhire: [row], mmg_asset_barcodes: { 'ZINI-001': 'SD001' } };
  assert.equal(summarize(data).outstanding.rows[0].reference, 'MMG asset reference SD001');
  assert.deepEqual(summarize({}).outstanding, { closed: false, asAt: '', rows: [], leaders: [], holders: [], total: null });
  const cleared = summarize({ ...data, closeout: { not_returned: [], asat: '2026-01-03' } }).outstanding;
  assert.deepEqual(cleared, { closed: true, asAt: '2026-01-03', rows: [], leaders: [], holders: [], total: 0 });
  const closed = summarize({ ...data, onhire: [], closeout: { not_returned: [row] } }).outstanding;
  assert.equal(closed.total, 1);
  assert.deepEqual(closed.leaders, [{ name: 'North', count: 1 }]);
  assert.deepEqual(closed.holders, [{ name: 'Sam', company: 'North', count: 1 }]);
  assert.equal(closed.rows[0].key, 'SAM');
});
