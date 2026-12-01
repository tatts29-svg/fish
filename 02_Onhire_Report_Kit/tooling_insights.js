/* MMG staff tooling. Register figures use unique assets; interval measures use timed hires. */
(() => {
  'use strict';
  const nfmt=new Intl.NumberFormat('en-AU');
  const dfmt=new Intl.DateTimeFormat('en-AU',{day:'numeric',month:'short',timeZone:'UTC'});
  const valid=n=>Number.isFinite(n) && n>=0;
  const num=n=>valid(n)?nfmt.format(n):'—';
  const average=n=>valid(n)?(n>0 && n<.01?'<0.01':n.toLocaleString('en-AU',{maximumFractionDigits:n<1?2:1})):'—';
  const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const time=value=>value?String(value).replace('T',' ').slice(0,16):'';
  const date=value=>{const instant=Date.parse(String(value||'').slice(0,10)+'T12:00:00Z');return Number.isFinite(instant)?dfmt.format(instant):'—';};
  const span=p=>p?.start && p?.end?time(p.start)+' – '+time(p.end)+' AEST':'Interval unavailable';
  const pct=(used,fleet)=>valid(used)&&valid(fleet)&&fleet>0&&used<=fleet?100*used/fleet:null;
  const share=p=>valid(p)?new Intl.NumberFormat('en-AU',{maximumFractionDigits:1}).format(p)+'%':'—';
  const blank={average:0,peak:0,issues:0,used:0};
  const headings={on:'Out now',used:'Used during period',fleet:'Registered',available:'Available'};
  const detailLabels={on:'on hire',used:'with recorded use',fleet:'registered',available:'available'};
  const getCount=(record,owner)=>owner?record?.owners?.[owner]:record?.total;
  function periodScope(p,owner,variant,zeroSupported){
    if(!p || p.quality==='unavailable')return null;
    const key=owner.toLowerCase(),dict=variant?(owner?'variant_owners':'variants'):(owner?'owners':'total');
    const record=variant&&owner?p.variant_owners?.[variant]?.[key]:variant?p.variants?.[variant]:owner?p.owners?.[key]:p.total;
    return record || (zeroSupported?.[dict] ? blank : null);
  }
  function tube(value){
    if(!valid(value))return '<span class="ti-tube ti-unknown" aria-hidden="true"></span>';
    return '<span class="ti-tube" aria-hidden="true"><i class="ti-liquid" style="width:'+value.toFixed(4)+'%"></i></span>';
  }
  function mount(host,model,radio,inspectAssets,isStatic=false,annualComparison=false){
    const source=model?.insights;
    if(!host || !source?.owners || !source?.variants || !Array.isArray(model.variants))return false;
    const owners=Object.keys(source.owners).filter(Boolean).sort((a,b)=>a.localeCompare(b));
    if(!owners.length)return false;
    const byVariant=new Map(model.variants.map(g=>[g.history_key,g]));
    const interval=source.interval || {}, histories=(model.average_on_hire?.previous||[]).filter(Boolean);
    const past=histories.slice().sort((a,b)=>(b.start||'').localeCompare(a.start||''));
    const state={owner:'',variant:'',query:'',rank:'on',limit:8,day:null,prior:String(Math.max(0,past.findIndex(p=>p.quality!=='unavailable')))};
    const get=s=>host.querySelector(s);
    const currentAsset=()=>state.variant?getCount(source.variants[state.variant],state.owner):getCount(source,state.owner);
    const selectedName=()=>state.variant?(byVariant.get(state.variant)?.name||byVariant.get(state.variant)?.variant||'Product variant'):(state.owner?state.owner+' fleet':'All rental assets');
    const scopeLabel=()=>selectedName()+(state.owner && state.variant?' · '+state.owner:'');
    host.hidden=false;host.classList.toggle('ti-static',isStatic);
    host.innerHTML='<div class="ti-head"><div><h3>MMG and Coates fleets</h3><p class="ti-note">Unique rental assets at the '+esc(time(source.as_at||model.asat))+' AEST stock pull. Select a fleet to explore its variants.</p></div></div>'+
      '<div class="ti-owners"></div><p class="ti-fleet-foot"></p>'+
      '<div class="ti-panels"><article class="ti-panel ti-mix" aria-labelledby="ti-mix-title"><h3 id="ti-mix-title">Product variant mix</h3>'+
      '<div class="ti-filters"><label>Fleet<select id="ti-owner"></select></label><label>Rank variants by<select id="ti-rank"></select></label>'+
      '<label class="ti-search">Find a variant<input type="search" id="ti-search" placeholder="Tool name or product code" autocomplete="off"></label></div>'+
      '<p class="ti-note" id="ti-mix-meta"></p><div id="ti-variants"></div><div class="ti-listfoot"><span id="ti-list-count"></span><button id="ti-more" type="button">Show more</button></div></article>'+
      '<article class="ti-panel ti-demand" aria-labelledby="ti-demand-title"><div class="ti-charthead"><div><h3 id="ti-demand-title">Hire demand over time</h3><p class="ti-context" id="ti-scope"></p></div>'+
      '<button type="button" class="ti-motion" id="ti-motion"></button></div><div class="ti-actions"><button type="button" id="ti-back">Back to variants</button><button type="button" id="ti-clear">Clear variant</button><button type="button" id="ti-assets">View individual assets</button></div>'+
      '<div class="ti-kpis" id="ti-kpis"></div><p class="ti-note" id="ti-window"></p><div id="ti-plot-section"><div class="ti-legend"><span><i class="ti-symbol ti-mean"></i>Average on hire</span><span><i class="ti-symbol ti-peaks"></i>Peak on hire</span></div>'+
      '<svg id="ti-trend" role="img" aria-labelledby="ti-trend-svg-title"></svg><div class="ti-read" id="ti-selected-day"></div><label class="ti-scrub">Explore operating day<input id="ti-day" type="range" min="0" step="1"></label></div>'+
      '<p class="ti-note" id="ti-availability"></p><section id="ti-history"><div class="ti-history-head"><h4>Previous shutdown</h4><label><span>Compare with</span><select id="ti-previous"></select></label></div><div id="ti-comparison"></div></section></article></div>';
    const ownerSelect=get('#ti-owner'), rankSelect=get('#ti-rank'), daySlider=get('#ti-day'), plot=get('#ti-trend');
    const ownerLabel = key=>key || 'Owner unrecorded';
    ownerSelect.replaceChildren(new Option('All owners',''),...owners.map(k=>new Option(ownerLabel(k),k)));
    rankSelect.replaceChildren(...Object.entries(headings).filter(([k])=>k!=='used' || model.period).map(([k,l])=>new Option(l,k)));
    const sourceRecords=Object.entries(source.variants).filter(([key])=>byVariant.has(key));
    get('.ti-owners').innerHTML=owners.map(owner=>{
      const record=source.owners[owner],use=pct(record.on,record.fleet);
      return '<button type="button" class="ti-owner" data-ti-owner="'+esc(owner)+'" aria-pressed="false"><span class="ti-owner-title"><strong>'+esc(ownerLabel(owner))+'</strong>'+
        '<span>'+num(record.fleet)+' registered</span></span><span class="ti-owner-values">'+['on','available','other'].map(k=>'<span><small>'+({on:'Out now',available:'Available',other:'Other status'}[k])+'</small><b>'+num(record[k])+'</b></span>').join('')+'</span>'+
        tube(use)+'<span class="ti-owner-share">'+share(use)+' on hire</span></button>';
    }).join('');
    if(annualComparison&&!isStatic){
      get('.ti-owners').hidden=true;
      get('.ti-head h3').textContent='Current variant demand';
      get('.ti-head p').textContent='Select a product variant to inspect its hire activity.';
    }else if(annualComparison){
      get('.ti-head p').textContent='Registered assets and current hires at the '+time(source.as_at||model.asat)+' AEST stock pull.';
    }
    const footer=get('.ti-fleet-foot');
    const all=source.total || {}, notes=[];
    if((!annualComparison||isStatic)&&valid(all.fleet))notes.push('All owners · '+num(all.fleet)+' registered assets'+(valid(all.on)?', '+num(all.on)+' on hire':'')+'.');
    if(valid(all.used) && model.period)notes.push(num(all.used)+' distinct assets had hire evidence · '+span(model.period)+'.');
    if(valid(radio?.on) && valid(radio?.fleet))notes.push('Radio equipment · '+num(radio.on)+' on hire from '+num(radio.fleet)+' registered.');
    footer.textContent=notes.join(' ');footer.hidden=!notes.length;
    const previousSelect=get('#ti-previous');
    if(annualComparison)get('#ti-history').remove();
    else{
      previousSelect.replaceChildren(...past.map((p,i)=>new Option(p.label||'Previous shutdown',String(i))));
      previousSelect.value=state.prior;
    }
    const motion=get('#ti-motion');
    function paintMotion(){
      const paused=host.classList.contains('ti-paused'),label=paused?'Play chart animation':'Pause chart animation';
      motion.setAttribute('aria-label',label);motion.title=label;
      motion.innerHTML='<svg viewBox="0 0 16 16" aria-hidden="true" fill="currentColor">'+(paused?'<path d="M4 2v12l9-6z"/>':'<path d="M3 3h3.5v10H3zM9.5 3H13v10H9.5z"/>')+'</svg>';
    }
    paintMotion();motion.onclick=()=>{host.classList.toggle('ti-paused');paintMotion();};
    function setOwner(owner){
      state.owner=owner;state.variant='';state.day=null;state.limit=8;ownerSelect.value=owner;
      for(const b of host.querySelectorAll('[data-ti-owner]'))b.setAttribute('aria-pressed',String(owner===b.dataset.tiOwner));
      renderMix();renderDemand();
    }
    function focusSection(target){
      const top=document.querySelector('.top'), sticky=top && getComputedStyle(top).position==='sticky'?top.getBoundingClientRect().height:0;
      target.tabIndex=-1;target.focus({preventScroll:true});
      window.scrollTo({top:Math.max(0,window.scrollY+target.getBoundingClientRect().top-sticky-16),behavior:'instant'});
    }
    function selectVariant(key){
      state.variant=state.variant===key?'':key;state.day=null;renderMix();renderDemand();
      // Keep focus on the same variant when the ranked list redraws.
      const active=Array.from(get('#ti-variants').querySelectorAll('[data-ti-variant]')).find(b=>b.dataset.tiVariant===key);
      if(state.variant && window.matchMedia('(max-width:860px)').matches)focusSection(get('#ti-demand-title'));
      else active?.focus({preventScroll:true});
    }
    function renderMix(){
      const key=state.rank, words=state.query.toLowerCase().trim().split(/\s+/).filter(Boolean);
      const rows=sourceRecords.map(([id,row])=>({id,meta:byVariant.get(id),data:getCount(row,state.owner)})).filter(r=>r.data &&
        words.every(w=>[r.meta.name,r.meta.variant,...(r.meta.aliases || [])].join(' ').toLowerCase().includes(w)));
      rows.sort((a,b)=>(valid(b.data[key])?b.data[key]:-1)-(valid(a.data[key])?a.data[key]:-1) || (a.meta.name||'').localeCompare(b.meta.name||'') || a.id.localeCompare(b.id));
      const visible=rows.slice(0,state.limit);
      get('#ti-mix-meta').textContent='Ranked by assets '+detailLabels[key]+(key==='used'&&model.period?' · '+span(model.period):' at the stock pull')+'. Uncoded tools are grouped by description and owner.';
      const cell=(metric,value)=>'<td'+(valid(value)?' data-ti-metric="'+metric+'"':'')+'>'+num(value)+'</td>';
      const comparison=key==='fleet'?'on':'fleet';
      get('#ti-variants').innerHTML=visible.length?'<table class="ti-table"><thead><tr><th scope="col">Variant</th><th scope="col">'+headings[key]+'</th><th scope="col">'+(key==='fleet'?'Out now':'Fleet')+'</th></tr></thead><tbody>'+
        visible.map(({id,meta,data})=>'<tr><td><button type="button" data-ti-variant="'+esc(id)+'" aria-pressed="'+String(state.variant===id)+'"><b>'+esc(meta.name||meta.variant||'Unnamed tool')+'</b>'+
          '<small>'+esc([meta.variant||'Description group',state.owner||meta.owner||'Owner unrecorded'].join(' · '))+'</small></button></td>'+
          cell(key,data[key])+cell(comparison,data[comparison])+'</tr>').join('')+'</tbody></table>':'<p class="ti-empty">No variants match this search.</p>';
      get('#ti-list-count').textContent=visible.length+' of '+rows.length+' matching variants';
      get('#ti-more').hidden=visible.length>=rows.length;
      get('#ti-more').textContent='Show '+Math.min(12,rows.length-visible.length)+' more';
      if(isStatic)get('#ti-more').hidden=true;
    }
    let chartDays=[], chartMeasures=[], coordinates=null, plotBounds=[];
    const days=Array.isArray(interval.days)?interval.days:[];
    const zero=interval.zero_supported || {};
    const timedScope=p=>periodScope(p,state.owner,state.variant,zero);
    function renderHistory(){
      get('#ti-history').hidden=!past.length;
      if(!past.length)return;
      const prior=past[Number(state.prior)];if(!prior)return;
      const stats=periodScope(prior,state.owner,state.variant,null);
      const intervalText=span(prior);
      const comparable=valid(stats?.average) && valid(stats?.peak);
      const note=prior.reason || (comparable?'':prior.quality==='unavailable'?'Timed hire evidence is unavailable.':'This shutdown has no verified match for this owner or variant.');
      get('#ti-comparison').innerHTML=(comparable?'<div class="ti-history-values"><span><b data-ti-metric="on">'+esc(average(stats.average))+'</b> average on hire</span><span><b data-ti-metric="peak">'+num(stats.peak)+'</b> peak on hire</span></div>':'')+
        '<p class="ti-note">'+esc(intervalText)+(note?' · '+esc(note):'')+'</p>';
    }
    function renderDemand(){
      const record=currentAsset(), current=model.average_on_hire?.current;
      const timed=periodScope(current,state.owner,state.variant,current?.quality==='unavailable'?null:zero);
      get('#ti-scope').textContent=scopeLabel();
      get('#ti-clear').hidden=!state.variant || isStatic;get('#ti-assets').hidden=!record || !inspectAssets || isStatic;
      const kpis=[['On hire now',num(record?.on),'current'],['Average on hire',average(timed?.average),'avg'],['Peak on hire',num(timed?.peak),'peak']];
      get('#ti-kpis').innerHTML=kpis.map(([label,value,cl])=>'<div class="ti-kpi ti-'+cl+'"><span>'+label+'</span><strong>'+esc(value)+'</strong></div>').join('');
      get('#ti-window').textContent=(interval.start&&interval.end?'Timed hires · '+span(interval):'Timed hire interval unavailable')+'. Averages are weighted by time. Each peak is the highest simultaneous count.';
      chartDays=days;chartMeasures=days.map(timedScope);
      const supported=days.length && interval.quality!=='unavailable' && chartMeasures.some(m=>valid(m?.average)||valid(m?.peak));
      get('#ti-plot-section').hidden=!supported;
      motion.hidden=!supported || isStatic;
      let note=interval.reason||'';
      if(!supported && !note)note='Daily timed hire evidence is unavailable for this selection.';
      else if(supported && days.some(d=>valid(d.hours)&&d.hours<23.999))note+=(note?' ':'')+'The first or last operating day covers the recorded hours shown.';
      get('#ti-availability').textContent=note;get('#ti-availability').hidden=!note;
      if(supported){
        if(state.day==null || state.day>=days.length)state.day=days.length-1;
        daySlider.max=String(days.length-1);draw();selectDay(state.day);
      }
      if(!annualComparison)renderHistory();
    }
    function draw(){
      if(!chartDays.length || get('#ti-plot-section').hidden)return;
      const box=plot.getBoundingClientRect(),w=Math.round(box.width)||600,h=Math.round(box.height)||185,font=parseFloat(getComputedStyle(document.documentElement).fontSize)||16;
      const l=font*2, r=w-font*.52, top=14,bottom=h-font*1.6;
      const t=chartDays.map(d=>Date.parse(String(d.day).slice(0,10)+'T00:00:00Z')),first=t[0],last=t.at(-1);
      if(!t.every(Number.isFinite) || first>last)return;
      const dataMax=Math.max(0,...chartMeasures.flatMap(v=>[v?.average,v?.peak].filter(valid)));
      const rough=Math.max(1,dataMax/4),base=10**Math.floor(Math.log10(rough)),step=[1,2,5,10].map(n=>n*base).find(n=>n>=rough),cap=step*4;
      const x=i=>last===first?(l+r)/2:l+(t[i]-first)/(last-first)*(r-l), y=n=>bottom-n/cap*(bottom-top);
      coordinates=chartDays.map((_,i)=>x(i));
      const txt=(xx,yy,value,anchor='middle')=>'<text x="'+xx+'" y="'+yy+'" text-anchor="'+anchor+'" font-size="'+font*.67+'">'+esc(value)+'</text>';
      let svg='<title id="ti-trend-svg-title">Average and peak assets on hire by operating day · '+esc(scopeLabel())+'</title>';
      for(let i=0;i<=4;i++){const v=i*step;svg+='<path class="ti-gridline" d="M'+l+' '+y(v)+'H'+r+'"/>'+txt(l-5,y(v)+3,num(v),'end');}
      const ticks=Math.max(1,Math.ceil(chartDays.length/(w<480?4:7)));
      chartDays.forEach((d,i)=>{if(i%ticks===0||i===chartDays.length-1)svg+=txt(x(i),h-3,date(d.day),i===0&&chartDays.length>1?'start':i===chartDays.length-1&&i>0?'end':'middle');});
      for(const [field,cls] of [['average','ti-mean'],['peak','ti-peaks']]){
        let path='',lastIndex=-1,points='';
        chartMeasures.forEach((m,i)=>{if(!valid(m?.[field])){lastIndex=-1;return;}
          const cx=x(i),cy=y(m[field]);path+=(lastIndex!==-1 && t[i]-t[lastIndex] <=86400000?'L':'M')+cx.toFixed(2)+' '+cy.toFixed(2);
          points+=field==='peak'?'<rect class="ti-point '+cls+'" x="'+(cx-2.2)+'" y="'+(cy-2.2)+'" width="4.4" height="4.4"/>':'<circle class="ti-point '+cls+'" cx="'+cx+'" cy="'+cy+'" r="2.6"/>';
          lastIndex=i;
        });
        if(path)svg+='<path class="ti-line '+cls+'" d="'+path+'"/>'+points;
      }
      plotBounds=[top,bottom,cap];
      plot.setAttribute('viewBox','0 0 '+w+' '+h);plot.innerHTML=svg+'<g class="ti-observation" aria-hidden="true"></g><path class="ti-cursor" d="M0 '+top+'V'+bottom+'" aria-hidden="true"/>';paintCursor();
    }
    function paintCursor(){
      const cursor=plot.querySelector('.ti-cursor'), px=coordinates?.[state.day];
      if(!cursor || px==null)return;
      cursor.setAttribute('transform','translate('+px+' 0)');
      const [top,bottom,cap]=plotBounds, peak=chartMeasures[state.day]?.peak;
      plot.querySelector('.ti-observation').innerHTML=valid(peak)?'<circle class="ti-ring" cx="'+px+'" cy="'+(bottom-peak/cap*(bottom-top))+'" r="5.5"/>':'';
    }
    function selectDay(i){
      state.day=i;const d=chartDays[i],value=chartMeasures[i];if(!d)return;
      const detail=date(d.day)+' · '+(valid(d.hours)?num(Math.round(d.hours*10)/10)+' recorded hours':'Coverage unavailable');
      const figures='Average '+average(value?.average)+' · Peak '+num(value?.peak)+' · '+num(value?.issues)+' hire starts · '+num(value?.used)+' distinct assets used';
      get('#ti-selected-day').innerHTML='<b>'+esc(detail)+'</b><span>'+esc(figures)+'</span><small>'+esc(span(d))+'</small>';
      daySlider.value=i;daySlider.setAttribute('aria-valuetext',detail+' · '+figures);paintCursor();
    }
    function hover(e){
      if(!coordinates?.length)return;
      const pixel=e.clientX-plot.getBoundingClientRect().left;
      let i=0;for(let j=1;j<coordinates.length;j++)if(Math.abs(coordinates[j]-pixel)<Math.abs(coordinates[i]-pixel))i=j;
      selectDay(i);
    }
    ownerSelect.onchange=()=>setOwner(ownerSelect.value);
    rankSelect.onchange=()=>{state.rank=rankSelect.value;state.limit=8;renderMix();};
    get('#ti-search').oninput=e=>{state.query=e.target.value;state.limit=8;renderMix();};
    get('#ti-variants').onclick=e=>{const button=e.target.closest('[data-ti-variant]');if(button)selectVariant(button.dataset.tiVariant);};
    get('.ti-owners').onclick=e=>{const b=e.target.closest('[data-ti-owner]');if(b)setOwner(b.dataset.tiOwner===state.owner?'':b.dataset.tiOwner);};
    get('#ti-back').onclick=()=>focusSection(get('#ti-mix-title'));
    get('#ti-clear').onclick=()=>{state.variant='';state.day=null;renderMix();renderDemand();get('#ti-assets').focus({preventScroll:true});};
    get('#ti-assets').onclick=()=>inspectAssets?.(state.owner,state.variant);
    get('#ti-more').onclick=()=>{state.limit+=12;renderMix();};
    if(!annualComparison)previousSelect.onchange=()=>{state.prior=previousSelect.value;renderHistory();};
    if(!isStatic){daySlider.oninput=()=>selectDay(+daySlider.value);plot.onpointerdown=hover;plot.onpointermove=e=>{if(e.buttons===1)hover(e);};}
    renderMix();renderDemand();
    if('ResizeObserver' in window)new ResizeObserver(draw).observe(plot);
    else window.addEventListener('resize',draw);
    if(!isStatic && 'IntersectionObserver' in window)new IntersectionObserver(entries=>host.classList.toggle('ti-visible',entries[0].isIntersecting)).observe(host);
    else if(!isStatic)host.classList.add('ti-visible');
    return true;
  }
  window.MMGToolingInsights={mount};
})();
