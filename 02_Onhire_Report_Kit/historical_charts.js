/* Historical clock-hour activity and whole-day issue rates. Timestamps use Brisbane site time. */
(() => {
  'use strict';
  const labels = [['issue','Gear issued'],['return','Gear returned'],['sale','Consumable issue lines']];
  const hours = Array.from({length:24}, (_,i)=>(6+i)%24);
  const count = new Intl.NumberFormat('en-AU',{maximumFractionDigits:0});
  const decimal = new Intl.NumberFormat('en-AU',{minimumFractionDigits:1,maximumFractionDigits:1});
  const dateFormat = new Intl.DateTimeFormat('en-AU',{timeZone:'UTC',day:'numeric',month:'short',year:'numeric'});
  const valid = n=>Number.isFinite(n) && n>=0;
  const one = n=>valid(n)?decimal.format(n):'—';
  const whole = n=>valid(n)?count.format(n):'—';
  const rate = n=>Number.isInteger(n)?whole(n):one(n);
  const clock = h=>String((h+24)%24).padStart(2,'0')+':00';
  const esc = x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const pct = (value,scale)=>100*value/scale+'%';
  function dates(record) {
    if(!record?.first_operating_day || !record.last_operating_day)return '';
    const first=new Date(record.first_operating_day+'T12:00:00Z'), last=new Date(record.last_operating_day+'T12:00:00Z');
    if(!Number.isFinite(+first) || !Number.isFinite(+last) || +first>+last)return '';
    return dateFormat.formatRange?dateFormat.formatRange(first,last):dateFormat.format(first)+' – '+dateFormat.format(last);
  }
  function clockCard(d){
    const days=d.scope?.clock_denominator_days, shuts=d.scope?.clock_shuts;
    const sample=valid(days)?' across '+whole(days)+' operating days'+(valid(shuts)?' from '+whole(shuts)+' shutdowns':''):'';
    return '<article class="hc-card" aria-labelledby="hist-clock-title"><div class="hc-head"><div>'+
      '<h4 id="hist-clock-title">Hourly counter demand</h4><p class="hc-sub">Historical average in each clock hour'+sample+'. All times are AEST.</p></div>'+
      '<button type="button" id="hist-motion" class="hc-motion" aria-label="Pause animation"></button></div>'+
      '<div class="hc-picks"></div><div class="hc-unit">Average counter events per hour</div>'+
      '<svg id="hist-hour-chart" role="img" aria-labelledby="hist-svg-title"></svg>'+
      '<div class="hc-readout" id="hist-hour-readout"><div><div id="hist-hour-period"></div><div class="hc-value"><strong id="hist-hour-value"></strong> events per hour</div></div>'+
      '<div id="hist-hour-breakdown"></div></div><label class="hc-explore"><span>Explore hour</span><input type="range" id="hist-hour-slider" min="0" max="23" step="1"></label>'+
      '<p class="hc-insight" hidden></p><div class="hc-means"></div></article>';
  }
  function renderClock(host,d,isStatic){
    const get=selector=>host.querySelector(selector), svg=get('#hist-hour-chart'), slider=get('#hist-hour-slider');
    const values=hours.map(h=>labels.every(([k])=>valid(d.hours[k][h]))?labels.reduce((t,[k])=>t+d.hours[k][h],0):null);
    const eligible=hours.map((h,i)=>({h,i,n:values[i]})).filter(p=>valid(p.n));
    const peak=eligible.reduce((a,b)=>a.n>=b.n?a:b), quiet=eligible.reduce((a,b)=>a.n<=b.n?a:b);
    let selected=peak.i, geometry;
    const motion=get('#hist-motion');
    function motionIcon(paused){
      const label=paused?'Play animation':'Pause animation';
      motion.title=label;motion.setAttribute('aria-label',label);
      motion.innerHTML='<svg viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">'+(paused?'<path d="M4 2.5v11l9-5.5z"/>':'<path d="M3.5 3h3.2v10H3.5zm5.8 0h3.2v10H9.3z"/>')+'</svg>';
    }
    motionIcon(false);
    motion.onclick=()=>motionIcon(host.classList.toggle('hc-paused'));
    const stops=[[peak.h,'Peak','hist-peak-hour'],[17,'Before handover','hist-handover-hour'],[quiet.h,'Quietest','hist-quiet-hour']];
    const used=new Set();
    for(const [hour,label,id] of stops){
      const i=hours.indexOf(hour);
      if(used.has(i) || !valid(values[i]))continue;
      used.add(i);
      const button=document.createElement('button');
      button.type='button';button.id=id;button.dataset.index=i;
      button.innerHTML=label+' <b>'+clock(hour)+'</b>';
      button.onclick=()=>select(i);get('.hc-picks').append(button);
    }
    const {issue:out,'return':back,sale}=d.hours;
    if(peak.h===18 && valid(values[11]) && back[17]>out[17] && back[17]>sale[17] && out[18]>back[18] && sale[18]>back[18]){
      const insight=get('.hc-insight');insight.hidden=false;
      insight.innerHTML='<b>Shift handover</b> · Returns lead at 17:00. Gear and consumable issues drive the 18:00–19:00 peak.';
    }
    const mean=d.per_day || {}, meanFields=[['tx','counter events'],['people','people'],['companies','companies']];
    const summaries=meanFields.filter(([key])=>valid(mean[key])).map(([key,label])=>'<span><b>'+whole(mean[key])+'</b> '+label+'</span>');
    const meanEl=get('.hc-means');meanEl.hidden=!summaries.length;
    if(summaries.length)meanEl.innerHTML='<span>Average operating day</span>'+summaries.join('');
    function marker(){
      const group=get('#hist-selected-mark');
      if(!group || !geometry)return;
      const {edge,x,y,top,base,band}=geometry, value=values[selected], px=x(selected);
      group.innerHTML='<rect class="hc-sel-band" x="'+edge(selected)+'" y="'+top+'" width="'+band+'" height="'+(base-top)+'"/>'+
        (valid(value)?'<path class="hc-cursor" d="M'+px+' '+(y(value)+3)+'V'+base+'"/><circle class="hc-ring" cx="'+px+'" cy="'+y(value)+'" r="7"/>'+
          '<circle class="hc-focus" cx="'+px+'" cy="'+y(value)+'" r="4"/>':'');
    }
    function draw(){
      const box=svg.getBoundingClientRect();
      const w=Math.round(box.width)||840, h=Math.round(box.height)||240;
      const font=parseFloat(getComputedStyle(document.documentElement).fontSize)||16;
      const left=font*1.85, right=w-font*.55, top=font*1.48, base=h-font*1.45;
      const width=right-left, band=width/24, targetStep=Math.max(1,peak.n/4);
      const magnitude=10**Math.floor(Math.log10(targetStep));
      const step=[1,2,5,10].map(n=>n*magnitude).find(n=>n>=targetStep);
      const cap=step*4;
      const edge=i=>left+i*band, x=i=>edge(i+.5), y=v=>base-(base-top)*v/cap;
      geometry={edge,x,y,top,base,band};
      const txt=(px,py,v,css='',anchor='middle',size=.69)=>'<text x="'+px+'" y="'+py+'" class="'+css+'" text-anchor="'+anchor+'" font-size="'+font*size+'">'+v+'</text>';
      let shapes='<title id="hist-svg-title">Average counter events by hour. Peak '+clock(peak.h)+' · '+one(peak.n)+' per hour.</title>'+
        '<defs><linearGradient id="hist-area" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="var(--hc-history)" stop-opacity=".24"/><stop offset="1" stop-color="var(--hc-history)" stop-opacity=".015"/></linearGradient></defs>'+
        '<rect class="hc-day" x="'+left+'" width="'+width/2+'" height="'+base+'"/><rect class="hc-night" x="'+edge(12)+'" width="'+width/2+'" height="'+base+'"/>'+
        txt(left+.48*font,font*.86,'DAY SHIFT','hc-band-text','start',.6)+txt(edge(12)+.5*font,font*.86,'NIGHT SHIFT','hc-band-text','start',.6);
      for(let i=0;i<=4;i++){
        const v=i*cap/4;shapes+='<path class="hc-grid" d="M'+left+' '+y(v)+'H'+right+'"/>'+txt(left-font*.34,y(v)+font*.22,whole(v),'','end',.64);
      }
      shapes+='<path class="hc-handover" d="M'+edge(12)+' 0V'+base+'"/>';
      const ticks=w<480?[0,6,12,18,24]:[0,3,6,9,12,15,18,21,24];
      for(const i of ticks)shapes+=txt(edge(i),h-font*.24,clock(6+i),i===12?'hc-handover-text':'',i===0?'start':i===24?'end':'middle',.67);
      const segments=[];
      let segment;
      values.forEach((value,i)=>{
        if(!valid(value)){segment=null;return;}
        if(!segment){segment=[];segments.push(segment);}
        segment.push([x(i),y(value)]);
      });
      for(const points of segments){
        const path=points.map(([px,py],i)=>(i?'L':'M')+px.toFixed(2)+' '+py.toFixed(2)).join(' ');
        if(points.length>1)shapes+='<path fill="url(#hist-area)" d="'+path+' V'+base+' H'+points[0][0]+' Z"/><path class="hc-soft" d="'+path+'"/><path class="hc-line" d="'+path+'"/>';
        shapes+=points.map(([px,py])=>'<circle class="hc-dot" cx="'+px+'" cy="'+py+'" r="'+(points.length===1?3:font*.095)+'"/>').join('');
      }
      svg.setAttribute('viewBox','0 0 '+w+' '+h);svg.innerHTML=shapes+'<g id="hist-selected-mark" aria-hidden="true"></g>';marker();
    }
    function select(i){
      selected=Math.max(0,Math.min(23,Math.round(i)));
      const h=hours[selected],period=clock(h)+'–'+clock(h+1)+' AEST', val=one(values[selected]);
      get('#hist-hour-period').textContent=period;get('#hist-hour-value').textContent=val;
      get('#hist-hour-breakdown').innerHTML=labels.map(([key,label])=>'<div class="hc-breakout"><b><i class="hc-key hc-key-'+key+'"></i>'+one(d.hours[key][h])+'</b><span>'+label+'</span></div>').join('');
      slider.value=selected;slider.setAttribute('aria-valuetext',period+', '+(valid(values[selected])?val+' average counter events per hour':'hourly total unavailable')+'. '+
        labels.map(([key,label])=>(valid(d.hours[key][h])?one(d.hours[key][h]):'unavailable')+' '+label.toLowerCase()).join(', '));
      for(const button of host.querySelectorAll('.hc-picks button'))button.setAttribute('aria-pressed',String(+button.dataset.index===i));
      marker();
    }
    function pointer(e){
      if(!geometry)return;
      const rect=svg.getBoundingClientRect();select(Math.floor((e.clientX-rect.left-geometry.edge(0))/geometry.band));
    }
    if(!isStatic){
      svg.onpointerdown=pointer;svg.onpointermove=e=>{if(e.buttons===1)pointer(e);};
      slider.oninput=()=>select(+slider.value);
    }
    draw();select(selected);
    // The portal mounts tabs lazily and print can change their measured width.
    if('ResizeObserver' in window)new ResizeObserver(draw).observe(svg);
    else window.addEventListener('resize',draw);
    window.addEventListener('beforeprint',draw);window.addEventListener('afterprint',draw);
  }

  function currentRate(key,current){
    if(!current)return '';
    const span=dates(current), label=span?', '+esc(span):'';
    if(valid(current.per_day) && (!current.status || current.status==='eligible')){
      const amount=key==='tools'?current.issues:current.units, unit=key==='tools'?' tool issues':' consumable units';
      const basis=valid(amount) && valid(current.days)?'<br>'+whole(amount)+unit+' over '+whole(current.days)+' complete operating days'+label+'.':'';
      return '<p class="hc-current" id="hist-current-'+key+'"><i class="hc-current-key" aria-hidden="true"></i><b>This shutdown</b> · <strong>'+rate(current.per_day)+' / day</strong>'+basis+'</p>';
    }
    if(current.status==='incomplete_coverage'){
      return '<p class="hc-current" id="hist-current-'+key+'"><b>This shutdown</b> · The daily comparison is waiting for complete source coverage.</p>';
    }
    if(current.status==='awaiting_activity'){
      return '<p class="hc-current" id="hist-current-'+key+'"><b>This shutdown</b> · The first recorded issue will start the eligible period.</p>';
    }
    if((!current.status || current.status==='building') && valid(current.days) && valid(current.min_days) && current.days<current.min_days){
      return '<p class="hc-current" id="hist-current-'+key+'"><b>This shutdown</b> · '+whole(current.days)+' of '+whole(current.min_days)+' complete operating days. The daily comparison needs '+whole(current.min_days)+' complete days.</p>';
    }
    return '<p class="hc-current" id="hist-current-'+key+'"><b>This shutdown</b> · A comparable daily rate is unavailable.</p>';
  }
  function rangeCard(d,keys){
    const metrics=keys.map(key=>{
      const [low,avg,high]=d.ranges[key].map(r=>r.n), sources=(d.range_sources?.[key] || []).filter(s=>s && valid(s.per_day));
      const current=d.current_comparison?.[key], currentValue=(!current?.status || current.status==='eligible')?current?.per_day:null;
      const maximum=Math.max(high,valid(currentValue)?currentValue:0,1);
      const step=10**Math.floor(Math.log10(maximum));
      const scale=Math.ceil(maximum/(step/2))*step/2;
      const lowSource=sources.length?sources.reduce((a,b)=>a.per_day<=b.per_day?a:b).shutdown:'';
      const highSource=sources.length?sources.reduce((a,b)=>a.per_day>=b.per_day?a:b).shutdown:'';
      const mark=(v,cl)=>'<i class="hc-marker '+cl+'" style="left:'+pct(v,scale)+'"></i>';
      const currentPin=valid(currentValue)?'<i class="hc-current-pin" style="left:'+pct(currentValue,scale)+'"></i>':'';
      return '<section class="hc-range hc-'+key+'" id="hist-range-'+key+'" style="--hc-low:'+pct(low,scale)+';--hc-high:'+pct(high,scale)+'">'+
        '<div class="hc-range-head"><h5>'+(key==='tools'?'Tools issued per day':'Consumable units issued per day')+'</h5>'+
        (sources.length?'<small>'+sources.length+' shutdowns</small>':'')+'</div>'+
        '<div class="hc-band" aria-hidden="true"><i class="hc-tube"></i><i class="hc-liquid"></i>'+mark(low,'')+mark(high,'')+mark(avg,'hc-avg')+currentPin+'</div>'+
        '<div class="hc-scale" aria-hidden="true"><span>0</span><span>'+whole(scale)+' / day</span></div>'+
        '<dl class="hc-range-stats">'+[['Low',low,lowSource??''],['Average',avg,'All eligible shuts'],['High',high,highSource??'']].map(([label,n,source])=>'<div><dt>'+label+'</dt>'+
          '<dd'+(label==='Average'?' class="hc-average"':'')+'>'+whole(n)+'</dd>'+(source?'<small>'+esc(source)+'</small>':'')+'</div>').join('')+'</dl>'+currentRate(key,current)+'</section>';
    }).join('');
    return '<article class="hc-card" aria-labelledby="hist-range-title"><div class="hc-head"><div><h4 id="hist-range-title">Daily demand range</h4>'+
      '<p class="hc-sub">Daily issue rates across previous shutdowns. The glass band runs from the lowest to the highest shutdown average.</p></div></div>'+
      metrics+'<p class="hc-range-note">The dot marks the average daily rate across eligible shutdowns. Each shutdown carries equal weight. Historical rates are rounded to whole numbers.</p></article>';
  }
  function methods(d,hasClock,rangeKeys,isStatic){
    const scope=d.scope||{}, sources=d.range_sources||{}, subjects=[...new Set(['cons','tools'].filter(k=>rangeKeys.includes(k)).flatMap(k=>(sources[k]||[]).map(r=>r.shutdown).filter(Boolean)))];
    const periods=(scope.clock_periods||[]).map(dates).filter(Boolean), counts=scope.historical_counts;
    const names=subjects.length?'<p class="hc-source-names">Range records · '+subjects.map(esc).join(' / ')+'.</p>':'';
    const historicalDay=scope.historical_reporting_day || '05:00–04:59 AEST';
    let copy='<p>Historical operating days run '+esc(historicalDay)+'.</p>';
    if(hasClock){
      copy+='<p>The hourly baseline counts each gear issue, gear return and positive consumable sales line. Day shift runs 06:00–18:00 and night shift runs 18:00–06:00 AEST. Each included operating day carries equal weight.';
      if(periods.length)copy+=' Operating dates · '+periods.map(esc).join(' / ')+'.';
      if(counts && [counts.issues,counts.returns,counts.consumable_issues].every(valid))copy+=' Recorded totals · '+whole(counts.issues)+' gear issues, '+whole(counts.returns)+' gear returns and '+whole(counts.consumable_issues)+' consumable issue lines.';
      if(valid(d.per_day?.tx) && d.per_day?.people>0)copy+=' That averages '+one(d.per_day.tx/d.per_day.people)+' counter events per person per operating day.';
      copy+='</p>';
    }
    if(rangeKeys.length){
      copy+='<p>The ranges use shutdowns'+(valid(scope.min_days_per_shutdown)?' with at least '+whole(scope.min_days_per_shutdown)+' qualifying operating days':' with verified daily rates')+'. Each shutdown rate is the total issued divided by its included days. Consumable figures use gross units issued.</p>';
      if(subjects.length)copy+='<table><thead><tr><th scope="col">Shutdown</th>'+rangeKeys.map(k=>'<th scope="col">'+(k==='tools'?'Tools / day':'Units / day')+'</th>').join('')+
        '</tr></thead><tbody>'+subjects.map(name=>'<tr><th scope="row">'+esc(name)+'</th>'+rangeKeys.map(k=>{
          const row=(sources[k]||[]).find(r=>r.shutdown===name);
          return '<td>'+(row && valid(row.per_day)?one(row.per_day)+(valid(row.whole_days)?' · '+whole(row.whole_days)+' days':''):'—')+'</td>';
        }).join('')+'</tr>').join('')+'</tbody></table>';
    }
    return names+'<details id="hist-sources"'+(isStatic?' open':'')+'><summary>Source periods and calculation</summary><div class="hc-methods">'+copy+'</div></details>';
  }
  function mount(host,d,isStatic=false){
    if(!host || !d)return {clock:false,range:false};
    const clockAvailable=labels.every(([k])=>Array.isArray(d.hours?.[k]) && d.hours[k].length===24) && hours.some(h=>labels.every(([k])=>valid(d.hours[k][h])));
    const rangeKeys=['tools','cons'].filter(k=>{
      const rows=d.ranges?.[k];
      return Array.isArray(rows) && rows.length===3 && rows.every(r=>valid(r?.n)) && rows[0].n<=rows[1].n && rows[1].n<=rows[2].n;
    });
    if(!clockAvailable && !rangeKeys.length)return {clock:false,range:false};
    host.hidden=false;host.classList.toggle('hc-static',isStatic);
    host.innerHTML='<h3 class="hc-heading">Shutdown demand history</h3><div class="hc-cards">'+(clockAvailable?clockCard(d):'')+
      (rangeKeys.length?rangeCard(d,rangeKeys):'')+'</div>'+methods(d,clockAvailable,rangeKeys,isStatic);
    if(clockAvailable)renderClock(host,d,isStatic);
    if(!isStatic && 'IntersectionObserver' in window){
      const observer=new IntersectionObserver(entries=>host.classList.toggle('hc-visible',entries[0].isIntersecting));
      observer.observe(host);
    }else if(!isStatic)host.classList.add('hc-visible');
    return {clock:clockAvailable,range:rangeKeys.length>0};
  }
  window.MMGHistoricalCharts={mount};
})();
