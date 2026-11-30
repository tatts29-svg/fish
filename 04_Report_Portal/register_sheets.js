// Runs inside the dashboard's section router, with its original SDS initialiser and search index.
const siteRegisters=document.getElementById('v-registers');
const sheetsPane=document.getElementById('v-sds');
const registerCategories=siteRegisters?.querySelector('[data-ir="categories"]');
let sheetsButton, restoringRegister=false;

function setSheetsOpen(open) {
  if (!sheetsPane || siteRegisters.hasAttribute('data-ir-sds')===open) return;
  siteRegisters.toggleAttribute('data-ir-sds',open);
  sheetsPane.hidden=!open;
  sheetsPane.classList.toggle('on',open);
  sheetsButton.setAttribute('aria-pressed',String(open));
  siteRegisters.dispatchEvent(new Event('register-sheets-change'));
  if (open) prepareView(sheetsPane);
}

function registerAddress(url, replace) {
  if (url.href===location.href) return;
  try { history[replace?'replaceState':'pushState'](null,'',url); }
  catch { location.hash=url.hash; }
}

if (sheetsPane && registerCategories) {
  sheetsButton=document.createElement('button');
  sheetsButton.type='button';
  sheetsButton.dataset.category='sds';
  sheetsButton.setAttribute('aria-label','Safety data sheets');
  sheetsButton.setAttribute('aria-controls','v-sds');
  sheetsButton.setAttribute('aria-pressed','false');
  const label=document.createElement('span'), count=document.createElement('span');
  label.textContent='Safety data sheets';
  count.className='ir-nav-count';
  count.textContent=fmt(sdsRecords.length);
  count.title=sdsRecords.length===1?'1 registered product':fmt(sdsRecords.length)+' registered products';
  sheetsButton.append(label,count);
  const electrical=registerCategories.querySelector('[data-category="electrical"]');
  if (electrical) electrical.after(sheetsButton);
  else registerCategories.prepend(sheetsButton);
  registerCategories.addEventListener('click',event=>{
    const button=event.target.closest('button[data-category]');
    if (!button || restoringRegister) return;
    if (button===sheetsButton) { show('sds'); return; }
    const url=new URL(location.href);
    url.searchParams.set('register',button.dataset.category);
    url.hash='registers';
    registerAddress(url,false);
    setSheetsOpen(false);
  });
  // Back/Forward between categories can change only the query, leaving #registers intact.
  addEventListener('popstate',()=>{
    if (location.hash==='#registers' || location.hash==='#sds') show(location.hash.slice(1),true);
  });
}

function show(id,quiet=false) {
  if (!siteRegisters) return showReportSection(id,quiet);
  const url=new URL(location.href);
  if (url.searchParams.get('register')==='other') {
    url.searchParams.set('register','electrical');
    if (!url.hash) { url.hash='registers'; id='registers'; }
    registerAddress(url,true);
  }
  const category=url.searchParams.get('register');
  const legacy=id==='sds', registers=legacy || id==='registers' || (quiet && !url.hash && category==='sds');
  const opening=Boolean(sheetsPane && registers && (legacy || category==='sds'));
  if (registers) {
    if (opening) {
      url.searchParams.set('register','sds');
      url.hash='registers';
      registerAddress(url,quiet);
    } else if (sheetsPane && quiet) {
      const button=[...registerCategories.querySelectorAll('button[data-category]')].find(b=>b.dataset.category===(category||'electrical'));
      if (button && button!==sheetsButton && button.getAttribute('aria-pressed')!=='true') {
        restoringRegister=true;
        try { button.click(); } finally { restoringRegister=false; }
      }
    }
    setSheetsOpen(opening);
    return showReportSection('registers',quiet);
  }
  if (category==='sds' && tabFor.has(id)) {
    url.searchParams.delete('register'); url.hash=id;
    registerAddress(url,quiet);
  }
  setSheetsOpen(false);
  return showReportSection(id,quiet);
}
