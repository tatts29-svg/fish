'use strict';

window.MMGConsumablesCatalogue = (() => {
  const order = new Intl.Collator('en-AU', {numeric:true, sensitivity:'base'});
  const number = new Intl.NumberFormat('en-AU', {maximumFractionDigits:8});
  const amount = v => Number.isFinite(v) ? number.format(v) : 'Unknown';
  const normal = s => String(s ?? '').normalize('NFKD').replace(/[\u0300-\u036f]/g,'').toLocaleLowerCase('en-AU');
  const pageSize = 12;
  const measures = [['available','Available stock'],['issued','Quantity issued'],['net','Net usage']];

  function hasNetReturns(record) {
    return !['issued','credited','net'].some(key=>record.unknown?.[key]>0) &&
      Number.isFinite(record.net) && record.net<0 && Number.isFinite(record.issued) && record.issued>=0 &&
      Number.isFinite(record.credited) && record.credited>record.issued;
  }

  function stockReadings(record, includeAverage=false) {
    const readings=measures.map(([key,label])=>[key,includeAverage && key==='net'?'Net usage this shutdown':label,record[key]]);
    if(includeAverage) {
      const average=Number.isInteger(record.netShuts) && record.netShuts>0 ? record.averageNet : null;
      readings.push(['previous-average','Average usage per shutdown',average]);
    }
    const known = readings.map(reading=>reading[2]).filter(Number.isFinite);
    const max = Math.max(0,...known.map(Math.abs));
    const scale = max || 1;
    const unit = record.unit || 'units';
    const scaleLabel = max ? 'Shared scale from zero to '+amount(max)+' '+unit :
      known.length ? 'All known quantities are zero' : 'Quantities unavailable';
    const rows = readings.map(([key,label,value])=>{
      const measured=Number.isFinite(value), gaps=record.unknown?.[key] || 0;
      const historical=key==='previous-average';
      const description=historical?' role="group" aria-label="'+esc('Average net used per completed previous shutdown, in '+unit)+'"':'';
      const reading=historical&&!measured?'—':amount(value);
      const coverage=gaps ? '<small class="catalogue-reading-coverage">'+
        (measured?'Confirmed subtotal · ':'')+amount(gaps)+(gaps===1?' product unknown':' products unknown')+'</small>' : '';
      return `<div class="catalogue-reading" data-measure="${key}"${description}${measured && value<0?' data-negative':''}><span>${label}</span>${markedGauge(measured?Math.abs(value):null,null,scale)}<b>${gaugeDigits(value,reading)}</b>${coverage}</div>`;
    }).join('');
    let note='';
    if(known.some(v=>v<0)) {
      note='<small class="catalogue-reading-note">'+(hasNetReturns(record)?'Net returns for this period.':
        'Negative quantities fill from right to left.')+'</small>';
    }
    return `<div class="catalogue-readings catalogue-demand catalogue-consumable-readings" data-scale="${scale}" data-motion-gauge role="group" aria-label="${esc(scaleLabel)}">${rows}${note}</div>`;
  }

  function schedulePeriods(archive, data, activeYear) {
    const periods=archive.map(period=>({...period}));
    const byPeriod=new Map(periods.map(period=>[period.id,period]));
    const seenIds=new Set(), scheduleName=normal(data.job?.schedule).trim();
    for (const record of data.schedule_register || []) {
      if (!record.period_id || !Number.isInteger(record.year) || seenIds.has(record.id)) continue;
      seenIds.add(record.id);
      let period=byPeriod.get(record.period_id);
      if (!period) {
        period={id:record.period_id,label:record.label,year:record.year,complete:false,registerOnly:true};
        byPeriod.set(record.period_id,period);
        periods.push(period);
      }
      if (record.year===activeYear && (record.status==='Active' ||
          (scheduleName && normal(record.schedule).trim()===scheduleName))) period.active=true;
    }
    // Older packs without the register still describe their current job.
    if (activeYear && data.job?.schedule && !periods.some(period=>period.active)) {
      periods.push({label:data.job.schedule,year:activeYear,active:true,complete:false});
    }
    return periods;
  }

  function annualRows(periods, observe) {
    const years = new Map();
    periods.forEach((period,index)=>{
      if (!years.has(period.year)) years.set(period.year,{year:period.year,expected:0,complete:0,shutdowns:[]});
      const year = years.get(period.year);
      year.expected++;
      if (period.active) {
        year.shutdowns.push({label:period.label,detail:'In progress',value:null});
        return;
      }
      if (period.complete) year.complete++;
      const observation = period.registerOnly ? {detail:'Registered schedule · no Sales Stock export on file'} : observe(period,index);
      const included = period.complete && Number.isFinite(observation.value) && observation.value>=0;
      const detail = observation.detail || (included ? 'Complete Sales Stock export' :
        period.complete ? 'No comparable issue quantity for this selection' : 'Complete Sales Stock export unavailable');
      year.shutdowns.push({label:period.label,value:included ? observation.value : null,detail});
    });
    if (years.size) {
      const first=Math.min(...years.keys()), last=Math.max(...years.keys());
      for (let year=first; year<=last; year++) {
        if (!years.has(year)) years.set(year,{year,expected:0,complete:0,shutdowns:[]});
      }
    }
    return [...years.values()].sort((a,b)=>a.year-b.year).map(({year,expected,complete,shutdowns})=>{
      const included = shutdowns.filter(obs=>obs.value!==null);
      const count = included.length;
      return {year,expected,count,shutdowns,value:count ? included.reduce((sum,obs)=>sum+obs.value,0)/count : null,
        reason:complete ? 'No comparable issue quantity' : 'No complete Sales Stock export'};
    });
  }

  const sourceDay = new Intl.DateTimeFormat('en-AU',{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'});
  function dateSpan(first, last=first) {
    const day = s => /^\d{4}-\d{2}-\d{2}/.test(s || '') ? new Date(s.slice(0,10)+'T12:00:00Z') : null;
    const a=day(first), b=day(last);
    if (!a || !Number.isFinite(a.valueOf())) return '';
    return !b || !Number.isFinite(b.valueOf()) || b<=a ? sourceDay.format(a) : sourceDay.formatRange(a,b);
  }

  function missingSource(history, files, unit, wholeStore) {
    const sources = history ? [history,...(history.additional_sources || [])] : [];
    const readings=[];
    if (wholeStore) {
      for (const file of files) {
        if (file.status!=='partial' || !['transactions','sales'].includes(file.kind)) continue;
        const selected=file.rows.filter(row=>row.unit===unit);
        // Unknown units or incomplete quantities prevent a store-level subtotal.
        const known=selected.length && selected.every(r=>Number.isFinite(r.issued) && r.issued>=0)
          && file.rows.every(r=>typeof r.unit==='string');
        const gross=known ? selected.reduce((sum,row)=>sum+row.issued,0) : null;
        const sales=file.kind==='sales';
        const date=sales ? dateSpan(file.as_at) : dateSpan(file.start,file.end);
        const label=sales ? 'Partial Sales Stock snapshot' : 'Transaction records';
        const issued=gross===null ? '' : ' · '+amount(gross)+' '+(unit || 'recorded units')+' issued';
        readings.push(label+(date?' ('+date+')':'')+issued+'.');
      }
      if (readings.length) {
        const overlap=readings.length>1 ? ' Sources shown separately.' : '';
        return readings.join(' ')+overlap+' Final net usage unconfirmed.';
      }
    }
    if (sources.some(s=>s.status==='partial' && s.source?.startsWith('SiteIQ SALES_STOCK'))) return 'Partial Sales Stock export';
    if (sources.some(s=>s.source?.startsWith('SiteIQ TRANSACTIONS'))) return 'Transaction records on file · complete Sales Stock export unavailable';
    const minMax=sources.find(s=>s.source?.startsWith('MMG Min Max'));
    if (minMax) {
      const date=dateSpan(minMax.first_observed,minMax.last_observed);
      const gross=wholeStore && !unit && Number.isFinite(minMax.observed_gross) ? ' · '+amount(minMax.observed_gross)+' recorded units drawn' : '';
      return 'Min Max records on file'+(date?' ('+date+')':'')+gross+' · complete Sales Stock export unavailable';
    }
    return 'Complete Sales Stock export unavailable';
  }

  function mountAnnual(host, stock, products, data, catalogueFamily) {
    const root = host.ownerDocument.querySelector('#cn-annual');
    if (!root || !Array.isArray(stock.annual?.periods) || !window.MMGAnnualUsage) return;
    const family = root.querySelector('#cn-annual-category'), sku = root.querySelector('#cn-annual-sku');
    const unit = root.querySelector('#cn-annual-unit'), chart = root.querySelector('#cn-annual-chart');
    const annual = stock.annual, usage = data.consumable_usage;
    const history = new Map((usage?.history || []).map(p=>[p.id,p]));
    const filesByPeriod = new Map();
    for (const file of usage?.product_sources || []) {
      if (!filesByPeriod.has(file.id)) filesByPeriod.set(file.id,[]);
      filesByPeriod.get(file.id).push(file);
    }
    const activeYear = window.MMGToolingAnnual.activeYear(data);
    const periods = schedulePeriods(annual.periods,data,activeYear);
    const families = new Set([...products.map(p=>p.category),...Object.keys(annual.categories)]);
    for (const value of [...families].sort(order.compare)) family.add(new Option(value,value));
    const bySku = new Map(products.filter(p=>p.sku).map(p=>[p.sku,p]));
    const aggregate = () => family.value ? annual.categories[family.value] || {} : annual.total;
    function draw() {
      const product = bySku.get(sku.value);
      const source = product ? usage?.rows?.[product.usage_index] : null;
      const matched = new Map((source?.history || []).filter(x=>x.qualified).map(x=>[x.id,x]));
      const values = aggregate()[unit.value] || [];
      const rows = annualRows(periods, (period,index)=>{
        if (!period.complete) {
          const wholeStore=!family.value && !product;
          return {value:null,detail:missingSource(history.get(period.id),filesByPeriod.get(period.id) || [],unit.value,wholeStore)};
        }
        const obs = matched.get(period.id);
        const value = product ? obs?.issued : values[index];
        return {value};
      });
      const scope = product ? product.name+' · '+product.sku : family.value || 'All MMG consumables';
      const basis = unit.value ? unit.value+' issued' : 'recorded units issued';
      window.MMGAnnualUsage.render(chart,{title:'Average issued per shutdown',scope,unit:basis,rows,activeYear,
        note:'Averages use gross issues from complete Sales Stock exports, in '+(unit.value || 'recorded units')+'. Each qualifying shutdown counts once, including a recorded zero. Open the shutdown records to see other available sales evidence.',
        detailsLabel:'View shutdown records'});
    }
    function pickUnit() {
      const product = bySku.get(sku.value);
      const keys = product ? (typeof product.unit==='string' ? [product.unit] : []) : Object.keys(aggregate()).sort(order.compare);
      const previous = unit.value;
      unit.replaceChildren(...keys.map(k=>new Option(k || 'Recorded units',k)));
      if (keys.includes(previous)) unit.value=previous;
      unit.closest('label').hidden=keys.length<2;
      draw();
    }
    function pickFamily() {
      const available = [...bySku.values()].filter(p=>!family.value || p.category===family.value).sort((a,b)=>order.compare(a.name,b.name)||order.compare(a.sku,b.sku));
      sku.replaceChildren(new Option('All products',''),...available.map(p=>new Option(p.name+' · '+p.sku,p.sku)));
      pickUnit();
    }
    family.addEventListener('change',pickFamily);
    sku.addEventListener('change',pickUnit);
    unit.addEventListener('change',draw);
    catalogueFamily.addEventListener('change',()=>{family.value=catalogueFamily.value;pickFamily()});
    host.querySelector('#cn-reset').addEventListener('click',()=>{family.value='';pickFamily()});
    root.hidden=false;
    pickFamily();
  }

  function mount(host, stock, data, documents) {
    if (!host || !Array.isArray(stock?.products)) return false;
    const periodDates=new Map((data.consumable_usage?.history||[]).map(r=>[r.id,r.start||'']));
    const periods=[...(stock.annual?.periods||[])].filter(p=>p.complete)
      .sort((a,b)=>(periodDates.get(b.id)||'').localeCompare(periodDates.get(a.id)||'')||b.year-a.year||order.compare(b.label,a.label));
    const products = stock.products.map((p,index) => {
      const lines = (p.lines || []).filter(i=>Number.isInteger(i) && data.clines[i]);
      const entries = lines.map(i=>data.clines[i]);
      const first = entries[0];
      const imageIds = new Set(entries.map(l=>l.cp).filter(id=>id!=null && data.cpics?.[id]));
      // Thresholds in the source apply to a stock line. Multiple bins may share this SKU.
      const singleLine = entries.length===1 && p.lines.length===1;
      const min = singleLine && Number.isFinite(first.min) && first.min>=0 ? first.min : null;
      const max = singleLine && Number.isFinite(first.max) && first.max>=0 ? first.max : null;
      const low = min!==null && Number.isFinite(p.available) && p.available<min;
      const validPlan = min!==null && max!==null && max>=min;
      const orderQuantity = validPlan && Number.isFinite(p.available) && p.available>=0
        ? (low ? Math.max(0,max-p.available) : 0) : null;
      const sds = documents.filter(s=>s.sku && s.sku===p.sku && entries.some(l=>(l.owner||'')===(s.owner||'') && (!s.code || l.code===s.code)));
      const photo = imageIds.size===1 ? data.cpics[[...imageIds][0]] : sds.length===1 ? sds[0].photo_tile || sds[0].photo : '';
      const codes = [...new Set(entries.map(l=>l.code).filter(Boolean))];
      const category = p.category || 'Unclassified';
      const name = p.name || p.sku || 'Product name unavailable';
      const term = normal([name,category,p.sku,...codes,...entries.flatMap(l=>[l.name,l.bar,l.bin,l.storage_location])].filter(Boolean).join(' '));
      const usage=data.consumable_usage?.rows?.[p.usage_index];
      const readings=new Map((usage?.history||[]).filter(r=>r.qualified&&Number.isFinite(r.issued)).map(r=>[r.id,r]));
      const past=periods.filter(period=>readings.has(period.id)).map(period=>({...readings.get(period.id),label:period.label}));
      return {...p,index,name,category,lines,photo,codes,term,low,min,max,orderQuantity,past,averageNet:usage?.average_net,netShuts:usage?.net_shuts,sds:sds.length===1?sds[0]:null};
    });
    const families = [...new Set(products.map(p=>p.category))].sort(order.compare);
    const byCategory = new Map((stock.categories || []).map(c=>[c.name,c]));
    host.hidden=false;
    const find = id => host.querySelector('#'+id);
    const select=find('cn-category'), query=find('cn-search'), state=find('cn-stock-state'), sort=find('cn-sort');
    const list=find('cn-catalogue-list'), summary=find('cn-catalogue-status');
    list.addEventListener('error',event=>{
      if (event.target.matches('.catalogue-product-photo img')) event.target.parentElement.remove();
    },true);
    const nav=find('cn-pagination'), prev=find('cn-prev'), next=find('cn-next');
    const wide=window.matchMedia('(min-width:781px)'), refine=find('cn-refine');
    const fit=()=>{refine.open=wide.matches};
    fit();wide.addEventListener('change',fit);
    const categoryCounts = new Map();
    for (const p of products) categoryCounts.set(p.category,(categoryCounts.get(p.category)||0)+1);
    for (const name of families) select.add(new Option(name+' ('+categoryCounts.get(name)+')',name));
    let page=0;

    function productHistory(p) {
      if(!p.past.length)return '<p class="catalogue-product-history">No per-shutdown breakdown available.</p>';
      const count=Number.isInteger(p.netShuts) ? p.netShuts : 0;
      const completed=p.past.length+' completed '+(p.past.length===1?'shutdown':'shutdowns');
      const coverage=count<p.past.length ? count+' of '+completed+' with net usage' : completed;
      const accessible='Usage by shutdown for '+p.name+', '+coverage;
      return '<details class="catalogue-product-history" data-history-product="'+p.index+'"><summary class="catalogue-history-summary" aria-label="'+esc(accessible)+'"><span class="catalogue-history-caption">Usage by shutdown'+
        '<small>'+coverage+'</small></span><i aria-hidden="true"></i></summary></details>';
    }
    function renderProductHistory(detail) {
      if(detail.querySelector('table'))return;
      const p=products[Number(detail.dataset.historyProduct)];
      const rows=p.past.map(r=>'<tr data-period="'+esc(r.id)+'"><th scope="row">'+esc(r.label)+'</th>'+
        '<td data-metric="issued">'+amount(r.issued)+'</td><td data-metric="net">'+
        (Number.isFinite(r.net)?amount(r.net):'—')+(hasNetReturns(r)?' <small>net returns</small>':'')+'</td></tr>').join('');
      detail.insertAdjacentHTML('beforeend','<table data-product-history aria-label="Past shutdown usage for '+esc(p.name)+'"><thead><tr><th scope="col">Shutdown</th><th scope="col">Quantity issued</th><th scope="col">Net usage</th></tr></thead><tbody>'+
        rows+'</tbody></table>');
    }
    list.addEventListener('toggle',event=>{
      const detail=event.target;
      if(detail.open && detail.matches('details[data-history-product]'))renderProductHistory(detail);
    },true);
    window.addEventListener('beforeprint',()=>{
      list.querySelectorAll('details[data-history-product]').forEach(renderProductHistory);
    });

    function card(p) {
      const title = p.lines.length===1 ? `<button class="catalogue-product-title" type="button" data-open="stockline:${p.lines[0]}">${esc(p.name)}</button>` : esc(p.name);
      const identifiers = [p.sku && 'SKU '+p.sku,p.codes.length && 'MMG '+p.codes.join(', '),p.unit].filter(Boolean).join(' · ');
      let basis;
      if(p.lines.length>1) basis='Several stock lines use this product. Check their individual stocking levels.';
      else if(p.max!==null && p.min!==null && p.max<p.min) basis='The recorded target is below the minimum. Check the stocking levels.';
      else if(p.max===null) basis=(p.low?'Below the minimum of '+amount(p.min)+'. ':'')+'A target is needed to calculate an order.';
      else if(p.min===null) basis='A reorder minimum is needed to calculate an order.';
      else if(p.orderQuantity===null) basis='Confirm available stock to calculate an order.';
      else basis='Reorder when available stock falls below '+amount(p.min)+'. Excludes stock on order.';
      const target=p.max===null?(p.lines.length>1?'Per stock line':'Not set'):amount(p.max);
      const stockPlan=`<div class="catalogue-planning"${p.orderQuantity>0?' data-reorder':''}><dl aria-label="Stock planning"><div data-planning="target"><dt>Target stock level</dt><dd>${target}</dd></div><div data-planning="order"><dt>Suggested order quantity</dt><dd>${p.orderQuantity===null?'<span aria-label="Order quantity unavailable">—</span>':amount(p.orderQuantity)}</dd></div></dl><small>${basis}</small></div>`;
      const bins = p.lines.length>1 ? `<details class="catalogue-product-lines"><summary>View ${p.lines.length} stock lines</summary>${p.lines.map(i=>{
        const l=data.clines[i];
        const available=Number.isFinite(l.have)?amount(l.have)+' available':'Available stock unknown';
        return `<button class="btn ghost" type="button" data-open="stockline:${i}">${esc(l.bin || l.storage_location || l.name || 'Stock line')} · ${available}</button>`;
      }).join('')}</details>` : '';
      const sds = p.sds ? `<a class="catalogue-sds" href="${esc(p.sds.url)}" target="_blank" rel="noopener noreferrer" aria-label="Open safety data sheet for ${esc(p.name)}">Safety data sheet ↗</a>` : '';
      return `<article class="catalogue-product" data-sku="${esc(p.sku || '')}">${p.photo ? `<div class="catalogue-product-photo"><img src="${esc(p.photo)}" alt="" loading="lazy" decoding="async" width="72" height="72"></div>` : ''}<div class="catalogue-product-copy"><strong>${title}</strong>${identifiers?`<small>${esc(identifiers)}</small>`:''}${bins}${sds}</div>${stockReadings(p,true)}${stockPlan}${productHistory(p)}</article>`;
    }
    function group(name, rows) {
      const family=byCategory.get(name);
      let shelf='';
      if (family) {
        const missing=family.unknown?.available || 0;
        shelf = family.mixed_units ? 'Mixed units' : missing>=family.products ? 'Available stock unknown' : Number.isFinite(family.available) ?
          amount(family.available)+(missing?' confirmed available · '+missing+' unknown':' available') : '';
      }
      const count=categoryCounts.get(name);
      const totals=family ? (family.by_unit || [family]).map(u=>
        (family.mixed_units?'<strong>'+esc(u.unit || 'Unspecified unit')+'</strong>':'')+stockReadings(u)
      ).join('') : '';
      const subtitle='Whole category · '+count+(count===1?' product':' products')+(shelf?'<span class="catalogue-shelf-preview"> · '+esc(shelf)+'</span>':'');
      return `<section class="catalogue-section"><header class="catalogue-family-head"><h3>${esc(name)}</h3>${totals?'<details class="catalogue-family-totals"><summary title="View category usage totals">'+subtitle+'</summary>'+totals+'</details>':'<small>'+subtitle+'</small>'}</header><div class="catalogue-product-grid">${rows.map(card).join('')}</div></section>`;
    }
    function compare(a,b) {
      const field=sort.value==='issued'?'issued':sort.value==='shelf'?'available':null;
      const family=order.compare(a.category,b.category);
      if (family) return family;
      if (field) {
        const known=Number.isFinite(b[field])-Number.isFinite(a[field]);
        if (known) return known;
        if (Number.isFinite(a[field]) && a[field]!==b[field]) return field==='issued'?b[field]-a[field]:a[field]-b[field];
      }
      return order.compare(a.name,b.name) || order.compare(a.sku,b.sku);
    }
    function draw() {
      const words=normal(query.value).trim().split(/\s+/).filter(Boolean);
      const rows=products.filter(p=>(!select.value || p.category===select.value) && words.every(w=>p.term.includes(w)) &&
        (!state.value || (state.value==='low' && p.low) || (state.value==='zero' && p.available===0) ||
          (state.value==='unknown' && !Number.isFinite(p.available)) || (state.value==='issued' && p.issued>0))).sort(compare);
      page=Math.min(page,Math.max(0,Math.ceil(rows.length/pageSize)-1));
      const start=page*pageSize, shown=rows.slice(start,start+pageSize), sections=new Map();
      for (const p of shown) {
        if (!sections.has(p.category)) sections.set(p.category,[]);
        sections.get(p.category).push(p);
      }
      summary.textContent=rows.length ? `Products ${start+1}–${start+shown.length} of ${rows.length} · This shutdown` : '0 products';
      find('cn-reset').hidden=!words.length && !select.value && !state.value && sort.value==='name';
      list.innerHTML=rows.length ? [...sections].map(([name,items])=>group(name,items)).join('') :
        '<p class="empty">'+(products.length?'No products match these filters.':'No consumable products are recorded in this sales stock export.')+'</p>';
      nav.hidden=rows.length<=pageSize;
      prev.disabled=page===0;
      next.disabled=start+pageSize>=rows.length;
    }
    function resetPage(){page=0;draw();}
    select.onchange=state.onchange=sort.onchange=query.oninput=resetPage;
    find('cn-reset').onclick=()=>{query.value=select.value=state.value='';sort.value='name';resetPage();query.focus();};
    function turn(step){page+=step;draw();summary.focus({preventScroll:true});summary.scrollIntoView({block:'center',behavior:'instant'});}
    prev.onclick=()=>turn(-1);next.onclick=()=>turn(1);
    mountAnnual(host,stock,products,data,select);
    draw();return true;
  }
  return Object.freeze({mount,annualRows,schedulePeriods,missingSource});
})();
