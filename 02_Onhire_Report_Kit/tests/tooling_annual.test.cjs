const {test} = require('node:test');
const assert = require('node:assert/strict');
global.window={};
require('../tooling_annual.js');
const {finished,years,activeYear}=window.MMGToolingAnnual;

function period(label,schedule,date,average,days=1){
  return {label,schedule,start:date+'T05:00',end:date.slice(0,8)+String(Number(date.slice(8))+days).padStart(2,'0')+'T05:00',
    quality:'recorded',excluded_rows:0,unassigned_owner:0,unassigned_variant:0,total:{average,peak:Math.ceil(average)}};
}
function report(previous,history=[],snapshots=[]){
  return {job:{schedule:'Current shut'},utilisation:{average_on_hire:{current:{start:'2026-10-01T06:00'},previous}},
    consumable_usage:{history},rental_snapshot_history:{periods:snapshots}};
}
test('in-progress year comes from the rental start and clears when the final shift has been closed',()=>{
  const data=report([]);
  data.utilisation.average_on_hire.current.end='2027-01-02T06:00';
  assert.equal(activeYear(data),2026);
  assert.equal(activeYear({...data,job:{status:'Closed'}}),null);
  assert.equal(activeYear({...data,job:{closed:true}}),null);
  assert.equal(activeYear({...data,consumable_usage:{status:'final'}}),null);
  assert.equal(activeYear({job:data.job}),null);
});
test('each covered shutdown has equal weight, duplicates count once, and the active job contributes no value',()=>{
  const p=period('Apr 2024','A','2024-04-01',2,1),q=period('Dec 2024','B','2024-12-01',6,10);
  const data=report([p,{...p},q,period('Active','Current shut','2026-10-01',99)]);
  const rows=years(finished(data));
  assert.equal(rows[0].value,4);assert.equal(rows[0].count,2);assert.equal(rows[0].expected,2);
  assert.match(rows[0].shutdowns[1].detail,/Peak 6/);
  assert.deepEqual([rows.at(-1).year,rows.at(-1).expected,rows.at(-1).count,rows.at(-1).value],[2026,1,0,null]);
});
test('unmeasured archives establish shutdown count only; snapshots and a partial timed ledger cannot make a bar',()=>{
  const data=report([{label:'Jun 2023',quality:'unavailable'},
    {...period('Feb 2026','New','2026-02-01',44),quality:'partial'}],[{label:'Jun-Jul 2023',start:'2023-06-01'}],
    [{label:'Jun-Jul 2023',schedule:'Jun project',first_as_at:'2023-06-11',highest_observed:{on:80}}]);
  const rows=years(finished(data));
  assert.deepEqual(rows.map(({year,expected,count,value})=>[year,expected,count,value]),[[2023,1,0,null],[2024,0,0,null],[2025,0,0,null],[2026,2,0,null]]);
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
test('register, sales, snapshots and timed rental aliases identify one shutdown, plus named coverage gaps',()=>{
  const archived=period('Archived job','  Different DISPLAY  Name  ','2025-10-01',7);
  const feb=period('Feb 2026','Historical rental name','2026-02-01',4);
  const jul=period('Export alias',' jULY   SCHEDULE ','2026-07-01',8);
  const data=report([archived,feb,jul,period('Current','Current shut','2026-10-01',100)],
    [{id:'feb-mar-2026',label:'Sales workbook title',start:'2026-02-01'}],
    [{label:'Feb-Mar 2026',schedule:'Historical rental name',first_as_at:'2026-02-03'}]);
  data.schedule_register=[
    {id:35,label:'Nov 2021',year:2021,period_id:'nov-2021',schedule:'Nov 2021 scheduled',status:'Ended'},
    {id:201,label:'Feb–Mar 2026',year:2026,period_id:'feb-mar-2026',schedule:'February scheduled',status:'Completed'},
    {id:221,label:'July 2026',year:2026,period_id:'july-2026',schedule:'July schedule',status:'Ended'},
    {id:287,label:'Nov–Dec 2026',year:2026,period_id:'nov-dec-2026',schedule:'Current shut',status:'Active'},
  ];
  const slots=finished(data),rows=years(slots);
  assert.equal(slots.length,5);
  assert.deepEqual(rows.filter(r=>r.expected).map(r=>[r.year,r.expected,r.count,r.value]),
    [[2021,1,0,null],[2025,1,1,7],[2026,3,2,6]]);
  assert.match(rows[0].shutdowns[0].detail,/SiteIQ 35.*recorded source history/);
  const live=rows.at(-1).shutdowns.find(r=>r.status==='In progress');
  assert.match(live.detail,/SiteIQ 287/);assert.equal(live.value,null);
  assert.deepEqual(years(slots,'MMG').map(r=>r.expected),rows.map(r=>r.expected));
  assert.equal(years(slots,'MMG').at(-1).shutdowns.filter(r=>r.status==='In progress').length,1);
  assert.equal(activeYear(data),2026);
  assert.equal(activeYear({...data,utilisation:{}}),2026);
  data.schedule_register.at(-1).status='Ended';assert.equal(activeYear(data),null);
  assert.ok(years(finished(data)).at(-1).shutdowns.every(r=>r.status!=='In progress'));
});
test('billing references and an undated stock list supplement the source table without changing any usage',()=>{
  const p=period('Apr 2024','A','2024-04-01',4);
  p.owners={mmg:{average:2,peak:3}};
  p.variants={'v:drill':{average:1,peak:2}};
  const data=report([p]);
  data.schedule_register=[
    {id:39,year:2022,label:'Oct 2022',period_id:'oct-2022',schedule:'B',status:'Completed'},
    {id:146,year:2024,label:'Apr 2024',period_id:'apr-2024',schedule:'A',status:'Ended'}
  ];
  const before=finished(data);
  const billing={reference:'EXAMPLE/3',start:'2024-04-01T05:00',end:'2024-04-10T04:59',item_codes:432,variants:87};
  data.schedule_register=data.schedule_register.map(r=>({...r,billing}));
  data.schedule_register[0].stock_observation={source:'October workbook, On-Hire Data',on:68,variants:48,as_at:null};
  const after=finished(data);
  function readings(rows){return rows.map(r=>[r.year,r.expected,r.count,r.value,r.shutdowns.map(s=>s.value)]);}
  for(const scope of [[],['MMG'],['','v:drill'],['','',true]]){
    const rows=years(after,...scope);
    assert.deepEqual(readings(rows),readings(years(before,...scope)));
    const prior=rows[0].shutdowns[0],measured=rows.find(r=>r.year===2024).shutdowns[0];
    assert.match(measured.detail,/Billing reference EXAMPLE\/3 · Charge period 2024-04-01 05:00 to 2024-04-10 04:59 AEST/);
    assert.equal(prior.value,null);assert.doesNotMatch(prior.detail,/unavailable|missing/i);
    assert.match(prior.detail,/October workbook, On-Hire Data/);
    assert.doesNotMatch(prior.detail,/Capture time/);
    if(!scope.length){
      assert.match(measured.detail,/Peak 4 on hire/);assert.match(measured.detail,/432 distinct SKU codes and 87 variants on fixed-charge lines/);
      assert.match(prior.detail,/68 distinct assets listed on hire/);
    }else{
      assert.doesNotMatch(measured.detail,/432|87 variants/);
      assert.doesNotMatch(prior.detail,/68 distinct assets/);
    }
  }
});

test('whole-fleet planning uses seasonal donors and never feeds a planning value back into the reference set',()=>{
  const autumn=period('Autumn','A','2024-04-01',8),winter=period('Winter','B','2024-06-01',20);
  const december=period('December','C','2024-12-01',14),january=period('January','D','2025-01-01',28);
  for (const p of [autumn,winter,december,january])p.owners={mmg:{average:1,peak:1}};
  const july={id:'jul-2022',label:'Jul 2022',status:'complete',start:'2022-07-01',end:'2022-07-08'};
  const november={id:'nov-2022',label:'Nov 2022',status:'complete',start:'2022-11-01',end:'2022-11-08'};
  const data=report([autumn,winter,december,january],[july,november]);
  data.schedule_register=[july,november].map((s,i)=>({id:i+1,year:2022,label:s.label,schedule:s.label,period_id:s.id,status:'Ended'}));
  let model=years(finished(data))[0];
  assert.deepEqual([model.count,model.estimatedCount,model.measuredCount],[2,2,0]);
  assert.equal(model.shutdowns[0].value,14);
  assert.equal(model.shutdowns[1].value,21); // Nov is nearest to Dec, then Jan across the year boundary.
  assert.equal(model.shutdowns[1].estimate,'reference');
  assert.match(model.shutdowns[1].detail,/December.*January/);
  assert.doesNotMatch(model.shutdowns[1].detail,/peak|estimated|missing|unavailable/i);
  assert.equal(years(finished(data),'MMG')[0].count,0);
  assert.equal(years(finished(data),'','v:test')[0].count,0);
  data.utilisation.average_on_hire.previous.push(period(july.label,july.label,july.start,3));
  model=years(finished(data))[0];
  assert.equal(model.count,2);
  assert.equal(model.measuredCount,1);assert.equal(model.estimatedCount,1);
  assert.equal(model.shutdowns[0].value,3);assert.equal(model.shutdowns[0].estimate,undefined);
  assert.deepEqual(model.shutdowns.map(s=>s.label),[july.label,november.label]);
});
test('observed-day planning respects the operating window, 06:00 boundary and distinct comparable readings',()=>{
  const window={id:'jun-2023',label:'Jun 2023',status:'complete',start:'2023-06-28',end:'2023-06-30'};
  const observation=(as_at,on)=>({as_at,on});
  const group={label:window.label,schedule:'June shutdown',observations:[
    observation('2023-06-28T05:55:00',90), // setup
    observation('2023-06-28T06:00:00',0),observation('2023-06-28T06:00:00+10:00',0),
    observation('2023-06-29T05:59:00',12),
    observation('2023-06-29T06:00:00',18),observation('2023-06-29T07:00:00',24),observation('2023-06-29T08:00:00',30),
    observation('2023-06-30T07:00:00',5),observation('2023-06-30T07:00:00',6),
    {as_at:'2023-06-30T09:00:00',on:3,agreement:'disagrees'},observation('2023-07-01T06:00:00',200) // packup
  ]};
  const data=report([], [window], [group]);
  data.schedule_register=[{id:78,label:window.label,period_id:window.id,schedule:group.schedule,year:2023,status:'Ended'}];
  let model=years(finished(data))[0],reading=model.shutdowns[0];
  assert.equal(model.estimatedCount,1);assert.equal(model.measuredCount,0);
  assert.equal(reading.value,15); // average of day means 6 and 24.
  assert.equal(reading.estimate,'observed-days');assert.match(reading.detail,/5 distinct readings across 2 of 3 operating days/);
  assert.doesNotMatch(reading.detail,/peak|estimated|missing/i);
  assert.equal(years(finished(data),'MMG')[0].count,0);
  group.observations=[observation('2023-06-29T06:00:00',18)];
  assert.equal(years(finished(data))[0].shutdowns[0].value,null);
});
