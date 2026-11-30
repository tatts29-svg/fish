(() => {
  'use strict';
  const view = document.getElementById('v-registers');
  if (!view) return;
  if (/[?&]static/.test(location.search) || !/^https?:$/.test(location.protocol)) {
    const sheets=view.querySelector('#v-sds');
    if (sheets) {
      sheets.hidden=false;
      sheets.classList.add('view','pb');
      view.before(sheets);
    }
    view.remove();
    document.querySelector('.ir-tooling-link')?.remove();
    return;
  }
  const get = key => view.querySelector('[data-ir="' + key + '"]');
  const dialog = get('dialog'), detail = get('detail');
  const categories = {electrical:'Electrical test and tag', height:'Height safety', lifting:'Lifting and rigging', radio:'Radios', radio_battery:'Radio batteries', battery:'Battery gear'};
  const intro = {
    electrical:'Mains-connected tools, leads, chargers and electrical protection equipment.',
    height:'Harnesses, lanyards, rescue equipment and access gear.',
    lifting:'Find lifting gear by its physical tag and check sling stock by working load limit and length.',
    radio:'Radio handsets and accessories. Match the serial number to the marking on the unit.',
    radio_battery:'Individual radio battery packs. Match the asset mark to the engraving or label on the pack.',
    battery:'Battery equipment and accessories. Use the physical asset mark to locate the correct unit.'
  };
  const states = {overdue:'Overdue', due:'Due today', due_soon:'Due within 30 days', failed:'Failed', withdrawn:'Withdrawn', unrecorded:'No individual result', passed:'Pass recorded'};
  const evidenceLabels={electrical_test_no:'Electrical test ID', inspection_month:'Inspection month', inspector:'Tested or inspected by', inspection_company:'Inspection company', annual_inspected_on:'Annual inspection date', make:'Make or model', serial:'Serial number in workbook'};
  const results = {pass:'Pass',fail:'Fail',withdrawn:'Withdrawn'};
  const radioLinks={matched:'Linked to register',unlinked:'Inventory link pending',ambiguous:'Multiple inventory matches',conflict:'Review serial numbers'};
  const buckets = {all:'All equipment',primary:'Primary equipment',related:'Related equipment and accessories'};
  const order = ['failed','withdrawn','overdue','due','due_soon','unrecorded','passed'];
  const perPage = 25;
  const inspectionCategories = new Set(['electrical','height','lifting']);
  const requestedCategory=new URLSearchParams(location.search).get('register');
  let category=Object.hasOwn(categories,requestedCategory)?requestedCategory:'electrical';
  let catalog = null, currentPage = 0, loadSequence = 0, detailSequence = 0, saving = false;
  let categoryCounts={},shownCategory='';
  let siteMidnightTimer, nextSiteRefresh=0;
  const tagGuide=get('tag-guide');
  if ('IntersectionObserver' in window) {
    let inView=false;
    const updateMotion=()=>tagGuide.toggleAttribute('data-motion-visible',inView && !document.hidden);
    const observer=new IntersectionObserver(([entry])=>{inView=entry.isIntersecting;updateMotion();});
    observer.observe(tagGuide);
    document.addEventListener('visibilitychange',updateMotion);
  }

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
    return match ? new Intl.DateTimeFormat('en-AU',{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'}).format(new Date(match[0]+'T00:00:00Z')) : String(iso);
  }
  function monthLabel(month) {
    return /^\d{4}-(0[1-9]|1[0-2])$/.test(month) ? new Intl.DateTimeFormat('en-AU',{month:'long',year:'numeric',timeZone:'UTC'}).format(new Date(month+'-01T00:00:00Z')) : month;
  }
  function tagPeriod(month) {
    if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(month)) return;
    const number=Number(month.slice(5));
    return catalog?.tag_periods?.find(period=>period.months.includes(number));
  }
  function setTagColour(node,period) {
    if (!period) return;
    node.dataset.colour=period.name.toLowerCase();
    node.style.setProperty('--ir-tag',period.hex);
  }
  function renderTagCalendar() {
    const siteDate=catalog.site_date, current=tagPeriod(siteDate?.slice(0,7));
    get('tag-date').textContent=siteDate?'Site date · '+stamp(siteDate):'';
    const periods=(catalog.tag_periods || []).map(period=>{
      const item=el('li',null,'ir-tag-period');
      setTagColour(item,period);
      const tag=el('span',period.name,'ir-tag-chip');
      item.append(tag,el('span',period.span,'ir-period-months'));
      if (period===current) {
        item.setAttribute('aria-current','date');
        item.append(el('small','Current','ir-period-current'));
      }
      return item;
    });
    get('tag-year').replaceChildren(...periods);
  }
  function refreshAtSiteMidnight() {
    clearTimeout(siteMidnightTimer);
    if (document.hidden || !isEquipmentOpen()) return;
    // Queensland observes UTC+10 year-round. Only an open register needs the new site date.
    const day=86400000, siteOffset=10*3600000, now=Date.now();
    nextSiteRefresh=now+day-(now+siteOffset)%day+1000;
    siteMidnightTimer=setTimeout(()=>{if (!dialog.open) load();},nextSiteRefresh-now);
  }
  function inCategory(asset) { return (asset.registers || [asset.category]).includes(category); }
  function serialView() { return category==='radio' || category==='battery'; }
  function serialApplicable(asset) {
    if (typeof asset.serial_applicable==='boolean') return asset.serial_applicable;
    return !(asset.registers || [asset.category]).includes('radio_battery') &&
      !['Radio batteries','Power-tool batteries','Disposable batteries'].includes(asset.subtype);
  }
  function workbookFields(row) {
    const fields=row.workbook_evidence || {};
    if (serialApplicable(row) || !Object.hasOwn(fields,'serial')) return fields;
    const {serial,...details}=fields; return details;
  }
  function evidenceValue(key,value) {
    return key==='inspection_month'?monthLabel(value):key==='annual_inspected_on'?stamp(value):value;
  }
  function pill(asset) {
    const badge=el('span',states[asset.status] || 'Status unavailable','ir-pill');
    badge.dataset.state=asset.status; return badge;
  }
  function declaration(d,linkedCount) {
    const box=el('div',null,'ir-declaration');
    const period=tagPeriod(d.month);
    setTagColour(box,period);
    const title=el('div',null,'ir-declaration-title');
    const scope=linkedCount==null?'':' · '+linkedCount+' linked '+(linkedCount===1?'asset':'assets');
    const heading=el('strong',d.label);
    if (period) heading.append(tagChip(period.name));
    title.append(heading,el('small',['Owner declaration',monthLabel(d.month)].filter(Boolean).join(' · ')+scope));
    const facts=el('dl',null,'ir-declaration-facts');
    for (const [label,value] of [['Company',d.company],[d.category==='electrical'?'Electrical tester':'Inspector',d.inspector],['Electrical test ID',d.test_no]]) {
      if (value==null || value==='') continue;
      const item=el('div'); item.append(el('dt',label),el('dd',value)); facts.append(item);
    }
    box.append(title,facts); return box;
  }
  function declaredBadge(asset) {
    const d=asset.coates_declaration, period=tagPeriod(d.month);
    const badge=el('span',period?d.label+' · '+period.name+' tag':d.label,'ir-pill');
    badge.dataset.state='declared';
    setTagColour(badge,period);
    return badge;
  }
  function assetName(asset) { return asset.description || asset.physical_ref || asset.source_ref || 'Equipment'; }
  function productPhoto(item, detailView=false) {
    const frame=el('span',null,'ir-product-photo');
    if (detailView) frame.classList.add('ir-product-photo-detail');
    const thumbnail=item.photo_url;
    const source=detailView && item.photo_detail_url || thumbnail;
    const unavailable=()=>{
      frame.replaceChildren();
      frame.classList.add('ir-photo-missing');
      frame.title='Product photo unavailable';
      frame.setAttribute('role','img');
      frame.setAttribute('aria-label',frame.title);
    };
    if (!source) { unavailable(); return frame; }
    frame.title=item.photo_caption || 'Product reference';
    const image=el('img',null,'ir-product-image');
    image.alt=detailView?'Product reference for '+assetName(item):'';
    image.loading=detailView?'eager':'lazy';
    image.decoding='async';
    image.width=image.height=detailView?104:60;
    image.addEventListener('error',()=>{
      if (thumbnail && image.getAttribute('src')!==thumbnail) image.src=thumbnail;
      else unavailable();
    });
    image.src=source; frame.append(image); return frame;
  }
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
    if (!serialApplicable(asset) && /^mmg\b/i.test(asset.owner || '') && main) return bits[0];
    if (!coates && asset.source_ref && asset.source_ref!==main) bits.push('Store ref '+asset.source_ref);
    if (asset.barcode && asset.barcode!==main && asset.barcode!==asset.source_ref) bits.push('Scan barcode '+asset.barcode);
    if (serialApplicable(asset) && asset.serial && asset.serial!==main) bits.push('Serial '+asset.serial);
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
    const group=get('categories');
    for (const [key,label] of Object.entries(categories)) {
      let button=group.querySelector('[data-category="'+key+'"]');
      if (!button) {
        button=action(label,()=>{
          if(category===key) return;
          category=key; currentPage=0; get('scope').value='all'; get('filter').value=''; get('serialfilter').value=''; get('stock').open=false;
          draw();
          if (catalog && matchMedia('screen and (prefers-reduced-motion: no-preference)').matches) {
            view.querySelector('.ir-overview').animate(
              [{transform:'translateY(4px)',opacity:.65},{transform:'none',opacity:1}],
              {duration:260,easing:'ease-out'}
            );
          }
        });
        button.replaceChildren(el('span',label),el('small',null,'ir-nav-count'));
        button.className=''; button.dataset.category=key; button.setAttribute('aria-label',label); group.append(button);
      }
      button.setAttribute('aria-pressed',String(key===category && !view.hasAttribute('data-ir-sds')));
      const count=button.querySelector('.ir-nav-count'); count.textContent=categoryCounts[key]||''; count.hidden=!count.textContent;
    }
    const selected=group.querySelector('[aria-pressed="true"]');
    if (selected && selected.dataset.category!==shownCategory && group.clientWidth) {
      const left=selected.getBoundingClientRect().left-group.getBoundingClientRect().left;
      if (left<0 || left+selected.offsetWidth>group.clientWidth) group.scrollLeft+=left-(group.clientWidth-selected.offsetWidth)/2;
      shownCategory=selected.dataset.category;
    }
  }
  function countCategories(data) {
    const counts={};
    for(const key of Object.keys(categories)) {
      const includes=row=>(row.registers||[row.category]).includes(key);
      const assets=data.assets.filter(includes).length, products=(data.stock_lines||[]).filter(includes).length;
      counts[key]=assets||!products?assets+' '+(assets===1?'asset':'assets'):products+' '+(products===1?'product':'products');
    }
    return counts;
  }
  function textMatch(row,query) {
    if (!query) return true;
    const text=[row.description,row.physical_ref,serialApplicable(row)?row.serial:'',row.radio_photo?.candidate,row.radio_photo?.serial,row.source_ref,row.barcode,row.owner,row.location,row.subtype,row.scope,row.latest?.tag,...Object.values(workbookFields(row)),...Object.values(row.coates_declaration || {})].join(' ').toLowerCase();
    return query.split(/\s+/).every(part=>text.includes(part));
  }
  function assetRow(asset) {
    const li=el('li'), button=el('button',null,'ir-open');
    button.type='button'; button.addEventListener('click',()=>openHistory(asset.id));
    const name=el('span',null,'ir-entry');
    name.append(el('strong',assetName(asset)),el('small',identity(asset),'ir-identity'));
    const meta=[asset.owner,asset.subtype,asset.in_inventory===false && asset.source!=='site'?'Earlier inventory':''].filter(Boolean);
    if (meta.length) name.append(el('small',meta.join(' · ')));
    const status=el('span',null,'ir-status-col');
    const declared=asset.coates_declaration && asset.status==='unrecorded';
    if (serialView() && serialApplicable(asset)) {
      const photo=asset.radio_photo;
      let label=asset.serial?'Serial recorded':'Serial to add';
      if (photo?.status==='conflict') label='Review serial numbers';
      else if (photo?.candidate && !asset.serial) label='Confirm handset serial';
      else if (photo?.serial && asset.serial) label='Serial from handset label';
      const badge=el('span',label,'ir-pill');
      badge.dataset.state=photo?.status==='conflict'?'due_soon':asset.serial?'documented':'unrecorded';
      if (asset.latest) status.append(pill(asset));
      status.append(badge);
      if (declared) status.append(declaredBadge(asset));
    } else if (!serialApplicable(asset) && asset.status==='unrecorded' && !declared) {
      const mark=el('span',asset.physical_ref?'Asset mark recorded':'Asset mark to add','ir-pill');
      mark.dataset.state=asset.physical_ref?'documented':'unrecorded'; status.append(mark);
    } else {
      status.append(declared?declaredBadge(asset):pill(asset));
      const evidence=workbookFields(asset);
      if (asset.latest?.due_on) status.append(el('small','Due '+stamp(asset.latest.due_on)));
      else if (asset.status==='passed') status.append(el('small','Due date unrecorded'));
      else if (declared) status.append(el('small','Owner declaration · '+monthLabel(asset.coates_declaration.month)));
      else if (evidence.annual_inspected_on) status.append(el('small','Annual inspection · '+stamp(evidence.annual_inspected_on)));
      else if (evidence.electrical_test_no) status.append(el('small','Electrical test ID '+evidence.electrical_test_no));
      else if (evidence.inspection_month) status.append(el('small','Workbook · '+monthLabel(evidence.inspection_month)));
    }
    button.append(productPhoto(asset),name,status); li.append(button); return li;
  }
  function stockRow(stock) {
    const li=el('li',null,'ir-stock-row'), copy=el('span',null,'ir-entry');
    copy.append(el('strong',assetName(stock)),el('small',[stock.source_ref,stock.owner,stock.wll_t!=null?'WLL '+stock.wll_t+' t':'',stock.length_m!=null?stock.length_m+' m':''].filter(Boolean).join(' · ')));
    const quantities=[stock.available!=null?stock.available+' available':'',stock.issued!=null?stock.issued+' issued':''].filter(Boolean);
    if (quantities.length) copy.append(el('small',quantities.join(' · ')));
    else if (stock.workbook_stock_as_at) {
      const recorded=[stock.workbook_available!=null?stock.workbook_available+' available':'',stock.workbook_issued!=null?stock.workbook_issued+' issued':''].filter(Boolean);
      if (recorded.length) copy.append(el('small','Workbook · '+stamp(stock.workbook_stock_as_at)+' · '+recorded.join(' · ')));
    }
    if (stock.photo_url && stock.photo_caption) copy.append(el('small',stock.photo_caption,'ir-photo-caption'));
    li.append(productPhoto(stock),copy);
    if (catalog.can_edit && (stock.category==='lifting' || stock.category==='height')) {
      li.append(action('Add physical item',()=>openEnrol(stock),true));
    }
    return li;
  }
  function metric(label,value,tone,total) {
    const tile=el('div',null,'ir-metric'); tile.dataset.tone=tone;
    tile.append(el('dt',label),el('dd',String(value)));
    if (Number.isFinite(total) && total>0) {
      tile.classList.add('ir-proportion');
      tile.style.setProperty('--ir-fill',(100*value/total)+'%');
      tile.title=value+' of '+total+' · '+label;
    }
    return tile;
  }
  function summary(assets,stock,includeCategoryDeclaration) {
    const metrics=[metric('Individual assets',assets.length,'fleet')];
    const eligible=assets.filter(serialApplicable);
    if(category==='radio_battery' || (category==='battery' && assets.length && !eligible.length)) {
      const marked=assets.filter(asset=>asset.physical_ref).length;
      metrics.push(metric('Asset mark recorded',marked,'documented',assets.length),metric('Asset mark to add',assets.length-marked,'neutral',assets.length));
    } else if(serialView()) {
      const recorded=eligible.filter(asset=>asset.serial).length;
      metrics.push(metric('Serial recorded',recorded,'documented',eligible.length),metric('Serial to add',eligible.length-recorded,'neutral',eligible.length));
      if (eligible.length<assets.length) metrics[0].querySelector('dt').append(el('small',eligible.length+' serial-tracked','ir-metric-note'));
    } else if(!assets.length && stock.length) {
      const known=stock.every(line=>Number.isFinite(line.available));
      metrics.push(metric('Stock lines',stock.length,'documented'),metric('Available units',known?stock.reduce((sum,item)=>sum+item.available,0):'—','neutral'));
    } else {
      const withEvidence=assets.filter(asset=>Object.keys(workbookFields(asset)).length).length;
      if (inspectionCategories.has(category)) {
        metrics.push(metric('Owner-confirmed assets',assets.filter(asset=>asset.coates_declaration || asset.owner_testing).length,'declared',assets.length),metric('With workbook details',withEvidence,'documented',assets.length));
      } else {
        metrics.push(metric('With workbook details',withEvidence,'documented'),metric('With an inspection result',assets.filter(asset=>asset.latest).length,'neutral'));
      }
    }
    get('metrics').replaceChildren(...metrics);
    const linked=assets.filter(asset=>asset.coates_declaration?.category===category);
    const d=linked[0]?.coates_declaration || (includeCategoryDeclaration && catalog.coates_declarations?.[category]);
    const coates=get('coates'); coates.hidden=!d;
    if(d) coates.replaceChildren(declaration(d,linked.length));
    const policy=[...assets,...stock].find(asset=>asset.owner_testing)?.owner_testing;
    const guide=get('guide'); guide.hidden=!policy;
    if (policy) {
      const tag=tagChip(policy.colour);
      const text=el('span',null,'ir-guide-text');
      text.append(el('strong',policy.company+' tests its own gear'),el('small',monthLabel(policy.month)+' site colour. Individual results appear in the asset record.'));
      guide.replaceChildren(tag,text);
    }
  }
  function tagChip(colour) {
    const chip=el('span',colour+' tag','ir-tag-chip');
    chip.dataset.colour=String(colour).toLowerCase();
    setTagColour(chip,catalog?.tag_periods?.find(period=>period.name===colour));
    return chip;
  }
  function radioLinkLabel(reading) {
    if (reading.status==='conflict' && !reading.asset_id) return 'Review inventory match';
    if (reading.status==='matched' && reading.match==='archived_reference') return 'Linked by earlier rental record';
    return radioLinks[reading.status] || 'Inventory link pending';
  }
  function drawRadioLabels(assets,query,owner,status,serial) {
    const section=get('radio-labels'), notice=get('radio-photo-notice');
    section.hidden=true;
    notice.textContent=category==='radio' ? (catalog.radio_photo_notice || '') : '';
    notice.hidden=!notice.textContent;
    if (category!=='radio' || !catalog.radio_photo_records?.length) return;
    const byId=new Map(assets.map(asset=>[asset.id,asset]));
    const readings=catalog.radio_photo_records.filter(reading=>{
      const asset=byId.get(reading.asset_id);
      if ((owner && asset?.owner!==owner) || (status && asset?.status!==status)) return false;
      if (serial && (!asset || (serial==='recorded')!==Boolean(asset.serial))) return false;
      const text=[reading.mark,reading.serial,reading.candidate,reading.recorded_serial,asset?.description].join(' ').toLowerCase();
      return query.split(/\s+/).every(word=>text.includes(word));
    });
    if (!readings.length) return;
    section.hidden=false;
    if (query) section.open=true;
    get('radio-label-title').textContent='Handset label readings · '+readings.length;
    get('radio-label-list').replaceChildren(...readings.map(reading=>{
      const row=el('li',null,'ir-radio-label-row'), identity=el('span',null,'ir-entry');
      identity.append(el('strong',reading.mark),el('small',reading.serial?'Handset serial '+reading.serial:'Provisional reading '+reading.candidate));
      if (reading.recorded_serial && reading.recorded_serial!==reading.serial) identity.append(el('small','Register serial '+reading.recorded_serial));
      const linked=byId.has(reading.asset_id);
      const label=radioLinkLabel(reading);
      const record=linked?action(label,()=>openHistory(reading.asset_id),true):el('small',label);
      row.append(identity,record); return row;
    }));
  }
  function draw() {
    drawCategories();
    if (!catalog) return;
    const assets=catalog.assets.filter(inCategory), allStock=(catalog.stock_lines||[]).filter(inCategory);
    get('tag-guide').hidden=!inspectionCategories.has(category) || !catalog.tag_periods?.length;
    const owners=[...new Set([...assets,...allStock].map(a=>a.owner).filter(Boolean))].sort((a,b)=>a.localeCompare(b,'en-AU'));
    const ownerSelect=get('owner'), selectedOwner=ownerSelect.value;
    ownerSelect.replaceChildren(new Option('All owners',''),...owners.map(name=>new Option(name,name)));
    ownerSelect.value=owners.includes(selectedOwner)?selectedOwner:'';
    const owner=ownerSelect.value, query=get('search').value.trim().toLowerCase(), status=get('filter').value, scope=get('scope').value, serial=get('serialfilter').value;
    drawRadioLabels(assets,query,owner,status,serial);
    const matching=assets.filter(a=>(!owner||a.owner===owner) && (scope==='all'||a.priority===scope) && textMatch(a,query));
    const candidates=matching.filter(a=>!status||a.status===status);
    const rows=candidates.filter(a=>!serial || (serialApplicable(a) && (serial==='recorded')===Boolean(a.serial)));
    const stock=allStock.filter(s=>!serial && !status && (!owner||s.owner===owner) && (scope==='all'||s.priority===scope) && textMatch(s,query));
    rows.sort((a,b)=>(order.indexOf(a.status)-order.indexOf(b.status)) ||
      (a.latest?.due_on||'').localeCompare(b.latest?.due_on||'') || assetName(a).localeCompare(assetName(b),'en-AU',{numeric:true}) ||
      String(a.physical_ref||a.source_ref||'').localeCompare(String(b.physical_ref||b.source_ref||''),'en-AU',{numeric:true}));
    const totalPages=Math.max(1,Math.ceil(rows.length/perPage));
    currentPage=Math.max(0, Math.min(currentPage,totalPages-1));
    get('title').textContent=categories[category]; get('intro').textContent=intro[category];
    get('scopefield').hidden=serialView() || category==='radio_battery' || !assets.some(asset=>asset.priority==='related');
    const showSerial=serialView() && (serial || !candidates.length || candidates.some(serialApplicable));
    get('statusfield').hidden=serialView() || category==='radio_battery'; get('serialfield').hidden=!showSerial;
    get('search').placeholder=category==='radio_battery'?'Asset mark, description or number':'Asset mark, serial, description or number';
    get('reset').hidden=!(owner||query||status||serial||scope!=='all');
    const followUp=get('review'), currentStates=matching.filter(a=>!serial || (serialApplicable(a) && (serial==='recorded')===Boolean(a.serial)));
    const items=['failed','withdrawn','overdue','due','due_soon'].map(key=>{
      const number=currentStates.filter(a=>a.status===key).length;
      if (!number) return null;
      const control=action(states[key]+' · '+number,()=>{get('filter').value=status===key?'':key; currentPage=0; draw(); get('review').querySelector('[data-state="'+key+'"]')?.focus();});
      control.className='ir-pill'; control.dataset.state=key; control.setAttribute('aria-pressed',String(status===key)); return control;
    }).filter(Boolean);
    followUp.hidden=!items.length; followUp.replaceChildren(el('strong','Inspection follow-up'),...items);
    summary(rows,stock,!query && (!owner || /^coates\b/i.test(owner)) && !status && !serial && scope==='all');
    get('content').hidden=false; get('enrol').hidden=!catalog.can_edit;
    get('count').textContent=rows.length===0?'0 matching assets':(currentPage*perPage+1)+'–'+Math.min((currentPage+1)*perPage,rows.length)+' of '+rows.length+' '+(rows.length===1?'asset':'assets');
    const outcomes=rows.filter(asset=>asset.latest).length;
    get('results').textContent=rows.length && inspectionCategories.has(category)?outcomes+' '+(outcomes===1?'asset':'assets')+' with an individual inspection result':'';
    get('snapshot').textContent=catalog.as_at?'Inventory snapshot · '+stamp(catalog.as_at):'';
    get('list').replaceChildren(...rows.slice(currentPage*perPage,(currentPage+1)*perPage).map(assetRow));
    if (!rows.length) get('list').append(el('li',assets.length?'No assets match the selected filters.':'No individual assets recorded in this category.','ir-empty'));
    get('pages').hidden=totalPages<=1; get('page').textContent='Page '+(currentPage+1)+' of '+totalPages;
    get('prev').disabled=currentPage===0; get('next').disabled=currentPage+1>=totalPages;
    get('stock').hidden=!stock.length; get('stocktitle').textContent='Stock by product · '+stock.length;
    const stockDate=catalog.sales_as_at?'Sales Stock · '+stamp(catalog.sales_as_at)+'. ':'';
    const canAddTaggedStock=catalog.can_edit && stock.some(line=>line.category==='height' || line.category==='lifting');
    get('stocknote').textContent=stockDate+'Stock quantities are recorded by product.'+(canAddTaggedStock?' Add a physical item using the mark on its tag or engraving.':'');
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
      catalog=data; renderTagCalendar(); categoryCounts=countCategories(data); say('status',data.catalogue_notice || ''); draw();
    } catch (error) {
      if (seq!==loadSequence) return;
      if (catalog) { catalog=null; categoryCounts={}; drawCategories(); get('enrol').hidden=true; get('content').hidden=true; get('snapshot').textContent=''; }
      say('status',error.message,true);
    } finally {
      if (seq===loadSequence) { get('refresh').disabled=false; refreshAtSiteMidnight(); }
    }
  }
  function startDialog(title) {
    if (!dialog.open) dialog.showModal();
    document.getElementById('ir-dialog-title').textContent=title;
    get('dialog-photo').replaceChildren(); get('dialog-photo').hidden=true;
    get('photo-caption').textContent=''; get('photo-caption').hidden=true;
    detail.replaceChildren(); say('feedback',''); return ++detailSequence;
  }
  function closeDialog() { if (!saving) dialog.close(); }
  function sourceDetails(asset) {
    if (asset.coates_declaration) detail.append(declaration(asset.coates_declaration));
    const values=workbookFields(asset), fields=Object.entries(evidenceLabels).filter(([key])=>values[key]!=null && values[key]!=='');
    if (!fields.length && !asset.owner_testing) return;
    const section=el('section',null,'ir-evidence');
    if (fields.length) {
      section.append(el('h4','Workbook details'));
      const dl=el('dl',null,'ir-facts');
      for(const [key,label] of fields) {
        const item=el('div'); item.append(el('dt',label),el('dd',evidenceValue(key,values[key]))); dl.append(item);
      }
      section.append(dl);
    }
    if (asset.owner_testing) {
      const p=asset.owner_testing, note=el('p',null,'ir-asset-guide');
      note.append(tagChip(p.colour),el('span',p.company+' owner testing · '+monthLabel(p.month)));
      section.append(note);
    }
    detail.append(section);
  }
  async function openHistory(id,notice='') {
    const seq=startDialog('Asset history');
    say('feedback','Loading inspection history…');
    try {
      const data=await request('history?asset_id='+encodeURIComponent(id));
      if (seq!==detailSequence || !dialog.open) return;
      const a=data.asset;
      document.getElementById('ir-dialog-title').textContent=assetName(a);
      const photoSlot=get('dialog-photo'), caption=get('photo-caption');
      photoSlot.replaceChildren(productPhoto(a,true)); photoSlot.hidden=false;
      if (a.photo_url || a.photo_detail_url) {
        caption.textContent=a.photo_caption || 'Product reference';
        caption.hidden=false;
      }
      let lead=pill(a);
      if (a.status==='unrecorded' && a.coates_declaration) lead=declaredBadge(a);
      else if (a.status==='unrecorded' && a.owner_testing) {
        lead=el('span',a.owner_testing.company+' testing confirmed · '+monthLabel(a.owner_testing.month),'ir-pill');
        lead.dataset.state='declared';
      }
      detail.append(lead,el('p',identity(a),'ir-summary'));
      if (a.radio_photo) {
        const reading=a.radio_photo, section=el('section',null,'ir-evidence');
        section.append(el('h4','Handset label'),el('p',reading.serial?'Serial read from photo · '+reading.serial:'Provisional reading · '+reading.candidate,'ir-summary'));
        if (reading.status==='conflict') section.append(el('p','Check the serial against the physical handset.','ir-summary'));
        else if (reading.candidate && !a.serial) section.append(el('p','Confirm the reading on the handset before recording the serial.','ir-summary'));
        detail.append(section);
      }
      const meta=[a.owner,a.subtype||categories[a.category],a.scope,a.location].filter(Boolean);
      if (meta.length) detail.append(el('p',meta.join(' · '),'ir-summary'));
      if (data.can_edit) {
        const actions=el('div',null,'ir-form-actions');
        const editSerial=serialApplicable(a);
        const inspection=action('Record inspection',()=>openInspection(a),serialView() && editSerial);
        actions.append(inspection);
        if (editSerial) {
          const serial=action(a.serial?'Edit serial number':'Add serial number',()=>openSerial(a),!serialView());
          if (serialView()) actions.prepend(serial); else actions.append(serial);
        }
        detail.append(actions);
      }
      sourceDetails(a);
      detail.append(el('h4','Inspection history','ir-history-title'));
      const history=el('ol',null,'ir-history');
      for (const entry of data.history) {
        const li=el('li');
        li.append(el('strong',(results[entry.result]||entry.result)+' · '+stamp(entry.inspected_on)));
        li.append(el('small',[entry.inspector&&'Inspected by '+entry.inspector,entry.due_on&&'Next due '+stamp(entry.due_on),entry.tag&&'Tag / certificate '+entry.tag].filter(Boolean).join(' · ')));
        if (entry.notes) li.append(el('p',entry.notes)); history.append(li);
      }
      detail.append(data.history.length?history:el('p','No individual inspection result recorded.','ir-summary'));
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
        await openHistory(response.asset_id,route==='assets'?'Asset added.':route==='serial'?'Serial number saved.':'Inspection recorded.');
      } catch (error) { say('feedback',error.message,true); }
      finally {saving=false;get('close').disabled=false;for (const input of form.elements) input.disabled=false;}
    });
  }
  function openSerial(asset) {
    startDialog(asset.serial?'Edit serial number':'Add serial number');
    detail.append(el('h4',assetName(asset)),el('p',identity(asset),'ir-summary'));
    const {form,grid}=formShell();
    const input=formField(grid,'serial','Serial number on the equipment','text',asset.serial,true);
    saveForm(form,'serial',{asset_id:asset.id,previous_serial:asset.serial||''},'Save serial number');
    input.focus();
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
    if (serialApplicable(asset)) formField(grid,'serial','Serial number','text',asset.serial);
    formField(grid,'notes','Notes or follow-up','textarea');
    saveForm(form,'records',{asset_id:asset.id},'Save inspection');
  }
  function openEnrol(stock=null) {
    startDialog('Add a physical asset');
    const {form,grid}=formShell();
    formField(grid,'category','Register','select',stock?.category||category,true,categories);
    formField(grid,'description','Equipment description','text',stock?.description,true);
    const mark=formField(grid,'physical_ref','Individual asset mark or engraving','text','',true);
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
  dialog.addEventListener('close',()=>{
    detailSequence++; detail.replaceChildren(); say('feedback','');
    if (nextSiteRefresh && Date.now()>=nextSiteRefresh && !document.hidden && isEquipmentOpen()) load();
  });
  for (const [val,name] of Object.entries({'':'All statuses',...states})) addOption(get('filter'),val,name);
  for (const [val,name] of Object.entries(buckets)) addOption(get('scope'),val,name);
  for (const key of ['search','filter','scope','owner','serialfilter']) get(key).addEventListener(key==='search'?'input':'change',()=>{currentPage=0;draw();});
  get('reset').addEventListener('click',()=>{
    get('search').value=''; get('owner').value=''; get('filter').value=''; get('scope').value='all'; get('serialfilter').value=''; currentPage=0; draw(); get('search').focus();
  });
  get('prev').addEventListener('click',()=>{currentPage--;draw();}); get('next').addEventListener('click',()=>{currentPage++;draw();});
  const isEquipmentOpen=()=>view.classList.contains('on') && !view.hasAttribute('data-ir-sds');
  let active=isEquipmentOpen();
  new MutationObserver(()=>{const open=isEquipmentOpen();if(open!==active){active=open;if(open)load();else clearTimeout(siteMidnightTimer);}})
    .observe(view,{attributes:true,attributeFilter:['class','data-ir-sds']});
  view.addEventListener('register-sheets-change',()=>{shownCategory='';drawCategories();});
  document.addEventListener('visibilitychange',()=>{
    if (document.hidden) clearTimeout(siteMidnightTimer);
    else if (active && !dialog.open) load();
    else if (active && Date.now()<nextSiteRefresh) refreshAtSiteMidnight();
  });
  drawCategories(); if(active)load();
})();
