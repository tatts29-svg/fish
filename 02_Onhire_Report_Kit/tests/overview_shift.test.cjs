const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const window = {};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '..', 'shift_trends.js'), 'utf8'), {window});
const night = {day:'2026-11-28', shift:'Night', start:'2026-11-28T18:00:00', end:'2026-11-29T06:00:00'};
const day = {day:'2026-11-29', shift:'Day', start:night.end, end:'2026-11-29T18:00:00'};
const records = {as_at:'2026-11-29T00:40:00', shifts:[night, day]};

test('Overview keeps post-midnight activity on the night shift that started it', () => {
  const {shiftAtReport} = window.MMGShiftTrends;
  assert.equal(shiftAtReport(records), night);
  assert.equal(shiftAtReport({...records, report_at:night.start}), night);
  assert.equal(shiftAtReport({...records, report_at:'2026-11-29T05:59:59'}), night);
});

test('a later report pull selects the new shift even when its Transactions export is older', () => {
  const {shiftAtReport} = window.MMGShiftTrends;
  assert.equal(shiftAtReport({...records, report_at:day.start}), day);
  assert.equal(shiftAtReport({...records, report_at:day.end}), null);
  assert.equal(shiftAtReport({report_at:night.start, shifts:[]}), null);
});

test('counter workload counts a consumable issue once regardless of quantity', () => {
  const span = [{start:night.start, end:'2026-11-28T18:30:00'}];
  const bin = {issued:3, returned:2, consumable_issues:1, consumable_units:20,
    covered_intervals:span, consumable_covered_intervals:span};
  const {counterTransactions} = window.MMGShiftTrends;
  assert.equal(counterTransactions(bin), 6);
  assert.equal(counterTransactions({...bin, issued:0, returned:0, consumable_issues:0, consumable_units:0}), 0);
  assert.equal(counterTransactions({...bin, consumable_issues:null}), null);
  assert.equal(counterTransactions({...bin, consumable_covered_intervals:[]}), null);
  assert.equal(counterTransactions({...bin, consumable_covered_intervals:[{...span[0], end:'2026-11-28T18:20:00'}]}), null);
});

const offset = (clock, minutes) => new Date(Date.parse(clock+'Z')+minutes*60000).toISOString().slice(0,19);
function shiftBins(shift, measured=true) {
  return Array.from({length:24},(_,i)=>{
    const start=offset(shift.start,i*30), end=offset(start,30), spans=measured?[{start,end}]:[];
    return {start,end,covered_intervals:spans,consumable_covered_intervals:spans,
      issued:measured?0:null,returned:measured?0:null,consumable_issues:measured?0:null,consumable_units:measured?0:null};
  });
}
const {movementProfile,seriesGeometry,issueCoverageEnd,priorCoveredShift}=window.MMGShiftTrends;
const identity=n=>n;

test('Sunday combines observed asset issues, returns from earlier hires, and sales units without manufacturing receipts',()=>{
  const bins=shiftBins(day,false), cutoff='2026-11-29T07:41:00';
  const earlier={start:offset(day.start,-60),end:'2026-11-29T07:41:01'};
  for(let i=0;i<4;i++) bins[i].stock_evidence={issued:[4,9,12,1][i],consumable_units:[2,0,5,1][i]};
  bins[0].returned=4; bins[2].returned=2;
  const events=[{at:offset(day.start,10),returned:4},{at:offset(day.start,88),returned:2}];
  const profile=movementProfile({shifts:[{...day,bins,events}]},'Day',cutoff,cutoff,earlier,{rental_as_at:cutoff,sales_as_at:cutoff});
  assert.equal(profile.issued,26);assert.equal(profile.returned,6);assert.equal(profile.consumable_units,8);
  assert.equal(profile.consumable_issues,null);assert.equal(profile.counter,null);
  assert.equal(profile.bins[1].returned,0);assert.equal(profile.bins[4].returned,null);
  for(const field of ['issued','returned','consumable_units']) {
    const drawn=seriesGeometry(profile.bins,field,identity,identity);
    assert.deepEqual(Array.from(drawn.observedSegments,s=>s.length),[4]);
    assert.ok(drawn.points.every(p=>p.x<=Date.parse(cutoff+'Z')));
  }
  const unsupported=movementProfile({shifts:[{...day,bins,events}]},'Day',cutoff,cutoff);
  assert.equal(unsupported.bins[1].returned,null);
  assert.equal(seriesGeometry(unsupported.bins,'returned',identity,identity).observedSegments.length,0);
});

test('mixed half hour combines disjoint stock and ledger observations with overlap counted once',()=>{
  const bins=shiftBins(day,false), partEnd=offset(day.start,10),b=bins[0];
  b.issued=4;b.consumable_units=5;
  b.covered_intervals=b.consumable_covered_intervals=[{start:day.start,end:partEnd}];
  b.stock_evidence={issued:3,consumable_units:6};
  const events=[{at:offset(day.start,5),issued:2,consumable_units:3},
    {at:offset(day.start,15),issued:2,consumable_units:2}];
  const profile=movementProfile({shifts:[{...day,bins,events}]},'Day',day.end,day.end);
  assert.equal(profile.issued,5);assert.equal(profile.consumable_units,9);
});

