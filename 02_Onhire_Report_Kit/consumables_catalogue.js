'use strict';

window.MMGConsumablesCatalogue = (() => {
  const order = new Intl.Collator('en-AU', {numeric:true, sensitivity:'base'});
  const number = new Intl.NumberFormat('en-AU', {maximumFractionDigits:8});
  const amount = v => Number.isFinite(v) ? number.format(v) : 'Unknown';
  const normal = s => String(s ?? '').normalize('NFKD').replace(/[\u0300-\u036f]/g,'').toLocaleLowerCase('en-AU');
  const pageSize = 12;
  const measures = [['available','MMG shelf'],['issued','Issued'],['credited','Credited back'],['net','Net used']];

  function mount(host, stock, data, documents) {
    if (!host || !Array.isArray(stock?.products)) return false;
    const products = stock.products.map(p => {
      const lines = (p.lines || []).filter(i=>Number.isInteger(i) && data.clines[i]);
      const entries = lines.map(i=>data.clines[i]);
      const first = entries[0];
      const imageIds = new Set(entries.map(l=>l.cp).filter(id=>id!=null && data.cpics?.[id]));
      // Thresholds in the source apply to a stock line. Multiple bins may share this SKU.
      const min = entries.length===1 && Number.isFinite(first.min) && first.min>=0 ? first.min : null;
      const low = min!==null && Number.isFinite(p.available) && p.available<min;
      const sds = documents.filter(s=>s.sku && s.sku===p.sku && entries.some(l=>(l.owner||'')===(s.owner||'') && (!s.code || l.code===s.code)));
      const photo = imageIds.size===1 ? data.cpics[[...imageIds][0]] : sds.length===1 ? sds[0].photo_tile || sds[0].photo : '';
      const codes = [...new Set(entries.map(l=>l.code).filter(Boolean))];
      const category = p.category || 'Unclassified';
      const name = p.name || p.sku || 'Product name unavailable';
      const term = normal([name,category,p.sku,...codes,...entries.flatMap(l=>[l.name,l.bar,l.bin,l.storage_location])].filter(Boolean).join(' '));
      return {...p,name,category,lines,photo,codes,term,low,min,sds:sds.length===1?sds[0]:null};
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

    function card(p) {
      const title = p.lines.length===1 ? `<button class="catalogue-product-title" type="button" data-open="stockline:${p.lines[0]}">${esc(p.name)}</button>` : esc(p.name);
      const identifiers = [p.sku && 'SKU '+p.sku,p.codes.length && 'MMG '+p.codes.join(', '),p.unit].filter(Boolean).join(' · ');
      const stockStatus = p.low ? `<span class="pill w catalogue-stock-flag">Top up ${amount(p.min-p.available)} · minimum ${amount(p.min)}</span>` :
        p.available===0 ? '<span class="catalogue-stock-flag">No stock on shelf</span>' : '';
      const metrics = measures.map(([k,label])=>`<div data-metric="${k}"><dt>${label}</dt><dd>${amount(p[k])}</dd></div>`).join('');
      const bins = p.lines.length>1 ? `<details class="catalogue-product-lines"><summary>View ${p.lines.length} stock lines</summary>${p.lines.map(i=>{
        const l=data.clines[i];
        return `<button class="btn ghost" type="button" data-open="stockline:${i}">${esc(l.bin || l.storage_location || l.name || 'Stock line')} · ${amount(l.have)} on shelf</button>`;
      }).join('')}</details>` : '';
      const sds = p.sds ? `<a class="catalogue-sds" href="${esc(p.sds.url)}" target="_blank" rel="noopener noreferrer" aria-label="Open safety data sheet for ${esc(p.name)}">Safety data sheet ↗</a>` : '';
      return `<article class="catalogue-product" data-sku="${esc(p.sku || '')}">${p.photo ? `<div class="catalogue-product-photo"><img src="${esc(p.photo)}" alt="" loading="lazy" decoding="async" width="72" height="72"></div>` : ''}<div class="catalogue-product-copy"><strong>${title}</strong>${identifiers?`<small>${esc(identifiers)}</small>`:''}${stockStatus}${bins}${sds}</div><dl class="catalogue-product-counts">${metrics}</dl></article>`;
    }
    function group(name, rows) {
      const family=byCategory.get(name);
      let shelf='';
      if (family) {
        const missing=family.unknown?.available || 0;
        shelf = family.mixed_units ? 'Mixed units' : missing>=family.products ? 'Shelf quantity unknown' : Number.isFinite(family.available) ?
          amount(family.available)+(missing?' confirmed on shelf · '+missing+' unknown':' on shelf') : '';
      }
      const count=categoryCounts.get(name);
      const totals=family ? (family.mixed_units ? family.by_unit : [family]).map(u=>{
        const items=measures.filter(([key])=>family.mixed_units || key!=='available').map(([key,label])=>{
          const gaps=u.unknown?.[key] || 0;
          return amount(u[key])+' '+label.toLowerCase()+(gaps?' ('+gaps+' unknown)':'');
        });
        return '<p>'+(family.mixed_units?esc(u.unit || 'Unspecified unit')+' · ':'')+items.join(' · ')+'</p>';
      }).join('') : '';
      const subtitle='Whole category · '+count+(count===1?' product':' products')+(shelf?' · '+shelf:'');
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
    draw();return true;
  }
  return Object.freeze({mount});
})();
