const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const js = fs.readFileSync(path.join(__dirname, '..', 'shift_trends.js'), 'utf8');
const window = {};
vm.runInNewContext(js.replace('window.MMGShiftTrends={', 'window.MMGShiftTrends={partialReadingLimits,movementSourceChanges,'), {window});
const {movementSourceChanges, partialReadingLimits} = window.MMGShiftTrends;
const series = [['issued','Gear issued'],['returned','Gear returned'],['consumable_units','Consumable units issued']];
const at = time => '2026-11-29T' + time;
function transactionBin(start,end) {
  const range = {start:at(start),end:at(end)};
  return {...range, covered:[range], consumableCovered:[range], coverage:'full', consumableCoverage:'full',
    issued:0, returned:19, consumable_units:0};
}
function stockBin(start,end) {
  return {start:at(start),end:at(end),covered:[],consumableCovered:[],issued:0,returned:2,consumable_units:2,
    issued_stock_as_at:at('07:40:00'),consumable_units_stock_as_at:at('07:51:00'),
    returnSubset:true,returnSubsetEnd:at('07:50:01')};
}
test('an adjacent overnight source change is distinct from a missing half hour',()=>{
  const before=transactionBin('04:30:00','05:00:00'), after=stockBin('05:00:00','05:30:00');
  const changes=movementSourceChanges([before,after],series);
  assert.equal(changes.length,1);
  assert.equal(changes[0].at,at('05:00:00'));
  assert.match(changes[0].text,/Rental Stock, returns on earlier hires, consumable units from Sales Stock/);
  assert.equal(movementSourceChanges([before,stockBin('05:30:00','06:00:00')],series).length,0);
  assert.equal(movementSourceChanges([before,{start:after.start,end:after.end},stockBin('05:30:00','06:00:00')],series).length,0);
  assert.equal(partialReadingLimits(before,series),null);
  assert.equal(partialReadingLimits(after,series),null);
});

test('each source reports its own last verified minute in the active half hour',()=>{
  const current=stockBin('07:30:00','08:00:00');
  const limits=partialReadingLimits(current,series);
  assert.deepEqual(Array.from(limits,r=>r.summary),[
    'Rental Stock through 07:40','Earlier hires through 07:50','Sales Stock through 07:51']);
  const ledger=transactionBin('07:30:00','08:00:00');
  ledger.covered=[{start:ledger.start,end:at('07:41:01')}];
  const mixed=partialReadingLimits(ledger,series);
  assert.equal(mixed[0].summary,'Transactions through 07:41');
  assert.equal(mixed[2].summary,'Transactions to interval end');
});
