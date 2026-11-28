// Compare the already measured rental intervals. Stock snapshots identify covered
// schedules but supply no hire duration and therefore no average occupancy.
window.MMGToolingAnnual = (() => {
  const norm=s=>String(s||'').trim().toLowerCase().replace(/\s+/g,' ');
  const labels={'jun 2023':'jun-jul 2023','feb 2026':'feb-mar 2026','jul 2026':'july 2026'};
  const labelKey=s=>labels[norm(s)]||norm(s);
  const valid=n=>Number.isFinite(n)&&n>=0;
  const dated=s=>/^\d{4}-\d{2}-\d{2}/.test(s||'');
  const collator=new Intl.Collator('en-AU',{sensitivity:'base',numeric:true});

  function finished(data){
    const series=data.utilisation?.average_on_hire||{},records=series.previous||[];
    const snapshots=data.rental_snapshot_history?.periods||[], activeStart=series.current?.start?.slice(0,10);
    const schedules=new Map(), slots=new Map();
    for(const source of [...records,...snapshots]){
      const label=labelKey(source.label),schedule=norm(source.schedule);
      if(label&&schedule){
        if(!schedules.has(label))schedules.set(label,new Set());
        schedules.get(label).add(schedule);
      }
    }
    function include(source,kind){
      const label=labelKey(source.label);
      const date=source.start||source.first_as_at||source.first_observed;
      const candidates=schedules.get(label);
      const schedule=norm(source.schedule)||(candidates?.size===1?[...candidates][0]:'');
      const labelYear=/\b(20\d{2})\b/.exec(label)?.[1];
      const year=dated(date)?Number(date.slice(0,4)):Number(labelYear);
      if(!year||(!label&&!schedule)||(!schedule&&candidates?.size>1))return;
      if(schedule&&schedule===norm(data.job?.schedule) || activeStart&&dated(date)&&date.slice(0,10)>=activeStart)return;
      const key=schedule||label;
      if(!slots.has(key))slots.set(key,{label:source.label||source.schedule,year,date:date||'',snapshot:false,records:[]});
      const slot=slots.get(key);
      if(kind==='snapshot')slot.snapshot=true;
      if(kind==='rental'){
        slot.records.push(source);
        if(dated(source.start)){slot.year=Number(source.start.slice(0,4));slot.label=source.label||source.schedule;}
      }
    }
    // The sales register supplies only the identity and year of known shutdowns.
    // Its issued quantities and completion statuses do not enter this measure.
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

  function years(slots,owner='',variant='',unsupported=false){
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
        const found=slot.records.map(p=>({p,m:valueFor(p,owner,variant)})).filter(r=>r.m);
        const reference=found[0];
        // A duplicate import supplies one result. A conflicting window or reading cannot enter the comparison.
        const agrees=reference&&found.every(({p,m})=>p.start===reference.p.start&&p.end===reference.p.end&&
          m.average===reference.m.average&&m.peak===reference.m.peak);
        if(!unsupported && agrees){
          const {p,m}=reference,stamp=s=>s.slice(0,16).replace('T',' ');
          shuts.push({label:slot.label,value:m.average,date:p.start,detail:stamp(p.start)+' to '+stamp(p.end)+' AEST'+(valid(m.peak)?' · Peak '+m.peak+' on hire':'')});
          total+=m.average;count++;continue;
        }
        let detail='No complete timed rental ledger.';
        if(unsupported)detail='Exact variant selection required.';
        else if(reference)detail='Recorded comparison windows or readings conflict.';
        else if(slot.records.some(p=>p.quality==='recorded')){
          const missing=slot.records.some(p=>owner&&p.unassigned_owner>0||variant&&p.unassigned_variant>0);
          detail=missing?'Some timed hires lack an attributable owner or variant.':'No verified measurement for this selection.';
        }else if(slot.snapshot)detail='Stock snapshots only. Hire durations are unavailable.';
        shuts.push({label:slot.label,date:slot.date,value:null,detail});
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
      window.MMGAnnualUsage.render(chart,{title:'Average tools on hire per shutdown',scope,unit:'assets on hire',rows:years(slots,owner.value,variant.value,unsupported),note,detailsLabel:'Shutdowns, timed intervals and peaks'});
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
  return {mount,finished,years};
})();
