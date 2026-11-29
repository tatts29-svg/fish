(() => {
  'use strict';
  const view = document.getElementById('v-registers');
  if (!view) return;
  if (/[?&]static/.test(location.search) || !/^https?:$/.test(location.protocol)) {
    view.remove();
    document.querySelector('.ir-tooling-link')?.remove();
    return;
  }
  const get = key => view.querySelector('[data-ir="' + key + '"]');
  const dialog = get('dialog'), detail = get('detail');
  const categories = {electrical:'Electrical test and tag', height:'Height safety', lifting:'Lifting and rigging', other:'Other equipment'};
  const intro = {
    electrical:'Check electrical equipment by its physical mark. The asset scope distinguishes mains equipment from related accessories.',
    height:'Find personal fall protection, rescue gear and related access equipment.',
    lifting:'Check individually identified lifting equipment or register a sling by its physical tag.',
    other:'Inspect individually identified site equipment entered under this category.'
  };
  const states = {overdue:'Overdue', due:'Due today', due_soon:'Due within 30 days', failed:'Failed', withdrawn:'Withdrawn', unrecorded:'No inspection recorded', passed:'Pass recorded'};
  const results = {pass:'Pass',fail:'Fail',withdrawn:'Withdrawn'};
  const buckets = {all:'All equipment',primary:'Primary equipment',related:'Related equipment and accessories'};
  const order = ['failed','withdrawn','overdue','due','due_soon','unrecorded','passed'];
  const perPage = 25;
  let catalog = null, category = 'electrical', currentPage = 0, loadSequence = 0, detailSequence = 0, saving = false;

  function el(tag, text, cls) {
    const node = document.createElement(tag);
    if (text != null) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  }
  function addOption(select, value, label) { select.add(new Option(label,value)); }
  function action(text, handler, secondary = false) {
    const button=el('button',text,secondary?'btn ghost':'btn');
    button.type='button'; button.addEventListener('click',handler); return button;
  }
  function say(key,text,error=false) {
    const node=get(key); node.textContent=text; node.dataset.error=String(error);
  }
  function stamp(iso) {
    if (!iso) return '';
    const match=String(iso).match(/^(\d{4})-(\d{2})-(\d{2})/);
    return match ? match[3]+'/'+match[2]+'/'+match[1] : String(iso);
  }
  function pill(asset) {
    const badge=el('span',states[asset.status] || 'Status unavailable','ir-pill');
    badge.dataset.state=asset.status; return badge;
  }
  function assetName(asset) { return asset.description || asset.physical_ref || asset.source_ref || 'Equipment'; }
  function coatesRental(asset) {
    return /^coates\b/i.test(asset.owner || '') && (String(asset.id).startsWith('rental:') || asset.source==='Rental Stock');
  }
  function identity(asset) {
    const bits=[];
    // On a Coates rental, the SiteIQ item number is the asset number to find on the equipment.
    const coates=coatesRental(asset);
    const main=coates ? asset.source_ref : asset.physical_ref;
    const label=/^coates\b/i.test(asset.owner || '') ? 'Coates asset no.' : /^mmg\b/i.test(asset.owner || '') ? 'MMG asset mark' : 'Asset mark';
    bits.push(main ? label+' '+main : label+' unrecorded');
    if (!coates && asset.source_ref && asset.source_ref!==main) bits.push('Store ref '+asset.source_ref);
    if (asset.barcode && asset.barcode!==main && asset.barcode!==asset.source_ref) bits.push('Scan barcode '+asset.barcode);
    if (asset.serial && asset.serial!==main) bits.push('Serial '+asset.serial);
    return bits.join(' · ');
  }
  async function request(path, payload) {
    const options={headers:{'X-Portal':'1'},cache:'no-store'};
    if (payload) {
      options.method='POST'; options.headers['Content-Type']='application/json'; options.body=JSON.stringify(payload);
    }
    const res=await fetch('/inspections/'+path,options);
    let data;
    try { data=await res.json(); } catch { /* An expired session can return a sign-in page. */ }
    if (!res.ok || !data) {
      if (res.status===401 || res.redirected || !data && res.ok) throw Error('Sign in again to open the equipment registers.');
      throw Error(data?.error || 'The register could not be reached. Try again.');
    }
    return data;
  }
  function drawCategories() {
    get('categories').replaceChildren(...Object.entries(categories)
      .filter(([key])=>key!=='other' || category==='other' || catalog?.assets.some(a=>a.category===key))
      .map(([key,label])=>{
        const button=action(label,()=>{category=key; currentPage=0; get('scope').value='all'; get('stock').open=false; draw();});
        button.className=''; button.setAttribute('aria-pressed',String(key===category)); return button;
      }));
  }
  function textMatch(row,query) {
    if (!query) return true;
    const text=[row.description,row.physical_ref,row.serial,row.source_ref,row.barcode,row.owner,row.location,row.subtype,row.scope,row.latest?.tag].join(' ').toLowerCase();
    return query.split(/\s+/).every(part=>text.includes(part));
  }
  function assetRow(asset) {
    const li=el('li'), button=el('button',null,'ir-open');
    button.type='button'; button.addEventListener('click',()=>openHistory(asset.id));
    const name=el('span',null,'ir-entry');
    name.append(el('strong',assetName(asset)),el('small',identity(asset)));
    const meta=[asset.owner,asset.subtype,asset.in_inventory===false && asset.source!=='site'?'Earlier inventory':''].filter(Boolean);
    if (meta.length) name.append(el('small',meta.join(' · ')));
    const status=el('span',null,'ir-status-col');
    status.append(pill(asset));
    if (asset.latest?.due_on) status.append(el('small','Due '+stamp(asset.latest.due_on)));
    else if (asset.status==='passed') status.append(el('small','Due date unrecorded'));
    button.append(name,status); li.append(button); return li;
  }
  function stockRow(stock) {
    const li=el('li',null,'ir-stock-row'), copy=el('span',null,'ir-entry');
    copy.append(el('strong',assetName(stock)),el('small',[stock.source_ref,stock.owner,stock.available!=null?stock.available+' available':''].filter(Boolean).join(' · ')));
    li.append(copy);
    if (catalog.can_edit && (stock.category==='lifting' || stock.category==='height')) {
      li.append(action('Add physical item',()=>openEnrol(stock),true));
    }
    return li;
  }
  function draw() {
    drawCategories();
    if (!catalog) return;
    const query=get('search').value.trim().toLowerCase(), status=get('filter').value, scope=get('scope').value;
    const assets=catalog.assets.filter(a=>a.category===category);
    const rows=assets.filter(a=>(!status||a.status===status) && (scope==='all'||a.priority===scope) && textMatch(a,query));
    rows.sort((a,b)=>(order.indexOf(a.status)-order.indexOf(b.status)) ||
      (a.latest?.due_on||'').localeCompare(b.latest?.due_on||'') || assetName(a).localeCompare(assetName(b),'en-AU',{numeric:true}) ||
      String(a.physical_ref||a.source_ref||'').localeCompare(String(b.physical_ref||b.source_ref||''),'en-AU',{numeric:true}));
    const totalPages=Math.max(1,Math.ceil(rows.length/perPage));
    currentPage=Math.max(0, Math.min(currentPage,totalPages-1));
    get('title').textContent=categories[category]; get('intro').textContent=intro[category];
    get('content').hidden=false; get('enrol').hidden=!catalog.can_edit;
    get('count').textContent=rows.length===0?'0 matching assets':(currentPage*perPage+1)+'–'+Math.min((currentPage+1)*perPage,rows.length)+' of '+rows.length+' '+(rows.length===1?'asset':'assets');
    get('snapshot').textContent=catalog.as_at?'Inventory snapshot · '+stamp(catalog.as_at):'';
    get('list').replaceChildren(...rows.slice(currentPage*perPage,(currentPage+1)*perPage).map(assetRow));
    if (!rows.length) get('list').append(el('li',assets.length?'No assets match the selected filters.':'No individual assets recorded in this category.','ir-empty'));
    get('pages').hidden=totalPages<=1; get('page').textContent='Page '+(currentPage+1)+' of '+totalPages;
    get('prev').disabled=currentPage===0; get('next').disabled=currentPage+1>=totalPages;
    const stock=(catalog.stock_lines||[]).filter(s=>s.category===category && textMatch(s,query));
    get('stock').hidden=!stock.length; get('stocktitle').textContent='Stock by product · '+stock.length;
    const stockDate=catalog.sales_as_at?'Sales Stock · '+stamp(catalog.sales_as_at)+'. ':'';
    get('stocknote').textContent=stockDate+(category==='electrical'?'Electrical supplies are listed by product and available quantity.':'Stock quantities are recorded by product. Add a physical item using the mark on its tag or engraving.');
    if (stock.length && !assets.length) get('stock').open=true;
    get('stocklist').replaceChildren(...stock.map(stockRow));
  }
  async function load() {
    const seq=++loadSequence;
    get('refresh').disabled=true;
    if (!catalog) say('status','Loading equipment registers…');
    try {
      const data=await request('register');
      if (seq!==loadSequence) return;
      if (!Array.isArray(data.assets)) throw Error('The equipment register could not be read.');
      catalog=data; say('status',data.catalogue_notice || ''); draw();
    } catch (error) {
      if (seq!==loadSequence) return;
      if (catalog) { catalog=null; get('enrol').hidden=true; get('content').hidden=true; }
      say('status',error.message,true);
    } finally { if (seq===loadSequence) get('refresh').disabled=false; }
  }
  function startDialog(title) {
    if (!dialog.open) dialog.showModal();
    document.getElementById('ir-dialog-title').textContent=title;
    detail.replaceChildren(); say('feedback',''); return ++detailSequence;
  }
  function closeDialog() { if (!saving) dialog.close(); }
  async function openHistory(id,notice='') {
    const seq=startDialog('Asset history');
    say('feedback','Loading inspection history…');
    try {
      const data=await request('history?asset_id='+encodeURIComponent(id));
      if (seq!==detailSequence || !dialog.open) return;
      const a=data.asset;
      document.getElementById('ir-dialog-title').textContent=assetName(a);
      detail.append(pill(a),el('p',identity(a),'ir-summary'));
      const meta=[categories[a.category],a.scope,a.owner,a.location].filter(Boolean);
      if (meta.length) detail.append(el('p',meta.join(' · '),'ir-summary'));
      if (data.can_edit) detail.append(action('Record inspection',()=>openInspection(a)));
      detail.append(el('h4','Inspection history','ir-history-title'));
      const history=el('ol',null,'ir-history');
      for (const entry of data.history) {
        const li=el('li');
        li.append(el('strong',(results[entry.result]||entry.result)+' · '+stamp(entry.inspected_on)));
        li.append(el('small',[entry.inspector&&'Inspected by '+entry.inspector,entry.due_on&&'Next due '+stamp(entry.due_on),entry.tag&&'Tag / certificate '+entry.tag].filter(Boolean).join(' · ')));
        if (entry.notes) li.append(el('p',entry.notes)); history.append(li);
      }
      detail.append(data.history.length?history:el('p','No inspection recorded.','ir-summary'));
      say('feedback',notice);
    } catch (error) {
      if (seq===detailSequence && dialog.open) {say('feedback',error.message,true);detail.append(action('Retry',()=>openHistory(id),true));}
    }
  }
  function formField(grid,name,label,type='text',value='',required=false,choices=null) {
    const wrap=el('label',label+(required?' *':''));
    const node=el(choices?'select':type==='textarea'?'textarea':'input');
    if (choices) {
      if (required) addOption(node,'','Select…');
      Object.entries(choices).forEach(([key,caption])=>addOption(node,key,caption));
    } else if (type==='textarea') {node.rows=3;node.maxLength=2000;wrap.classList.add('ir-wide');}
    else { node.type=type; if (type==='text') node.maxLength=200; }
    node.name=name; node.required=required; node.value=value||'';
    wrap.append(node); grid.append(wrap); return node;
  }
  function formShell() {
    const form=el('form'), grid=el('div',null,'ir-form-grid'); form.append(grid); detail.append(form);
    return {form,grid};
  }
  function saveForm(form, route, base, label) {
    const buttons=el('div',null,'ir-form-actions'), submit=el('button',label,'btn');
    submit.type='submit'; buttons.append(submit,action('Cancel',closeDialog,true)); form.append(buttons);
    let intent='',requestId='';
    form.addEventListener('submit',async event=>{
      event.preventDefault(); if (saving) return;
      const fields={...base,...Object.fromEntries(new FormData(form))};
      const serialized=JSON.stringify(fields);
      if (serialized!==intent) {intent=serialized;requestId=crypto.randomUUID();}
      saving=true; get('close').disabled=true; for (const input of form.elements) input.disabled=true;
      say('feedback','Saving…');
      try {
        const response=await request(route,{...fields,request_id:requestId});
        if (fields.category) category=fields.category;
        await load();
        await openHistory(response.asset_id,route==='assets'?'Asset added.':'Inspection recorded.');
      } catch (error) { say('feedback',error.message,true); }
      finally {saving=false;get('close').disabled=false;for (const input of form.elements) input.disabled=false;}
    });
  }
  function openInspection(asset) {
    startDialog('Record inspection');
    detail.append(el('h4',assetName(asset)),el('p',identity(asset),'ir-summary'));
    const {form,grid}=formShell();
    formField(grid,'inspected_on','Inspection date','date','',true);
    formField(grid,'result','Inspection result','select','',true,results);
    formField(grid,'inspector','Inspected by','text','',true);
    formField(grid,'due_on','Next due','date');
    formField(grid,'tag','Tag or certificate reference');
    if (!coatesRental(asset)) formField(grid,'physical_ref',/^coates\b/i.test(asset.owner || '')?'Coates asset no.':'Physical mark or engraving','text',asset.physical_ref);
    formField(grid,'serial','Serial number','text',asset.serial);
    formField(grid,'notes','Notes or follow-up','textarea');
    saveForm(form,'records',{asset_id:asset.id},'Save inspection');
  }
  function openEnrol(stock=null) {
    startDialog('Add a physical asset');
    const {form,grid}=formShell();
    formField(grid,'category','Register','select',stock?.category||category,true,categories);
    formField(grid,'description','Equipment description','text',stock?.description,true);
    const mark=formField(grid,'physical_ref','Individual asset mark or engraving','text','',true);
    formField(grid,'serial','Serial number');
    const owner=formField(grid,'owner','Owner','text',stock?.owner);
    const markLabel=()=>{mark.parentNode.firstChild.textContent=/^coates\b/i.test(owner.value.trim())?'Coates asset no. *':'Individual asset mark or engraving *';};
    owner.addEventListener('input',markLabel); markLabel();
    formField(grid,'location','Location','text',stock?.location);
    formField(grid,'subtype','Equipment type','text',stock?.subtype);
    formField(grid,'source_ref','Store or product reference','text',stock?.source_ref);
    saveForm(form,'assets',{},'Add asset');
  }
  get('enrol').addEventListener('click',()=>openEnrol());
  get('refresh').addEventListener('click',load); get('close').addEventListener('click',closeDialog);
  dialog.addEventListener('cancel',event=>{if(saving) event.preventDefault();});
  dialog.addEventListener('close',()=>{detailSequence++;detail.replaceChildren();say('feedback','');});
  for (const [val,name] of Object.entries({'':'All statuses',...states})) addOption(get('filter'),val,name);
  for (const [val,name] of Object.entries(buckets)) addOption(get('scope'),val,name);
  for (const key of ['search','filter','scope']) get(key).addEventListener(key==='search'?'input':'change',()=>{currentPage=0;draw();});
  get('prev').addEventListener('click',()=>{currentPage--;draw();}); get('next').addEventListener('click',()=>{currentPage++;draw();});
  let active=view.classList.contains('on');
  new MutationObserver(()=>{const open=view.classList.contains('on');if(open!==active){active=open;if(open)load();}})
    .observe(view,{attributes:true,attributeFilter:['class']});
  document.addEventListener('visibilitychange',()=>{if(!document.hidden && active && !dialog.open)load();});
  drawCategories(); if(active)load();
})();
