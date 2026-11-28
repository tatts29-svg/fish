const {test} = require('node:test');
const assert = require('node:assert/strict');
global.window={};
require('../tooling_annual.js');
const {finished,years}=window.MMGToolingAnnual;

function period(label,schedule,date,average,days=1){
  return {label,schedule,start:date+'T05:00',end:date.slice(0,8)+String(Number(date.slice(8))+days).padStart(2,'0')+'T05:00',
    quality:'recorded',excluded_rows:0,unassigned_owner:0,unassigned_variant:0,total:{average,peak:Math.ceil(average)}};
}
function report(previous,history=[],snapshots=[]){
  return {job:{schedule:'Current shut'},utilisation:{average_on_hire:{current:{start:'2026-10-01T06:00'},previous}},
    consumable_usage:{history},rental_snapshot_history:{periods:snapshots}};
}
test('each covered shutdown has equal weight, duplicates count once, and the active job is excluded',()=>{
  const p=period('Apr 2024','A','2024-04-01',2,1),q=period('Dec 2024','B','2024-12-01',6,10);
  const data=report([p,{...p},q,period('Active','Current shut','2026-10-01',99)]);
  const rows=years(finished(data));
  assert.equal(rows.length,1);assert.equal(rows[0].value,4);assert.equal(rows[0].count,2);assert.equal(rows[0].expected,2);
  assert.match(rows[0].shutdowns[1].detail,/Peak 6/);
});
test('unmeasured archives establish shutdown count only; snapshots and a partial timed ledger cannot make a bar',()=>{
  const data=report([{label:'Jun 2023',quality:'unavailable'},
    {...period('Feb 2026','New','2026-02-01',44),quality:'partial'}],[{label:'Jun-Jul 2023',start:'2023-06-01'}],
    [{label:'Jun-Jul 2023',schedule:'Jun project',first_as_at:'2023-06-11',highest_observed:{on:80}}]);
  const rows=years(finished(data));
  assert.deepEqual(rows.map(({year,expected,count,value})=>[year,expected,count,value]),[[2023,1,0,null],[2024,0,0,null],[2025,0,0,null],[2026,1,0,null]]);
});
test('scope requires complete attribution and an exact product key; known zero survives and absence needs proof',()=>{
  const p=period('Apr 2024','A','2024-04-01',2);p.owners={mmg:{average:0,peak:0}};
  p.variants={'v:ABC':{average:0.8,peak:1}};p.variant_owners={'v:ABC':{mmg:{average:0.5,peak:1}}};
  const q={...period('Dec 2024','B','2024-12-01',4),unassigned_owner:2,unassigned_variant:2,owners:{mmg:{average:3,peak:4}}};
  const slots=finished(report([p,q]));
  assert.deepEqual([years(slots,'MMG')[0].count,years(slots,'MMG')[0].value],[1,0]);
  assert.equal(years(slots,'MMG','v:ABC')[0].value,.5);
  assert.equal(years(slots,'','v:OTHER')[0].value,null);
  p.zero_supported={variants:true};assert.equal(years(slots,'','v:OTHER')[0].value,0);
  assert.equal(years(slots,'','',true)[0].value,null);
});
test('separate jobs with the same public month label remain distinct; conflicting windows stay unmeasured',()=>{
  const a=period('May 2025','Plant A','2025-05-01',3),b=period('May 2025','Plant B','2025-05-10',5);
  let row=years(finished(report([a,b],[{label:'May 2025',start:'2025-05-01'}])))[0];
  assert.equal(row.expected,2);assert.equal(row.value,4);
  row=years(finished(report([a,{...a,end:'2025-05-03T05:00',total:{average:5,peak:6}}])))[0];
  assert.equal(row.expected,1);assert.equal(row.value,null);
});
