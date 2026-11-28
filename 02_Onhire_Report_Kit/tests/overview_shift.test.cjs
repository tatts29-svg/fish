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
