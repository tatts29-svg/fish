// Compare the already measured rental intervals. Stock snapshots identify covered
// schedules but supply no hire duration and therefore no average occupancy.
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
      slots.set(key,{label:r.label,year:r.year,date,register:r,live,snapshot:false,records:[]});
      if(name)registeredBySchedule.set(name,key);
      index(registeredPeriods,ident,key);
      index(registeredPeriods,periodKey(r.label),key);
    }
    // Older report packs still identify the running project and its real start.
    if(!current&&data.job?.schedule&&dated(activeStart)){
      const name=data.job.schedule;
      slots.set('current',{label:name,year:Number(activeStart.slice(0,4)),date:activeStart,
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
      if(kind==='snapshot')slot.snapshot=true;
      if(kind==='rental'&&!slot.live){
        slot.records.push(source);
        if(dated(source.start)){
          slot.year=Number(source.start.slice(0,4));
          if(!slot.register)slot.label=source.label||source.schedule;
        }
      }
    }
    // Sales records and stock pulls establish shutdown identity. Only archived
    // timed rental records below provide a value for the occupancy average.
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
      let note=stock.source+' · '+(dated(stock.as_at)?'Captured '+stamp(stock.as_at)+' AEST.':'Capture time unrecorded.');
      if(wholeFleet)note+=' '+stock.on+' distinct '+(stock.on===1?'asset listed':'assets listed')+' on hire.';
      lines.push(note);
    }
    return lines.join('\n');
  }

  function years(slots,owner='',variant='',unsupported=false){
    const wholeFleet=!owner&&!variant&&!unsupported;
    const grouped=new Map();
    for(const slot of slots){
      if(!grouped.has(slot.year))grouped.set(slot.year,[]);
      grouped.get(slot.year).push(slot);
    }
    if(!grouped.size)return [];
    const keys=[...grouped.keys()].sort((a,b)=>a-b),rows=[];
    for(let year=keys[0];year<=keys[keys.length-1];year++){
      const scheduled=grouped.get(year)||[],shuts=[];
      let count=0,total=0;
      for(const slot of scheduled){
        const evidence=text=>sourceDetail(slot.register,text,wholeFleet);
        if(slot.live){
          shuts.push({label:slot.label,date:slot.date,value:null,status:'In progress',detail:evidence('In progress. The finished shutdown average is pending.')});
          continue;
        }
        const found=slot.records.map(p=>({p,m:valueFor(p,owner,variant)})).filter(r=>r.m);
        const reference=found[0];
        // A duplicate import supplies one result. A conflicting window or reading cannot enter the comparison.
        const agrees=reference&&found.every(({p,m})=>p.start===reference.p.start&&p.end===reference.p.end&&
          m.average===reference.m.average&&m.peak===reference.m.peak);
        if(!unsupported && agrees){
          const {p,m}=reference;
          const detail='Rental interval '+stamp(p.start)+' to '+stamp(p.end)+' AEST'+(valid(m.peak)?' · Peak '+m.peak+' on hire':'');
          shuts.push({label:slot.label,value:m.average,date:p.start,detail:evidence(detail)});
          total+=m.average;count++;continue;
        }
        let detail='Timed rental issues and returns are unavailable for the full shutdown.';
        if(unsupported&&slot.records.length)detail='Exact variant selection required.';
        else if(reference)detail='Recorded comparison windows or readings conflict.';
        else if(slot.records.some(p=>p.quality==='recorded')){
          const missing=slot.records.some(p=>owner&&p.unassigned_owner>0||variant&&p.unassigned_variant>0);
          detail=missing?'Some timed hires lack an attributable owner or variant.':'No verified measurement for this selection.';
        }else if(slot.snapshot)detail='Stock snapshots are on file. '+detail;
        shuts.push({label:slot.label,date:slot.date,value:null,detail:evidence(detail)});
      }
      shuts.sort((a,b)=>a.date.localeCompare(b.date)||collator.compare(a.label,b.label));
      const expected=scheduled.length;
      const reason=unsupported?'Choose an exact variant.':expected===0?'No recorded shutdowns.':
        owner||variant?'No complete match for this selection.':'No complete timed rental records.';
      rows.push({year,count,expected,value:count?total/count:null,shutdowns:shuts,reason:count?'':reason});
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
        'Each shutdown contributes one time-weighted average of assets simultaneously on hire. Years follow the shutdown start date. Only complete, comparable timed rental records contribute.'+
          (owner.value||g?' Incomplete owner or variant assignments and unverified absences are excluded.':'');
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
