// An archived stock export is one observation at its site-local pull time.
window.MMGRentalSnapshotHistory = (() => {
  const fmt=new Intl.NumberFormat('en-AU');
  const clock=new Intl.DateTimeFormat('en-AU',{day:'numeric',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit',hourCycle:'h23',timeZone:'Australia/Brisbane'});
  const shortDate=new Intl.DateTimeFormat('en-AU',{day:'numeric',month:'short',timeZone:'Australia/Brisbane'});
  const monthName=new Intl.DateTimeFormat('en-AU',{month:'long',year:'numeric',timeZone:'Australia/Brisbane'});
  const measures={on:'On hire',fleet:'Listed fleet',available:'Available'};
  const sources={RENTAL_STOCK:'Rental Stock',ON_HIRE:'On Hire'};
  const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const known=n=>Number.isInteger(n)&&n>=0;
  const number=n=>known(n)?fmt.format(n):'—';
  const stamp=s=>{
    const value=String(s||'').trim().replace(' ','T');
    return /^\d{4}-\d{2}-\d{2}T\d\d:\d\d/.test(value) ? Date.parse(/[zZ]|[+-]\d\d:\d\d$/.test(value)?value:value+'+10:00') : NaN;
  };
  const sourceLabel=o=>(o.kinds||[]).map(k=>sources[k]||k).join(' + ')||'Source unrecorded';

  function plot(rows,measure,selected,width) {
    const height=170,left=37,right=18,top=14,bottom=28;
    const end=rows[rows.length-1].time,start=rows[0].time,span=end-start;
    const observed=rows.filter(o=>known(o[measure]));
    if(!observed.length)return '<p class="rsh-empty">No measured values for this selection.</p>';
    const max=observed.reduce((m,o)=>Math.max(m,o[measure]),1);
    const power=10**Math.floor(Math.log10(max/3)),step=[1,2,5,10].map(m=>m*power).find(n=>n>=max/3);
    const increment=Math.max(1,step),ceiling=Math.ceil(max/increment)*increment;
    const x=t=>span?left+(t-start)*(width-left-right)/span:(left+width-right)/2;
    const y=n=>top+(ceiling-n)*(height-top-bottom)/ceiling;
    let grid='';
    for(let n=0;n<=ceiling;n+=increment){
      grid+=`<line x1="${left}" x2="${width-right}" y1="${y(n)}" y2="${y(n)}"/><text x="${left-6}" y="${y(n)+4}" text-anchor="end">${number(n)}</text>`;
    }
    const xLabels=span?[[start,'start'],[end,'end']]:[[start,'middle']];
    const labels=xLabels.map(([t,align])=>`<text x="${x(t)}" y="${height-5}" text-anchor="${align}">${esc(span<86400000?clock.format(t):shortDate.format(t))}</text>`).join('');
    const dots=observed.map(o=>`<g data-observation="${o.index}" class="rsh-dot${o.index===selected?' selected':''}" role="button" tabindex="0" aria-label="${esc(clock.format(o.time)+' AEST, '+measures[measure]+' '+number(o[measure]))}" aria-pressed="${o.index===selected}">
      <title>${esc(clock.format(o.time)+' AEST · '+number(o[measure])+' '+measures[measure].toLowerCase())}</title>
      <circle cx="${x(o.time)}" cy="${y(o[measure])}" r="10" class="rsh-hit"/><circle data-observed-at="${esc(o.as_at)}" cx="${x(o.time)}" cy="${y(o[measure])}" r="4"/></g>`).join('');
    return `<svg viewBox="0 0 ${width} ${height}" role="group" aria-label="${measures[measure]} at recorded stock pull times"><g class="rsh-axis">${grid}${labels}</g>${dots}</svg>`;
  }

  function mount(host,history) {
    const periods=(history?.periods||[]).map(p=>({...p,rows:(p.observations||[]).map(o=>({...o,time:stamp(o.as_at)}))
      .filter(o=>Number.isFinite(o.time)).sort((a,b)=>a.time-b.time).map((o,index)=>({...o,index}))})).filter(p=>p.rows.length);
    if(!periods.length)return;
    host.hidden=false;
    host.innerHTML=`<header class="rsh-head"><div><h3 id="tool-history-title">Historical stock snapshots</h3><p>Each point is a dated SiteIQ stock export. The spacing shows the time between pulls.</p></div>
      <div class="rsh-choices"><label>Shutdown<select id="tool-history-schedule"></select></label><label>Measure<select id="tool-history-measure"></select></label></div></header>
      <p class="rsh-coverage"></p><p class="rsh-peak"></p><div id="tool-history-plot"></div>
      <div class="rsh-readout" aria-live="polite" aria-atomic="true"></div>
      <details class="rsh-table"><summary>Dates, stock counts and sources</summary><div class="tscroll"><table id="tool-history-table" class="t"><thead><tr><th scope="col">Stock pull (AEST)</th><th scope="col">Listed fleet</th><th scope="col">On hire</th><th scope="col">Available</th><th scope="col">Source</th></tr></thead><tbody></tbody></table></div>
      <p>Listed fleet counts the assets in the selected schedule’s export. A dash means the exports do not supply an agreed count for that measure.</p></details>`;
    const get=selector=>host.querySelector(selector);
    const schedule=get('#tool-history-schedule'),measure=get('#tool-history-measure'),chart=get('#tool-history-plot');
    schedule.replaceChildren(...periods.map((p,i)=>new Option(p.label||p.schedule||'Unnamed shutdown',String(i))));
    measure.replaceChildren(...Object.entries(measures).map(([value,label])=>new Option(label,value)));
    const pending=(history.requested_months||[]).filter(month=>/^\d{4}-\d{2}$/.test(month)&&
      !periods.some(p=>p.rows.some(o=>String(o.as_at).slice(0,7)===month)));
    let selected=0;
    function pointRow(o){
      const sourceCounts=(o.kinds||[]).map(k=>(sources[k]||k)+' '+number(o.source_on?.[k])).join(', ');
      const note=o.agreement==='disagrees'?' · On-hire counts differ ('+sourceCounts+')':o.empty_rental?' · Rental export has no asset rows':'';
      return `<tr data-observed-at="${esc(o.as_at)}"><th scope="row">${esc(clock.format(o.time))}</th><td>${number(o.fleet)}</td><td>${number(o.on)}</td><td>${number(o.available)}</td><td>${esc(sourceLabel(o)+note)}</td></tr>`;
    }
    function select(index){
      const rows=periods[Number(schedule.value)].rows, o=rows[index];
      if(!o)return;
      selected=index;
      for(const dot of chart.querySelectorAll('[data-observation]')){
        const active=Number(dot.dataset.observation)===index;
        dot.classList.toggle('selected',active);dot.setAttribute('aria-pressed',String(active));
      }
      get('.rsh-readout').innerHTML=`<div><small>Selected stock pull · AEST</small><b>${esc(clock.format(o.time))}</b><small>${esc(sourceLabel(o))}${o.agreement==='disagrees'?' · On-hire counts differ':o.empty_rental?' · Rental export has no asset rows':''}</small></div>`+
        ['fleet','on','available'].map(k=>`<div><small>${measures[k]}</small><b>${number(o[k])}</b></div>`).join('');
    }
    function drawPlot(){
      const rows=periods[Number(schedule.value)].rows;
      const width=Math.max(260,Math.min(1000,chart.clientWidth-18));
      chart.dataset.measure=measure.value;chart.innerHTML=plot(rows,measure.value,selected,width);
    }
    function draw(){
      const period=periods[Number(schedule.value)], rows=period.rows,last=rows[rows.length-1];
      if(!known(rows[selected]?.[measure.value])){
        const measured=rows.filter(o=>known(o[measure.value]));
        selected=measured.length?measured[measured.length-1].index:last.index;
      }
      const peak=period.highest_observed,peakAt=peak&&stamp(peak.as_at);
      get('.rsh-coverage').textContent=(period.schedule||period.label)+' · '+rows.length+' recorded '+(rows.length===1?'pull':'pulls')+' · '+clock.format(rows[0].time)+' to '+clock.format(last.time)+' AEST.'+
        (pending.length?' Awaiting stock snapshots for '+pending.map(m=>monthName.format(stamp(m+'-15T12:00'))).join(', ')+'.':'');
      get('.rsh-peak').innerHTML=peak&&known(peak.on)&&Number.isFinite(peakAt)?
        `<strong>Highest observed on hire · ${number(peak.on)} assets</strong> · ${esc(clock.format(peakAt))} AEST. Higher counts may have occurred between pulls.`:
        'The available exports do not establish a highest observed on-hire count.';
      drawPlot();
      get('#tool-history-table tbody').innerHTML=rows.map(pointRow).join('');
      select(selected);
    }
    function changeSchedule(){selected=periods[Number(schedule.value)].rows.length-1;draw()}
    schedule.addEventListener('change',changeSchedule);measure.addEventListener('change',draw);
    chart.addEventListener('click',e=>{const mark=e.target.closest('[data-observation]');if(mark)select(Number(mark.dataset.observation))});
    chart.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){const mark=e.target.closest('[data-observation]');if(mark){e.preventDefault();select(Number(mark.dataset.observation))}}});
    changeSchedule();
    if(window.ResizeObserver){
      let lastWidth=chart.clientWidth;
      new ResizeObserver(()=>{
        if(chart.clientWidth>0 && chart.clientWidth!==lastWidth){lastWidth=chart.clientWidth;drawPlot()}
      }).observe(chart);
    }
  }
  return {mount};
})();
