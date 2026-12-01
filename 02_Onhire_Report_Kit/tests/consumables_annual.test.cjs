const test = require('node:test');
const assert = require('node:assert/strict');
global.window={};
require('../consumables_catalogue.js');
const {annualRows}=window.MMGConsumablesCatalogue;

test('whole-shutdown observations have equal weight across different durations and store sizes',()=>{
  const observations=[
    {label:'Two days, 4 stock lines',duration:2,lines:4,year:2022,complete:true,value:13},
    {label:'Ten days, 40 stock lines',duration:10,lines:40,year:2022,complete:true,value:18},
    {label:'Partial pull',year:2022,complete:false,value:400},
    {label:'No product evidence',year:2023,complete:true,value:null},
    {label:'Recorded zero',year:2023,complete:true,value:0},
    {label:'Partial pull',year:2025,complete:false,value:0}
  ];
  const result=annualRows(observations,obs=>({value:obs.value}));
  assert.deepEqual(result.map(r=>[r.year,r.value,r.count,r.expected]),[
    [2022,15.5,2,3],[2023,0,1,2],[2024,null,0,0],[2025,null,0,1]
  ]);
  assert.deepEqual(result[0].shutdowns.map(r=>r.value),[13,18,null]);
  assert.deepEqual(result[1].shutdowns.map(r=>r.value),[null,0]);
  assert.equal(result[1].shutdowns[0].detail,'No comparable issue quantity for this selection');
  assert.equal(result[1].shutdowns[1].detail,'Complete Sales Stock export');
  assert.equal(result[3].shutdowns[0].detail,'Complete Sales Stock export unavailable');
  assert.equal(result[3].shutdowns[0].value,null);
});

test('register and archives count every named shutdown once, including an active noncontributor',()=>{
  const archive=[
    {id:'oct25',label:'October 2025',year:2025,complete:true,value:850},
    {id:'may25',label:'May 2025',year:2025,complete:true,value:1348},
    {id:'feb26',label:'Feb–Mar 2026',year:2026,complete:false},
    {id:'jul26',label:'July 2026',year:2026,complete:false},
  ];
  const nov21={id:35,period_id:'nov21',label:'Nov 2021',year:2021,status:'Ended'};
  const nov26={id:287,period_id:'nov26',label:'Nov–Dec 2026',schedule:'Current MMG',year:2026,status:'Active'};
  const data={job:{schedule:'Current MMG'},schedule_register:[
    nov26,nov21,nov21,{id:100,period_id:'may25',label:'May 2025',year:2025,status:'Completed'},
    {id:150,period_id:'feb26',label:'Feb 2026',year:2026,status:'Ended'},
    {id:200,period_id:'jul26',label:'July 2026',year:2026,status:'Ended'}]};
  const merged=window.MMGConsumablesCatalogue.schedulePeriods(archive,data,2026);
  const rows=annualRows(merged,(obs,i)=>({value:archive[i]?.value}));
  const year=y=>rows.find(r=>r.year===y);
  assert.equal(year(2021).expected,1);assert.equal(year(2021).value,null);
  assert.match(year(2021).shutdowns[0].detail,/Registered schedule/);
  assert.deepEqual([year(2025).expected,year(2025).count,year(2025).value],[2,2,1099]);
  assert.deepEqual([year(2026).expected,year(2026).count,year(2026).value],[3,0,null]);
  assert.deepEqual(year(2026).shutdowns.find(r=>r.label===nov26.label),{label:nov26.label,detail:'In progress',value:null});
  assert.equal(window.MMGConsumablesCatalogue.schedulePeriods(archive,data,null).filter(p=>p.active).length,0);
});

test('partial source quantities are scoped, dated, and never added across overlapping exports',()=>{
  const {missingSource}=window.MMGConsumablesCatalogue;
  const range={kind:'transactions',status:'partial',start:'2026-07-09',end:'2026-07-20',rows:[{unit:'',issued:2099}]};
  const stock={kind:'sales',status:'partial',as_at:'2026-07-17T22:08:00',rows:[{unit:'',issued:1842}]};
  const period={source:'SiteIQ SALES_STOCK',status:'partial'};
  const store=missingSource(period,[range,stock],'',true);
  assert.match(store,/Transaction records.*July? 2026.*2,099/);
  assert.match(store,/Partial Sales Stock snapshot \(17 July? 2026\).*1,842/);
  assert.doesNotMatch(store,/3,941/);
  assert.doesNotMatch(missingSource(period,[range,stock],'',false),/2,099|1,842/);
  const incomplete={...stock,rows:[...stock.rows,{unit:'',issued:null}]};
  assert.doesNotMatch(missingSource(period,[incomplete],'',true),/1,842/);
  const minMax={source:'MMG Min Max · Nov 2023 Daily',first_observed:'2023-11-02',last_observed:'2023-11-02',observed_gross:228};
  assert.match(missingSource(minMax,[],'',true),/2 Nov 2023.*228 recorded units drawn/);
  assert.doesNotMatch(missingSource(minMax,[],'',false),/228/);
});
