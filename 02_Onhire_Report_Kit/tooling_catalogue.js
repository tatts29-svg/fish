// The working register shows unique rental assets at the stock pull. The underlying
// utilisation report remains available for individual assets and historical comparisons.
window.MMGToolingCatalogue = (() => {
  const order = new Intl.Collator('en-AU', {numeric:true, sensitivity:'base'});
  const pageSize = 18;
  const counts = [['fleet','Fleet'],['available','Available'],['on','On hire']];
  const format = new Intl.NumberFormat('en-AU');
  const known = value => Number.isInteger(value) && value >= 0;
  const display = value => known(value) ? format.format(value) : '—';
  const fold = value => String(value || '').normalize('NFKD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
  const text = value => String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
  const options = choices => choices.map(([value,label]) => `<option value="${text(value)}">${text(label)}</option>`).join('');
  const quantity = (n,unit) => display(n)+' '+(n===1?unit:unit+'s');
  const familyName = g => g.category || 'Other tooling';
  function stockPills(record, peak, ownerCard=false) {
    const measures=ownerCard?counts:[...counts,['peak','Recorded peak']];
    const values={...record,peak:peak?.count};
    const max=Math.max(0,...measures.map(([key])=>known(values[key])?values[key]:0));
    const scale=Math.max(max,1);
    const scaleLabel=max?'Shared scale from zero to '+quantity(max,'asset')+'.':'All recorded counts are zero.';
    const rows=measures.map(([key,label])=>{
      const value=values[key], reading=known(value);
      const name=reading?'':` role="group" aria-label="${key==='peak'?'No recorded peak':label+' unavailable'}"`;
      return `<div class="catalogue-reading" data-measure="${key}"${name}>
        <span>${label}</span>${markedGauge(reading?value:null,null,scale)}
        <b${reading?' data-motion-value="'+value+'"':''}>${display(value)}</b>
      </div>`;
    }).join('');
    const basis=[peak?.basis,peak?.scope].filter(Boolean).join(' · ');
    const source=basis?`<details class="catalogue-peak-source"><summary>Peak source</summary><small>${text(basis)}. ${text(scaleLabel)}</small></details>`:'';
    return `<div class="catalogue-readings ${ownerCard?'catalogue-owner-counts':'catalogue-demand'}" data-scale="${scale}" data-current="${record.on}"${known(values.peak)?' data-peak="'+values.peak+'"':''} data-motion-gauge role="group" aria-label="${text(scaleLabel)}">${rows}${source}</div>`;
  }

  function mount(host, data, openAssets, setAnnualScope) {
    const model = data.utilisation, evidence = model?.insights, catalogue = data.stock_categories?.tooling;
    if (!catalogue || !evidence?.variants || !Array.isArray(model.variants)) return false;
    const codes=a=>[a.id,equipmentBarcode(a.id,a.barcode,a.owner)];
    const variants = model.variants.map(g => ({
      group:g, record:evidence.variants[g.history_key],
      search:fold([g.name,g.variant,g.category,...(g.aliases || [])].join(' ')),
      assetSearch:(g.assets || []).map(a=>({id:a.id,owner:a.owner||'Owner unrecorded',terms:fold(codes(a).join(' '))}))
    })).filter(v => v.record);
    variants.sort((a,b) => order.compare(familyName(a.group),familyName(b.group)) ||
      order.compare(a.group.name,b.group.name) || order.compare(a.group.variant,b.group.variant) ||
      order.compare(a.group.history_key,b.group.history_key));
    const assetDescriptions=new Map((data.assets||[]).map(a=>[a.i,a.dk]));
    const sizeRecords=new Map();
    (data.cat?.tools||[]).forEach((family,ci)=>family.kinds.forEach((kind,ki)=>{
      if(kind.sizes?.length>1)for(const dk of kind.d||[])sizeRecords.set(dk,'k:tools:'+ci+':'+ki);
    }));
    const familyOptions = [...catalogue.categories].sort((a,b) => order.compare(a.name,b.name));
    const ownerNames = Object.keys(evidence.owners).sort(order.compare);
    let page = 0;
    host.hidden = false;
    host.innerHTML = `<div class="catalogue-owners" aria-label="Assets by owner in the selected equipment family"></div>
    <div class="catalogue-controls">
      <label class="catalogue-search">Find a tool<input type="search" id="tool-stock-search" placeholder="Tool, variant or asset number" autocomplete="off"></label>
      <label>Equipment family<select id="tool-stock-family"><option value="">All families</option>${options(familyOptions.map(f=>[f.name,f.name+' ('+display(f.variants)+')']))}</select></label>
      <div class="catalogue-filter-bar"><span class="catalogue-status" aria-live="polite" aria-atomic="true" id="tool-stock-count"></span><button type="button" id="tool-stock-filter-toggle" aria-expanded="false" aria-controls="tool-stock-owner-field tool-stock-status-field tool-stock-sort-field" hidden>Filters and sort</button></div>
      <label id="tool-stock-owner-field">Fleet<select id="tool-stock-owner"><option value="">All owners</option>${options(ownerNames.map(o=>[o,o]))}</select></label>
      <label id="tool-stock-status-field">Show<select id="tool-stock-status">${options([['','All variants'],['available','Available to hire'],['on','Gear on hire'],['none','None available'],['other','Other stock status'],...(model.period?[['used','Used this period']]:[])])}</select></label>
      <label id="tool-stock-sort-field">Sort by<select id="tool-stock-sort">${options([['','Family, then A–Z'],['peak','Highest recorded peak'],['on','Most on hire now']])}</select></label>
    </div>
    <div id="tool-stock-results" tabindex="-1" aria-label="Matching tool variants"></div>
    <nav class="catalogue-pagination" aria-label="Tooling result pages" hidden><button type="button" data-page="-1">Previous</button><span></span><button type="button" data-page="1">Next</button></nav>`;
    const get = selector=>host.querySelector(selector);
    const query=get('#tool-stock-search'), family=get('#tool-stock-family'), owner=get('#tool-stock-owner');
    const status=get('#tool-stock-status'), sort=get('#tool-stock-sort'), results=get('#tool-stock-results'), pager=get('.catalogue-pagination');
    const narrow=window.matchMedia('(max-width:540px)'), filters=get('#tool-stock-filter-toggle');
    let expanded=false;
    function showFilters(){
      const hide=narrow.matches&&!expanded;
      get('#tool-stock-owner-field').hidden=hide;
      get('#tool-stock-status-field').hidden=hide;
      get('#tool-stock-sort-field').hidden=hide;
      filters.hidden=!narrow.matches;
      filters.setAttribute('aria-expanded',String(!hide));
      const active=[owner.value,status.value,sort.value].filter(Boolean).length;
      filters.textContent='Filters and sort'+(active?' ('+active+')':'');
    }
    filters.addEventListener('click',()=>{expanded=!expanded;showFilters()});
    narrow.addEventListener('change',showFilters);

    function paintOwners() {
      const familyStock=familyOptions.find(f=>f.name===family.value);
      const owners=familyStock ? familyStock.owners : evidence.owners;
      const shown=owner.value ? [owner.value] : ownerNames;
      get('.catalogue-owners').innerHTML=shown.map(name=>{
        const r=owners[name] || {fleet:0,on:0,available:0,other:0};
        return `<div class="catalogue-owner"><strong>${text(name)}</strong>${family.value?`<small class="catalogue-owner-scope">${text(family.value)}</small>`:''}
          ${stockPills(r,null,true)}
          ${r.other>0?`<small class="catalogue-other">${quantity(r.other,'asset')} in another status</small>`:''}</div>`;
      }).join('');
    }

    function product({group,stock,record,peak}) {
      const label = group.name || group.variant || 'Unnamed tool';
      const photo = group.pic != null && data.pics?.[group.pic];
      const photoLabel=[label,group.picture_reference].filter(Boolean).join(' · ');
      const photoHTML = photo ? `<button type="button" class="catalogue-product-photo" data-photo-set="tools" data-photo-index="${group.pic}" aria-haspopup="dialog" aria-label="${text('Enlarge photo · '+photoLabel)}"><img src="${text(photo)}" loading="lazy" decoding="async" alt="${text(photoLabel)}"></button>` : '';
      const displayOwner = owner.value || Object.keys(record.owners).sort(order.compare).join(' / ') || 'Owner unrecorded';
      const used = model.period && stock.used>0 ? quantity(stock.used,'asset')+' with recorded use' : '';
      const other = stock.other>0 ? display(stock.other)+' in another status' : '';
      const sizeKeys=new Set(group.assets.map(a=>sizeRecords.get(assetDescriptions.get(a.id))));
      const sizeRef=sizeKeys.size===1?[...sizeKeys][0]:null;
      const notes = [used,other].filter(Boolean).map(text).join(' · ');
      return `<article class="catalogue-product" data-variant="${text(group.history_key)}">${photoHTML}
        <div class="catalogue-product-copy"><h4><button type="button" class="catalogue-product-title" data-assets="${text(group.history_key)}" aria-label="${text('View assets for '+label+' · '+displayOwner)}">${text(label)} <span aria-hidden="true" class="catalogue-product-arrow">›</span></button></h4>
        <small>${text([sort.value&&familyName(group),displayOwner,group.variant].filter(Boolean).join(' · '))}</small>${group.picture_reference?'<small class="catalogue-photo-reference">'+text(group.picture_reference)+'</small>':''}</div>
        ${stockPills(stock,peak)}
        ${notes||sizeRef?`<small class="catalogue-product-note">${notes}${notes&&sizeRef?' · ':''}${sizeRef?`<button type="button" class="lk catalogue-report-link" data-open="${text(sizeRef)}">Sizes and stock</button>`:''}</small>`:''}
      </article>`;
    }
    function paint() {
      const words=fold(query.value).trim().split(/\s+/).filter(Boolean);
      const exact=words.length ? matchingAssetKeys(query.value) : null;
      const selected=[];
      for(const variant of variants){
        const stock=owner.value ? variant.record.owners?.[owner.value] : variant.record.total;
        if(!stock || (family.value && familyName(variant.group)!==family.value) ||
           !(exact?variant.assetSearch.some(a=>(!owner.value||a.owner===owner.value) && exact.has(a.id)):
             words.every(word=>variant.search.includes(word) || variant.assetSearch.some(a=>
             (!owner.value||a.owner===owner.value)&&a.terms.includes(word)))))continue;
        if(status.value && !(status.value==='none' ? stock.available===0 : stock[status.value]>0))continue;
        const peaks=variant.group.demand_peak;
        const peak=owner.value?peaks?.owners?.[owner.value]:peaks?.all;
        selected.push({...variant,stock,peak});
      }
      setAnnualScope?.({owner:owner.value,family:family.value,keys:family.value||words.length||status.value?selected.map(row=>row.group.history_key):null});
      const maxPage=Math.max(0,Math.ceil(selected.length/pageSize)-1);
      if(sort.value){
        const rank=v=>sort.value==='on'?v.stock.on:(v.peak?.count??-1);
        selected.sort((a,b)=>rank(b)-rank(a)||order.compare(a.group.name,b.group.name)||order.compare(a.group.history_key,b.group.history_key));
      }
      page=Math.min(page,maxPage);
      const start=page*pageSize,visible=selected.slice(start,start+pageSize);
      const families=new Map();
      for(const row of visible){
        const category=sort.value ? sort.selectedOptions[0].textContent : familyName(row.group);
        if(!families.has(category))families.set(category,[]);
        families.get(category).push(row);
      }
      const field=['on','available','other','used'].includes(status.value)?status.value:'fleet';
      const amount=selected.reduce((n,v)=>n+v.stock[field],0);
      const unit={on:'on hire',available:'available',other:'in another status',used:'with recorded use'};
      const balance=unit[field]?display(amount)+' '+unit[field]:quantity(amount,'asset');
      const period=status.value==='used' && model.period ? ' · Recorded use '+model.period.start.slice(0,10)+' to '+model.period.end.slice(0,10) : '';
      get('#tool-stock-count').textContent=quantity(selected.length,'variant')+' · '+balance+period;
      showFilters();
      results.innerHTML = visible.length ? [...families].map(([name,rows])=>`<section class="catalogue-section" data-family="${text(name)}">
        <h3 class="catalogue-family-head">${text(name)}</h3><div class="catalogue-product-grid">${rows.map(product).join('')}</div></section>`).join('') :
        '<p class="empty">No tools match this selection. <button type="button" data-reset>Clear filters</button></p>';
      pager.hidden=maxPage===0;
      pager.querySelector('[data-page="-1"]').disabled=page===0;
      pager.querySelector('[data-page="1"]').disabled=page===maxPage;
      pager.querySelector('span').textContent=selected.length?`${format.format(start+1)}–${format.format(start+visible.length)} of ${quantity(selected.length,'variant')}`:'';
    }
    function resetPage(){page=0;paint();}
    query.addEventListener('input',resetPage);
    for(const select of [family,owner])select.addEventListener('change',()=>{paintOwners();resetPage()});
    status.addEventListener('change',resetPage);
    sort.addEventListener('change',resetPage);
    host.addEventListener('click',event=>{
      const button=event.target.closest('button');
      if(!button)return;
      if(button.hasAttribute('data-assets')){
        const group=variants.find(v=>v.group.history_key===button.dataset.assets)?.group;
        const exact=query.value.trim().toLowerCase();
        const matching=exact && group ? group.assets.filter(a=>(!owner.value||a.owner===owner.value) &&
          codes(a).some(code=>String(code||'').toLowerCase()===exact)) : [];
        openAssets(owner.value,button.dataset.assets,button,matching.length===1?matching[0].id:undefined);
      }else if(button.hasAttribute('data-page')){
        page+=Number(button.dataset.page);paint();results.focus();
      }else if(button.hasAttribute('data-reset')){
        for(const control of [query,family,owner,status,sort])control.value='';
        paintOwners();resetPage();query.focus();
      }
    });
    paintOwners();paint();
    return true;
  }
  return {mount};
})();
