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
  assert.deepEqual(result[0].shutdowns.map(r=>r.value),[13,18]);
  assert.deepEqual(result[1].shutdowns.map(r=>r.value),[0]);
});