test('measured lines reach the live partial bin and break at actual gaps',()=>{
  const bins=shiftBins(day);const b=bins[1],partialEnd=offset(b.start,9);
  bins.splice(2);
  b.covered_intervals=b.consumable_covered_intervals=[{start:b.start,end:partialEnd}];b.issued=3;
  const shift={...day,bins,events:[{at:offset(b.start,3),issued:3}]};
  const make=()=>seriesGeometry(movementProfile({shifts:[shift]},'Day',partialEnd,partialEnd).bins,'issued',identity,identity);
  assert.deepEqual(Array.from(make().segments,s=>s.length),[2]);
  b.covered_intervals=[{start:offset(b.start,2),end:partialEnd}];
  assert.deepEqual(Array.from(make().segments,s=>s.length),[1,1]);
});

test('previous-shift shortcut and issue cutoff use measured rental and sales coverage',()=>{
  const first={...day,day:'2026-11-28',start:offset(night.start,-720),end:night.start};
  first.bins=shiftBins(first);const second={...night,bins:shiftBins(night)};
  second.bins.at(-1).covered_intervals=[];second.bins.at(-1).consumable_covered_intervals=[];
  const data={as_at:offset(day.start,101),shifts:[{...day,bins:shiftBins(day,false)},second,first]};
  assert.equal(priorCoveredShift(data,day.start),first);
  assert.equal(issueCoverageEnd(data,false),'2026-11-29T05:29:59');
  assert.equal(issueCoverageEnd(data,true),'2026-11-29T05:29:59');
  assert.equal(priorCoveredShift(data,first.start),undefined);
});

test('movement curves interpolate every reading without reversing or overshooting between readings', () => {
  const {movementPath} = window.MMGShiftTrends;
  const points = [[5, 22], [23, 11], [50, 11], [52, 0], [88, 8], [99, 3]]
    .map(([x, y]) => ({x, y}));
  function commands(series) {
    return movementPath(series).match(/[MLC][^MLC]*/g).map(command => ({
      type: command[0],
      values: command.slice(1).trim().split(/[\s,]+/).map(Number),
    }));
  }
  assert.deepEqual(commands(points.slice(0, 1)), [{type: 'M', values: [5, 22]}]);
  assert.deepEqual(commands(points.slice(0, 2)).at(-1), {type: 'L', values: [23, 11]});

  const [start, ...segments] = commands(points);
  assert.deepEqual(start, {type: 'M', values: [5, 22]});
  assert.equal(segments.length, points.length - 1);
  for (const [i, segment] of segments.entries()) {
    const a = points[i], b = points[i + 1];
    const [cx1, cy1, cx2, cy2, x, y] = segment.values;
    assert.equal(segment.type, 'C');
    assert.deepEqual([x, y], [b.x, b.y]);
    assert.ok(a.x <= cx1 && cx1 <= cx2 && cx2 <= x, 'time must advance');
    const direction = Math.sign(y - a.y);
    let previous = a.y;
    for (let n = 1; n <= 50; n++) {
      const t = n / 50, u = 1 - t;
      const value = u**3 * a.y + 3*u**2*t * cy1 + 3*u*t**2 * cy2 + t**3 * y;
      assert.ok(Math.min(a.y, y) - 1e-8 <= value && value <= Math.max(a.y, y) + 1e-8);
      assert.ok(direction * (value - previous) >= -1e-8, 'no invented turning points');
      previous = value;
    }
  }
});

test('all Sunday traces use common half-hour positions across staggered stock and return timestamps', () => {
  const bins = shiftBins(day, false).slice(0, 4);
  const issued = [11, 11, 4, 0], returned = [4, 0, 2, 2], units = [22, 11, 6, 2];
  const rentalAsAt = offset(day.start, 100), salesAsAt = offset(day.start, 111);
  const returnWindow = {start: offset(day.start, -60), end: '2026-11-29T07:50:01'};
  const events = [];
  for (const [i, bin] of bins.entries()) {
    bin.stock_evidence = {issued: issued[i], consumable_units: units[i],
      last_consumable_units: offset(bin.start, i === 3 ? 10 : 22)};
    if (issued[i]) bin.stock_evidence.last_issued = offset(bin.start, 17);
    if (returned[i]) {
      bin.returned = returned[i];
      events.push({at: offset(bin.start, i === 3 ? 19 : 5), returned: returned[i]});
    }
  }
  const toMinutes = at => (at - Date.parse(day.start + 'Z')) / 60000;
  const profile = movementProfile({shifts: [{...day, bins, events}]}, 'Day',
    offset(day.start, 110), offset(day.start, 110), returnWindow,
    {rental_as_at: rentalAsAt, sales_as_at: salesAsAt});
  for (const [field, expected] of [['issued', issued], ['returned', returned], ['consumable_units', units]]) {
    const {points} = seriesGeometry(profile.bins, field, toMinutes, identity);
    assert.deepEqual(Array.from(points, point => point.x), [15, 45, 75, 95]);
    assert.deepEqual(Array.from(points, point => point.y), expected);
  }

  // Suppressing one unsupported sales half hour must split that trace, while
  // the gear returns still have a supported zero in that same half hour.
  const withGap = profile.bins.map((b, i) => i === 1 ? {...b, consumable_units: null} : b);
  const sales = seriesGeometry(withGap, 'consumable_units', toMinutes, identity);
  assert.deepEqual(Array.from(sales.observedSegments, segment => Array.from(segment, p => p.i)), [[2, 3]]);
  const gear = seriesGeometry(withGap, 'returned', toMinutes, identity);
  assert.deepEqual(Array.from(gear.observedSegments[0], p => p.i), [0, 1, 2, 3]);
});
