// Compare measured hire intervals and explicitly identified shutdown planning estimates.
window.MMGToolingAnnual = (() => {
  const norm=s=>String(s||'').trim().toLowerCase().replace(/\s+/g,' ');
  const labels={'jun 2023':'jun-jul 2023','feb 2026':'feb-mar 2026','jul 2026':'july 2026'};
  const labelKey=s=>labels[norm(s)]||norm(s);
  const valid=n=>Number.isFinite(n)&&n>=0;
  const dated=s=>/^\d{4}-\d{2}-\d{2}/.test(s||'');
  const stamp=s=>s.slice(0,16).replace('T',' ');
  const collator=new Intl.Collator('en-AU',{sensitivity:'base',numeric:true});

  const periodKey=s=>labelKey(s).replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,'');
  const isEnded=status=>['ended','closed','complete','completed','final'].includes(norm(status));
  function closed(data){
    // A final sales closeout is confirmed after the last operating shift.
    return data.job?.closed===true||isEnded(data.job?.status)||data.consumable_usage?.status==='final';
  }
  function currentSchedule(data){
    const project=norm(data.job?.schedule),registry=data.schedule_register||[];
    return registry.find(r=>project&&norm(r.schedule)===project)||registry.find(r=>norm(r.status)==='active');
  }
  function activeYear(data){
    const start=data.utilisation?.average_on_hire?.current?.start,record=currentSchedule(data);
    if(closed(data)||isEnded(record?.status))return null;
    if(dated(start))return Number(start.slice(0,4));
    return norm(record?.status)==='active'&&Number.isInteger(record.year)?record.year:null;
  }

  function finished(data){
    const series=data.utilisation?.average_on_hire||{},records=series.previous||[];
    const snapshots=data.rental_snapshot_history?.periods||[], activeStart=series.current?.start?.slice(0,10);
    const register=data.schedule_register||[],current=currentSchedule(data),slots=new Map();
    const registeredBySchedule=new Map(),registeredPeriods=new Map(),archivedNames=new Map();
    function index(map,key,value){
      if(!key)return;
      if(!map.has(key))map.set(key,new Set());
      map.get(key).add(value);
    }
    for(const r of register){
      const key='register:'+r.id,ident=periodKey(r.period_id),name=norm(r.schedule);
      const live=r===current&&!closed(data)&&!isEnded(r.status);
      const date=r===current&&dated(activeStart)?activeStart:'';
      slots.set(key,{label:r.label,year:r.year,date,register:r,live,current:r===current,snapshot:false,records:[]});
      if(name)registeredBySchedule.set(name,key);
      index(registeredPeriods,ident,key);
      index(registeredPeriods,periodKey(r.label),key);
    }
    // Older report packs still identify the running project and its real start.
    if(!current&&data.job?.schedule&&dated(activeStart)){
      const name=data.job.schedule;
      slots.set('current',{label:name,year:Number(activeStart.slice(0,4)),date:activeStart,current:true,
        live:!closed(data),snapshot:false,records:[]});
      registeredBySchedule.set(norm(name),'current');
    }
    for(const source of [...records,...snapshots]){
      const label=periodKey(source.label),name=norm(source.schedule);
      if(name)index(archivedNames,label,name);
    }
    function include(source,kind){
      const label=periodKey(source.label),name=norm(source.schedule),names=archivedNames.get(label);
      const identity=periodKey(source.period_id||(kind==='schedule'?source.id:''));
      const matches=registeredPeriods.get(identity||label);
      let key=registeredBySchedule.get(name);
      if(!key&&matches?.size===1&&(identity||!names||names.size===1)){
        key=[...matches][0];
      }
      const date=source.start||source.first_as_at||source.first_observed||'';
      if(!key){
        if(!name&&names?.size>1)return;
        const schedule=name||(names?.size===1?[...names][0]:'');
        const labelYear=/\b(20\d{2})\b/.exec(label)?.[1];
        const year=dated(date)?Number(date.slice(0,4)):Number(labelYear);
        if(!year||(!label&&!schedule))return;
        if(schedule&&schedule===norm(data.job?.schedule)||activeStart&&dated(date)&&date.slice(0,10)>=activeStart)return;
        key='archive:'+(schedule||identity||label);
        if(!slots.has(key))slots.set(key,{label:source.label||source.schedule,year,date,snapshot:false,records:[]});
      }
      const slot=slots.get(key);
      if(!slot.date&&dated(date))slot.date=date;
      if(kind==='snapshot'){
        slot.snapshot=true;
        slot.observations=(slot.observations||[]).concat(source.observations||[]);
      }
      if(kind==='schedule'&&source.status==='complete'&&dated(source.start)&&dated(source.end)){
        slot.operatingStart=source.start.slice(0,10);
        slot.operatingEnd=source.end.slice(0,10);
      }
      if(kind==='rental'&&!slot.live){
        slot.records.push(source);
        if(dated(source.start)){
          slot.year=Number(source.start.slice(0,4));
          if(!slot.register)slot.label=source.label||source.schedule;
        }
      }
    }
    // Sales periods define the operating dates. Timed rental records establish
    // the recorded averages. Snapshot observations are kept for planning.
    for(const source of data.consumable_usage?.history||[])include(source,'schedule');
    for(const source of snapshots)include(source,'snapshot');
    for(const source of records)include(source,'rental');
    return [...slots.values()];
  }
  function valueFor(p,owner,variant){
    if(p.quality!=='recorded'||p.excluded_rows>0||!dated(p.start)||!dated(p.end)||p.start>=p.end)return null;
    if(owner&&p.unassigned_owner!==0||variant&&p.unassigned_variant!==0)return null;
    const key=norm(owner);
    const type=variant?(key?'variant_owners':'variants'):(key?'owners':'total');
    const stats=variant&&key?p.variant_owners?.[variant]?.[key]:variant?p.variants?.[variant]:key?p.owners?.[key]:p.total;
    if(valid(stats?.average))return stats;
    // Existing archives without a verified full-ledger flag cannot establish absence.
    return !stats&&p.zero_supported?.[type]===true?{average:0,peak:0}:null;
  }

  function sourceDetail(register,measurement,wholeFleet){
    if(!register)return measurement;
    const lines=[['SiteIQ '+register.id,register.schedule,measurement].filter(Boolean).join(' · ')];
    const billing=register.billing,stock=register.stock_observation;
    if(billing?.reference&&dated(billing.start)&&dated(billing.end)){
      let note='Billing reference '+billing.reference+' · Charge period '+stamp(billing.start)+' to '+stamp(billing.end)+' AEST.';
      if(wholeFleet&&Number.isInteger(billing.item_codes)&&Number.isInteger(billing.variants)){
        note+=' '+billing.item_codes+' distinct SKU '+(billing.item_codes===1?'code':'codes')+' and '+
          billing.variants+' '+(billing.variants===1?'variant':'variants')+' on fixed-charge lines.';
      }
      lines.push(note);
    }
    if(stock?.source&&Number.isInteger(stock.on)){
      let note=stock.source+(dated(stock.as_at)?' · Captured '+stamp(stock.as_at)+' AEST':'');
      if(wholeFleet)note+=' · '+stock.on+' distinct '+(stock.on===1?'asset listed':'assets listed')+' on hire.';
      lines.push(note);
    }
    return lines.join('\n');
  }

  function measuredInterval(slot,owner,variant){
    const readings=slot.records.map(p=>({p,m:valueFor(p,owner,variant)})).filter(r=>r.m);
    const first=readings[0];
    if(!first)return null;
    const same=readings.every(({p,m})=>p.start===first.p.start&&p.end===first.p.end&&
      m.average===first.m.average&&m.peak===first.m.peak);
    return same?first:null;
  }

  // SiteIQ snapshot times are local to Queensland, even when no offset is written.
  const hour=3600000,day=24*hour;
  function instant(at){
    if(typeof at!=='string'||!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(at))return NaN;
    return Date.parse(/(?:Z|[+-]\d{2}:\d{2})$/i.test(at)?at:at+'+10:00');
  }
  function snapshotEstimate(slot){
    if(!slot.observations?.length||!slot.operatingStart||!slot.operatingEnd)return null;
    const instants=new Map(),days=new Map();
    const dayCount=(Date.parse(slot.operatingEnd)-Date.parse(slot.operatingStart))/day+1;
    for(const o of slot.observations){
      const time=instant(o.as_at);
      if(!Number.isFinite(time))continue;
      // Convert to AEST (+10), then shift the 06:00 operating-day boundary back six hours.
      const date=new Date(time+4*hour).toISOString().slice(0,10);
      if(date<slot.operatingStart||date>slot.operatingEnd)continue;
      if(o.agreement==='disagrees'){instants.set(time,null);continue;}
      if(!valid(o.on))continue;
      const on=o.on;
      const prior=instants.get(time);
      if(prior===undefined)instants.set(time,{date,on});
      else if(prior?.on!==on)instants.set(time,null);
    }
    let samples=0;
    for(const reading of instants.values()){
      if(!reading)continue;
      const group=days.get(reading.date)||{sum:0,count:0};
      group.sum+=reading.on;group.count++;days.set(reading.date,group);samples++;
    }
    if(days.size<2)return null;
    const average=[...days.values()].reduce((n,r)=>n+r.sum/r.count,0)/days.size;
    return {value:average,estimate:'observed-days',detail:'Planning average from stock snapshots · '+samples+' distinct readings across '+days.size+
      ' of '+dayCount+' operating days, '+slot.operatingStart+' to '+slot.operatingEnd+' AEST. Each observed day has equal weight. Operating days start at 06:00.'};
  }

  function referenceEstimate(slot,donors){
    const at=Date.parse(slot.operatingStart);
    if(!Number.isFinite(at))return null;
    const targetMonth=new Date(at).getUTCMonth();
    const nearest=donors.map(d=>{
      const date=Date.parse(d.date),months=Math.abs(new Date(date).getUTCMonth()-targetMonth);
      return {...d,season:Math.min(months,12-months),distance:Math.abs(date-at)};
    }).sort((a,b)=>a.season-b.season||a.distance-b.distance||a.id-b.id||collator.compare(a.label,b.label)).slice(0,2);
    if(nearest.length!==2)return null;
    const format=new Intl.NumberFormat('en-AU',{maximumFractionDigits:2});
    const sources=nearest.map(d=>d.label+' ('+format.format(d.value)+' on hire)').join(' and ');
    return {value:(nearest[0].value+nearest[1].value)/2,estimate:'reference',
      detail:'Seasonal planning average · '+sources+'. The two nearest operating-start months carry equal weight. For tied months, the closer shutdown date comes first.'};
  }

  function years(slots,owner='',variant='',unsupported=false){
    if(!slots.length)return [];
    const wholeFleet=!owner&&!variant&&!unsupported;
    const readings=new Map(),donors=[];
    for(const slot of slots){
      const read=unsupported||slot.current?null:measuredInterval(slot,owner,variant);
      readings.set(slot,read);
      if(read)donors.push({label:slot.label,date:read.p.start.slice(0,10),value:read.m.average,id:slot.register?.id??Infinity});
    }
    const rows=[];
    const firstYear=Math.min(...slots.map(s=>s.year)),lastYear=Math.max(...slots.map(s=>s.year));
    for(let year=firstYear;year<=lastYear;year++){
      const shuts=[];
      let measuredCount=0,estimatedCount=0,total=0;
      for(const slot of slots.filter(s=>s.year===year)){
        const record=readings.get(slot),shut={label:slot.label,date:slot.date,value:null};
        let detail;
        if(slot.live){
          shut.status='In progress';detail='In progress. The final comparison follows shutdown closeout.';
        }else if(record){
          const {p,m}=record;
          shut.date=p.start;shut.value=m.average;measuredCount++;total+=m.average;
          detail='Rental interval '+stamp(p.start)+' to '+stamp(p.end)+' AEST'+(valid(m.peak)?' · Peak '+m.peak+' on hire':'');
        }else{
          const eligible=wholeFleet&&!slot.current&&isEnded(slot.register?.status)&&slot.operatingStart&&
            !slot.records.some(r=>r.quality==='recorded');
          const estimate=eligible?(snapshotEstimate(slot)||referenceEstimate(slot,donors)):null;
          if(estimate){
            shut.value=estimate.value;shut.estimate=estimate.estimate;
            estimatedCount++;total+=estimate.value;detail=estimate.detail;
          }else if(unsupported){
            shut.status='Choose a variant';detail='Select an exact product variant to compare its hire history.';
          }else if(owner||variant){
            shut.status='Fleet view';detail='Select All owners and All variants for the whole-fleet comparison.';
          }else{
            shut.status='Source history';detail='View the shutdown’s recorded source history.';
          }
        }
        shut.detail=sourceDetail(slot.register,detail,wholeFleet);
        shuts.push(shut);
      }
      shuts.sort((a,b)=>a.date.localeCompare(b.date)||collator.compare(a.label,b.label));
      const count=measuredCount+estimatedCount;
      const reason=unsupported?'Choose an exact product variant.':owner||variant?'View the whole-fleet comparison.':'See shutdown source history.';
      rows.push({year,count,measuredCount,estimatedCount,expected:shuts.length,value:count?total/count:null,shutdowns:shuts,reason:count?'':reason});
    }
    return rows;
  }

  function mount(host,data,initialScope){
    if(!host || !window.MMGAnnualUsage?.render)return;
    const slots=finished(data);
    if(!slots.length)return;
    const yearInProgress=activeYear(data);
    const groups=data.utilisation.variants||[],ownerNames=Object.keys(data.utilisation.insights?.owners||{}).sort(collator.compare);
    host.hidden=false;
    host.innerHTML='<div class="tool-yearly-controls"><label>Fleet<select id="tool-yearly-owner"></select></label><label>Product variant<select id="tool-yearly-variant"></select></label></div><div id="tool-yearly-chart"></div>';
    if(data.rental_snapshot_history?.periods?.length){
      const button=document.createElement('button');
      button.type='button';button.className='lk catalogue-report-link tool-yearly-stock';button.textContent='Recorded stock snapshots';
      button.setAttribute('aria-controls','tool-stock-history');
      button.onclick=()=>{
        const target=document.querySelector('#tool-history-title');
        if(!target)return;
        target.tabIndex=-1;target.focus({preventScroll:true});target.scrollIntoView({block:'center',behavior:'instant'});
      };
      host.querySelector('.tool-yearly-controls').append(button);
    }
    const owner=host.querySelector('#tool-yearly-owner'),variant=host.querySelector('#tool-yearly-variant'),chart=host.querySelector('#tool-yearly-chart');
    owner.replaceChildren(new Option('All owners',''),...ownerNames.map(n=>new Option(n,n)));
    let catalogueScope={};
    function choose(preferred){
      const keys=catalogueScope.keys?new Set(catalogueScope.keys):null;
      const options=groups.filter(g=>(!keys||keys.has(g.history_key))&&(!owner.value||g.assets.some(a=>(a.owner||'Owner unrecorded')===owner.value)));
      options.sort((a,b)=>collator.compare(a.name,b.name)||collator.compare(a.variant,b.variant)||collator.compare(a.owner,b.owner));
      const limited=Boolean(keys);
      const allLabel=limited?'Choose an exact variant':'All variants';
      variant.replaceChildren(new Option(allLabel,''),...options.map(g=>new Option([g.name||'Unnamed tool',g.variant||g.owner].filter(Boolean).join(' · '),g.history_key)));
      variant.value=options.some(g=>g.history_key===preferred)?preferred:'';
    }
    function paint(){
      const g=groups.find(g=>g.history_key===variant.value);
      const unsupported=Boolean(catalogueScope.keys&&!g);
      const scope=[owner.value||'All owners',g?[g.name||'Unnamed tool',g.variant].filter(Boolean).join(' · '):catalogueScope.family||((catalogueScope.keys)?'Matching catalogue products':'Whole rental fleet')].join(' · ');
      const note=unsupported?'Past rental exports support exact product variants. Select one to compare its recorded hires.':
        'Each shutdown has equal weight. Timed rental issues and returns measure how many assets were out together. Earlier whole-fleet planning averages use stock snapshots or comparable shutdowns.';
      window.MMGAnnualUsage.render(chart,{title:'Average tools on hire per shutdown',scope,unit:'assets on hire',activeYear:yearInProgress,rows:years(slots,owner.value,variant.value,unsupported),note,detailsLabel:'Shutdowns, timed intervals and peaks'});
    }
    function sync(scope={}){
      catalogueScope=scope;
      owner.value=ownerNames.includes(scope.owner)?scope.owner:'';
      choose(scope.keys?.length===1?scope.keys[0]:'');paint();
    }
    owner.addEventListener('change',()=>{choose(variant.value);paint()});
    variant.addEventListener('change',paint);
    sync(initialScope);
    return {sync};
  }
  return {mount,finished,years,activeYear};
})();
