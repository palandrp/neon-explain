"use strict";
const explainEsc = value => esc(String(value??''));
// All document values are validated on the server and escaped here. No executable content in sheets.
let explainRecord = null, explainDisplay = null, explainCatalog = [], explainFollow = true;
let explainPollBusy = false, explainPollFailed = false, explainEpoch = 0;
let catalogSearchTimer, catalogSearchEpoch = 0, catalogOffset=0, catalogQuery="", catalogFocusOnBind=false, catalogArchived=false;
const catalogPageSize=100;
function localeControl(record){
  const d=record.document, locales=record.localizations?.length?record.localizations:[{id:d.id,language:d.language}];
  const options=locales.map(l=>`<option value="${explainEsc(l.id)}" ${l.id===d.id?'selected':''}>${explainEsc(l.language.toUpperCase())}${l.stale?' · stale':''}</option>`).join('');
  return `<span class="ex-locale" title="Presentation language (L)"><label for="ex-locale">Locale</label><select id="ex-locale" aria-label="Presentation language" aria-keyshortcuts="L">${options}</select></span>`;
}
async function selectLocale(select){
  const epoch=++explainEpoch, original=explainRecord?.document.id;
  try{
    const record=await api('/api/explain/document?id='+encodeURIComponent(select.value));
    if(epoch!==explainEpoch||page!=='dashboard')return;
    if(record.archived)throw new Error('Translation is archived.');
    explainRecord=record;explainFollow=false;renderUpdatedSheet();
  }catch(e){if(epoch===explainEpoch&&page==='dashboard'){select.value=original;toast(e.message)}}
}
// Keep the native select for pointer input. A separate listbox owns keyboard
// navigation explicitly, without relying on browser-specific select behavior.
function openLocaleList(select){
  if(!select||select.disabled||!select.options.length||document.getElementById('ex-locale-list'))return;
  const previous=document.activeElement, choices=Array.from(select.options);
  const list=document.createElement('div');
  list.id='ex-locale-list';
  list.tabIndex=0;
  list.setAttribute('role','listbox');
  list.setAttribute('aria-label','Presentation language');
  let index=Math.max(0,select.selectedIndex), closed=false;
  const items=choices.map((option,i)=>{
    const item=document.createElement('div');
    item.id='ex-locale-option-'+i;
    item.setAttribute('role','option');
    item.dataset.localeId=option.value;
    item.textContent=option.textContent;
    list.append(item);
    return item;
  });
  function highlight(){
    items.forEach((item,i)=>item.setAttribute('aria-selected',String(i===index)));
    const item=items[index];
    list.setAttribute('aria-activedescendant',item.id);
    const top=item.offsetTop, bottom=top+item.offsetHeight;
    if(top<list.scrollTop)list.scrollTop=top;
    else if(bottom>list.scrollTop+list.clientHeight)list.scrollTop=bottom-list.clientHeight;
  }
  function close(confirm=false,restore=false){
    if(closed)return;
    // Removing a focused element may synchronously dispatch blur. Finish the
    // selection at most once, even if closing the list triggers another close.
    closed=true;
    const value=choices[index].value;
    list.remove();
    if(restore&&previous!==select&&previous?.isConnected)previous.focus({preventScroll:true});
    if(confirm&&select.isConnected&&value!==select.value){
      select.value=value;
      selectLocale(select);
    }
  }
  list.addEventListener('blur',()=>close());
  list.addEventListener('mousedown',e=>{
    if(e.target.closest('[role="option"]'))e.preventDefault();
  });
  list.addEventListener('click',e=>{
    const next=items.indexOf(e.target.closest('[role="option"]'));
    if(next>=0){index=next;close(true,true)}
  });
  list.addEventListener('keydown',e=>{
    if(e.defaultPrevented||e.isComposing||e.ctrlKey||e.altKey||e.metaKey||e.shiftKey)return;
    const key=e.key.toLowerCase();
    if(!['l','arrowdown','arrowup','enter','escape'].includes(key))return;
    e.preventDefault();e.stopPropagation();
    if(key==='escape'||key==='enter'){close(key==='enter',true);return}
    index=(index+(key==='arrowup'?-1:1)+items.length)%items.length;
    highlight();
  });
  select.after(list);
  list.focus();
  highlight();
}
function bindLocale(){document.getElementById('ex-locale')?.addEventListener('change',e=>selectLocale(e.target))}

function scrollTraceNote(kind){if(typeof EXPLAIN_SCROLL_TRACE!=='undefined')EXPLAIN_SCROLL_TRACE.note(kind)}
function revisionExportControl(){
  return session?.user?.role==='admin'?'<button data-ex-export="1" title="Download a saved document revision">Export JSON</button>':'';
}
async function openRevisionExport(record){
  if(!record||session?.user?.role!=='admin')return;
  const id=record.document.id, viewed=String(record.revision);
  showModal(`<section id="ex-revision-export"><div class="row"><h2>Export revision</h2><button data-close>Close</button></div>
    <p>${explainEsc(id)} · ${explainEsc(record.document.language.toUpperCase())} · r${explainEsc(viewed)}</p>
    <div class="field"><label for="ex-export-revision">Revision</label><select id="ex-export-revision" disabled></select></div>
    <div class="tools"><button type="button" id="ex-export-prev" disabled>Newer</button><button type="button" id="ex-export-next" disabled>Older</button><small id="ex-export-status" role="status">Loading revisions…</small></div>
    <div class="tools"><a id="ex-export-download" class="primary" download hidden>Download JSON</a></div></section>`);
  const panel=document.getElementById('ex-revision-export');
  if(!panel)return;
  const select=panel.querySelector('#ex-export-revision'), prev=panel.querySelector('#ex-export-prev'),
        next=panel.querySelector('#ex-export-next'), status=panel.querySelector('#ex-export-status'),
        download=panel.querySelector('#ex-export-download');
  let offset=0, selected=viewed, count=null;
  const alive=()=>panel.isConnected&&panel.closest('dialog')?.open;
  function updateLink(){
    selected=select.value;
    download.href='/api/explain/export?'+new URLSearchParams({id,revision:selected});
  }
  async function load(target){
    prev.disabled=next.disabled=select.disabled=true;download.hidden=true;download.removeAttribute('href');
    status.textContent='Loading revisions…';
    try{
      const rows=await api('/api/explain/revisions?'+new URLSearchParams({id,offset:String(target)}));
      if(!alive())return;
      const options=rows.map(r=>new Option('r'+r.revision+(String(r.revision)===viewed?' · displayed':'')+
        ' · '+r.created+(r.archived?' · archived':''),String(r.revision)));
      for(const revision of new Set([viewed,selected])){
        if(!options.some(o=>o.value===revision))options.unshift(new Option('r'+revision+(revision===viewed?' · displayed':''),revision));
      }
      select.replaceChildren(...options);select.value=selected;offset=target;count=rows.length;
      status.textContent=rows.length?`${offset+1}–${offset+rows.length} · UTC`:'No further revisions';
    }catch(error){
      if(alive())status.textContent=error.message;
    }finally{
      if(alive()&&count!==null){
        prev.disabled=offset===0;next.disabled=count<catalogPageSize;select.disabled=false;
        updateLink();download.hidden=false;
      }
    }
  }
  select.addEventListener('change',updateLink);
  prev.addEventListener('click',()=>load(Math.max(0,offset-catalogPageSize)));
  next.addEventListener('click',()=>load(offset+catalogPageSize));
  await load(0);
}


function authorLabel(record){return record.author_name?' · '+explainEsc(record.author_name):' · Unassigned author'}
function canDeleteExplanation(record){
  return record&&!record.archived&&(['admin','manager'].includes(session?.user?.role)||(record.owner_id!=null&&record.owner_id===session?.user?.id));
}
function deleteExplanationControl(record){
  return canDeleteExplanation(record)?'<button data-ex-delete="1">Delete</button>':'';
}
function confirmExplanationDelete(record){
  const admin=session?.user?.role==='admin', archived=Boolean(record?.archived);
  if(!canDeleteExplanation(record)&&!(admin&&archived))return;
  const doc=record.document||record,id=doc.id,revision=record.revision;
  const option=admin?`<label class="ex-delete-option"><input id="ex-delete-permanent" type="checkbox"> Permanently delete all revisions and language variants (cannot be undone)</label><p class="muted">Existing backups and audit records are retained.</p>`:'';
  showModal(`<section><div class="row"><h2>Delete explanation?</h2><button data-close>Cancel</button></div><p>${archived?'Permanently remove the archived family':'Remove'} <strong>${explainEsc(doc.title)}</strong> and all its language variants from the catalog? ${archived?'':'Without permanent deletion, saved revisions are retained.'}</p><form id="ex-delete-form">${option}<p class="error"></p><button type="submit" ${archived?'disabled':''}>Delete explanation</button></form></section>`);
  const form=document.getElementById('ex-delete-form');
  const permanent=form?.querySelector('#ex-delete-permanent'), button=form?.querySelector('button');
  permanent?.addEventListener('change',()=>{button.textContent=permanent.checked?'Permanently delete':'Delete explanation';button.disabled=archived&&!permanent.checked});
  form?.addEventListener('submit',async e=>{
    e.preventDefault();
    if(saving||archived&&!permanent?.checked)return;
    saving=true;button.disabled=true;
    const hard=admin&&Boolean(permanent?.checked);
    try{
      await api('/api/explain/delete',{id,expected_revision:revision,permanent:hard});
      form.closest('dialog')?.close();
      explainEpoch++;explainRecord=null;explainFollow=true;
      const message=hard?'Explanation permanently deleted':'Explanation deleted';
      try{
        if(page==='catalog'&&catalogArchived)await loadCatalogPage(catalogQuery,0,++catalogSearchEpoch);
        else await enterPage('catalog');
        toast(message);
      }catch(error){toast(message+'. Refresh to reload the catalog.')}
    }catch(error){form.querySelector('.error').textContent=error.message}
    finally{saving=false;button.disabled=archived&&!permanent?.checked}
  });
}
function explainSheet(record,following=true) {
  if(!record)return `<div id="explain-sheet"><header class="ex-heading"><div><div class="ex-kicker">NEON // EXPLAIN</div><h1>No explanation selected</h1></div><div class="ex-controls"><button data-ex-follow="1" aria-pressed="${following}">${following?'● Following agent':'○ Local preview'}</button><button data-ex-focus="1" aria-keyshortcuts="F" title="Toggle focus (F)">${document.body.classList.contains('ex-focus')?'Exit focus':'Focus view'}</button>${session?.user?.role==='admin'?`<button data-ex-chat="1" aria-keyshortcuts="A" title="Toggle agent chat (A)" aria-controls="ex-chat-panel" aria-expanded="${exChatOpen}">Agent chat</button>`:''}<button data-nav="catalog" aria-keyshortcuts="C" title="Open catalog (C)">Catalog ↗</button></div></header><div class="empty">Open an explanation from the catalog or ask the agent to show one.</div><footer class="ex-footer"><span id="ex-connection">${following?'Following shared display':'Local preview'}</span></footer></div>`;
  const d=record.document;
  return `<div id="explain-sheet" lang="${explainEsc(d.language)}"><header class="ex-heading"><div><div class="ex-kicker">NEON // EXPLAIN <span> / ${explainEsc(d.id)} · r${record.revision}</span>${authorLabel(record)}</div><h1>${explainEsc(d.title)}</h1><p>${explainEsc(d.subtitle)}</p></div><div class="ex-controls">${explainViewControls()}${localeControl(record)}${revisionExportControl()}${deleteExplanationControl(record)}<button data-ex-follow="1" aria-pressed="${following}">${following?'● Following agent':'○ Local preview'}</button><button data-ex-focus="1" aria-keyshortcuts="F" title="Toggle focus (F)">${document.body.classList.contains('ex-focus')?'Exit focus':'Focus view'}</button>${session?.user?.role==='admin'?`<button data-ex-chat="1" aria-keyshortcuts="A" title="Toggle agent chat (A)" aria-controls="ex-chat-panel" aria-expanded="${exChatOpen}">Agent chat</button>`:''}<button data-nav="catalog" aria-keyshortcuts="C" title="Open catalog (C)">Catalog ↗</button></div></header><button class="ex-return" data-ex-return="1" type="button" hidden>← Back to canvas</button><p class="ex-view-error" role="status" hidden>Canvas unavailable. Showing the sheet.</p><div class="ex-grid">${d.tiles.map(NEONVisual.renderTile).join('')}</div><footer class="ex-footer"><span>${d.tiles.length} tiles · Schema v${d.schema_version} · <span id="ex-connection">${explainPollFailed?'Display sync unavailable':following?'Following shared display':'Local preview'}</span></span><details><summary>Sources (${d.sources.length})</summary><ul>${d.sources.map(x=>`<li>${explainEsc(x)}</li>`).join('')}</ul></details></footer></div>`;
}
function catalogRows(list){return list.length?list.map(m=>`<button class="ex-catalog-card" data-ex-open="${explainEsc(m.id)}"><span class="ex-kicker">${explainEsc(m.id)} · r${m.revision}</span><strong>${explainEsc(m.title)}</strong><span>${explainEsc(m.subtitle)}</span><small>${m.tile_count} tiles · ${explainEsc((m.languages||[m.language]).map(l=>l.toUpperCase()).join(' / '))} · ${explainEsc(m.tags.join(' / '))}${authorLabel(m)}</small></button>`).join(''):'<div class="empty">No matching explanations.</div>'}
function catalogPagination(list){return `<div class="tools"><button data-ex-page="prev" ${catalogOffset===0?'disabled':''}>Previous</button><span>${list.length?`${catalogOffset+1}–${catalogOffset+list.length}`:'No results on this page'}</span><button data-ex-page="next" ${list.length<catalogPageSize?'disabled':''}>Next</button></div>`}
function catalogView(){return `<div class="ex-catalog"><div class="tools"><input id="ex-search" type="search" maxlength="200" value="${explainEsc(catalogQuery)}" placeholder="Search document text, titles, tags…" aria-label="Search explanations">${session?.user?.role==='admin'?`<button id="ex-catalog-archive" data-ex-archive="1" aria-pressed="${catalogArchived}">${catalogArchived?'Archived families':'Show archive'}</button>`:''}<button data-ex-follow="1">Follow agent display</button><button data-ex-focus="1" aria-keyshortcuts="F Escape">Exit focus</button></div><div class="ex-catalog-grid" id="ex-catalog-results">${catalogRows(explainCatalog)}</div><div id="ex-catalog-pages">${catalogPagination(explainCatalog)}</div></div>`}
async function loadCatalogPage(q,offset,epoch,archived=catalogArchived){
  const list=await api('/api/explain/catalog?query='+encodeURIComponent(q)+'&offset='+offset+(archived?'&archived=1':''));
  if(epoch!==catalogSearchEpoch||page!=='catalog')return;
  explainCatalog=list;catalogQuery=q;catalogOffset=offset;catalogArchived=archived;
  const archiveButton=document.getElementById('ex-catalog-archive');
  if(archiveButton){archiveButton.setAttribute('aria-pressed',String(archived));archiveButton.textContent=archived?'Archived families':'Show archive'}
  const results=document.getElementById('ex-catalog-results'), pages=document.getElementById('ex-catalog-pages');
  // A delayed search must not drop keyboard focus when it replaces the cards.
  const focused=results?.contains(document.activeElement)?document.activeElement.dataset.exOpen:null;
  if(results)results.innerHTML=catalogRows(list);if(pages)pages.innerHTML=catalogPagination(list);
  if(focused){
    const cards=catalogCards();
    (cards.find(card=>card.dataset.exOpen===focused)||cards[0]||document.getElementById('ex-search'))?.focus();
  }
}
function searchCatalog(input){
  clearTimeout(catalogSearchTimer);
  const epoch=++catalogSearchEpoch,q=input.value;
  catalogSearchTimer=setTimeout(async()=>{
    catalogSearchTimer=null;
    try{await loadCatalogPage(q,0,epoch)}catch(e){if(epoch===catalogSearchEpoch&&document.getElementById('ex-search')===input)toast(e.message)}
  },250);
}
function catalogCards(){return Array.from(document.querySelectorAll('#ex-catalog-results .ex-catalog-card'))}
async function focusFirstCatalogCard(input,tab){
  // Flush a pending search, rather than selecting a card from the previous query.
  if(catalogSearchTimer!=null||input.value!==catalogQuery){
    clearTimeout(catalogSearchTimer);catalogSearchTimer=null;
    try{await loadCatalogPage(input.value,0,++catalogSearchEpoch)}catch(error){toast(error.message);return}
  }
  if(page!=='catalog'||document.activeElement!==input)return;
  const first=catalogCards()[0];
  if(first)first.focus();
  else if(tab)document.querySelector('.ex-catalog [data-ex-follow]')?.focus();
}
// Enter the catalog grid from its visual edges, including incomplete last rows.
function catalogEdgeCard(key){
  const positions=catalogCards().map(card=>({card,rect:card.getBoundingClientRect()}));
  if(!positions.length)return null;
  const topRow=key==='ArrowRight';
  const edge=(topRow?Math.min:Math.max)(...positions.map(item=>item.rect.top));
  const row=positions.filter(item=>Math.abs(item.rect.top-edge)<=1);
  const rightmost=key==='ArrowLeft';
  row.sort((a,b)=>rightmost?b.rect.right-a.rect.right:a.rect.left-b.rect.left);
  return row[0]?.card;
}
async function focusCatalogEdge(input,key,originalFocus){
  // A click outside search can leave a pending filtered result. Use the
  // updated page, but never take focus from a subsequent user interaction.
  let epoch=catalogSearchEpoch;
  if(catalogSearchTimer!=null||input.value!==catalogQuery){
    clearTimeout(catalogSearchTimer);catalogSearchTimer=null;
    epoch=++catalogSearchEpoch;
    try{await loadCatalogPage(input.value,0,epoch)}catch(error){if(epoch===catalogSearchEpoch)toast(error.message);return}
  }
  if(epoch!==catalogSearchEpoch||page!=='catalog'||document.activeElement!==originalFocus||document.querySelector('dialog[open]'))return;
  catalogEdgeCard(key)?.focus();
}
function catalogKeydown(e,editable){
  const input=document.getElementById('ex-search'), target=e.target;
  // Keep native Escape-to-clear and typing in the search field.
  const exitSearch=e.key==='Escape'&&target===input&&!input.value&&document.body.classList.contains('ex-focus');
  if(!e.repeat&&(exitSearch||(!editable&&e.key.toLowerCase()==='f'))){
    e.preventDefault();NEON_UI.action({exFocus:'1'});return true;
  }
  if(target===input&&(e.key==='Tab'||e.key==='ArrowDown')){
    if(!catalogCards().length&&input.value===catalogQuery&&!catalogSearchTimer)return false;
    e.preventDefault();
    if(!e.repeat)focusFirstCatalogCard(input,e.key==='Tab');
    return true;
  }
  const cards=catalogCards(),index=cards.indexOf(target);
  if(!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key))return false;
  if(index<0){
    if(editable||!input)return false;
    if(e.key==='ArrowDown'){e.preventDefault();input.focus();return true}
    if(!cards.length&&catalogSearchTimer==null&&input.value===catalogQuery)return false;
    e.preventDefault();
    if(!e.repeat)focusCatalogEdge(input,e.key,document.activeElement);
    return true;
  }
  e.preventDefault();
  if(e.key==='ArrowLeft'||e.key==='ArrowRight'){
    cards[index+(e.key==='ArrowLeft'?-1:1)]?.focus();
    return true;
  }
  // Use real card positions so Up/Down follows the responsive grid, not a
  // fixed desktop column count. At the first row, Up returns to search.
  const rect=target.getBoundingClientRect(),center=rect.left+rect.width/2;
  const direction=e.key==='ArrowUp'?-1:1;
  const candidates=cards.map(card=>({card,rect:card.getBoundingClientRect()}))
    .filter(item=>direction*(item.rect.top-rect.top)>1);
  if(!candidates.length){if(direction<0)input?.focus();return true}
  const row=Math.min(...candidates.map(item=>Math.abs(item.rect.top-rect.top)));
  candidates.filter(item=>Math.abs(Math.abs(item.rect.top-rect.top)-row)<=1)
    .sort((a,b)=>Math.abs(a.rect.left+a.rect.width/2-center)-Math.abs(b.rect.left+b.rect.width/2-center))[0]?.card.focus();
  return true;
}
async function followDisplay(){const epoch=++explainEpoch;const active=await api('/api/explain/active');if(epoch!==explainEpoch)return;explainFollow=true;explainRecord=active.explanation;explainDisplay=active.display;explainPollFailed=false;await enterPage('dashboard')}
// The available sheet budget includes its heading/footer, not the entire monitor.
function explainAvailableHeight(sheet){
  const clearance=session?.user?.role==='admin'?54:12;
  return window.innerHeight-sheet.getBoundingClientRect().top-window.scrollY-clearance;
}
function explainChatContext(){
  const sheet=document.getElementById('explain-sheet');
  if(!sheet)throw new Error('Open the Explain display before sending.');
  const dimension=value=>Math.max(1,Math.min(16384,Math.floor(value)));
  return {context_version:1,viewport:{width:dimension(sheet.clientWidth),height:dimension(explainAvailableHeight(sheet)),
    focus_mode:document.body.classList.contains('ex-focus')},view:{mode:explainFollow?'following':'local_preview',
    document_id:explainRecord?.document.id??null,revision:explainRecord?.revision??null}};
}
// View preferences are local to this browser. The reading override and camera
// belong to a single document revision and never change the shared display.
const explainViewKey='neon.explain.view';
let explainViewPreference=null, explainReading=false, explainSavedView=null, explainViewDocument=null;
let explainLayoutStop=null, explainLayoutWatch=null, explainResizeTimer=null, explainCanvas=null;
let explainPrinting=false, explainCanvasFailed=false;
function preferredExplainView(){
  if(explainViewPreference)return explainViewPreference;
  const query=new URLSearchParams(window.location?.search||'').get('spatial');
  if(query==='1'||query==='0')return explainViewPreference=query==='1'?'canvas':'sheet';
  try{
    const saved=window.localStorage.getItem(explainViewKey);
    if(saved==='canvas'||saved==='sheet')return explainViewPreference=saved;
  }catch{} // Storage may be disabled.
  return explainViewPreference=window.innerWidth<=760?'sheet':'canvas';
}
function explainViewControls(){
  if(typeof NEONSpatialCanvas==='undefined')return '';
  return '<span class="ex-view-switch" role="group" aria-label="Explanation view">'+
    '<button type="button" data-ex-view="sheet" aria-pressed="false">Sheet</button>'+
    '<button type="button" data-ex-view="canvas" aria-pressed="false">Canvas</button></span>';
}
function updateExplainViewControls(sheet,reading=explainReading){
  const group=sheet.querySelector('.ex-view-switch');
  if(!group)return;
  group.hidden=reading;
  const back=sheet.querySelector('[data-ex-return]');
  back.hidden=!reading;
  const active=explainCanvas?'canvas':'sheet';
  for(const b of group.querySelectorAll('button'))b.setAttribute('aria-pressed',String(b.dataset.exView===active));
}
function switchExplainView(mode){
  if(page!=='dashboard'||!explainRecord||explainPrinting||!['sheet','canvas'].includes(mode))return;
  const previous=preferredExplainView();
  const retry=explainCanvasFailed;
  explainCanvasFailed=false;explainReading=false;explainViewPreference=mode;
  if(retry||Boolean(explainCanvas)!==(mode==='canvas'))fitExplainSheet();
  if(mode==='canvas'&&!explainCanvas){explainViewPreference=previous;return}
  try{window.localStorage.setItem(explainViewKey,mode)}catch{}
}
function readExplainCloud(index){
  if(!explainCanvas||explainPrinting)return;
  explainReading=true;
  fitExplainSheet();
  const back=document.querySelector('#explain-sheet [data-ex-return]');
  back?.focus({preventScroll:true});
  const tile=Number.isInteger(index)?document.querySelector('#explain-sheet .ex-grid')?.children[index]:null;
  (tile||back)?.scrollIntoView({block:'start'});
}
function returnToExplainCanvas(){
  if(!explainReading||explainPrinting)return;
  explainReading=false;fitExplainSheet();
  explainCanvas?.focusViewport?.();
}
function stopExplainLayout(){
  scrollTraceNote("layout-stop");
  clearTimeout(explainResizeTimer);explainResizeTimer=null;
  explainLayoutWatch?.disconnect();explainLayoutWatch=null;
  if(explainCanvas)explainSavedView=explainCanvas.getView();
  const stop=explainLayoutStop;explainLayoutStop=null;explainCanvas=null;stop?.();
}
// The host owns the document controls. Only their measured clearances cross
// the canvas boundary, including after a locale or viewport change.
function prepareCanvasHost(sheet){
  const heading=sheet.querySelector('.ex-heading'),footer=sheet.querySelector('.ex-footer');
  const measure=()=>{
    sheet.style.setProperty('--neon-canvas-top',Math.ceil(heading.getBoundingClientRect().height)+'px');
    sheet.style.setProperty('--ex-footer-height',Math.ceil(footer.getBoundingClientRect().height)+'px');
  };
  const observer=new ResizeObserver(measure);
  sheet.classList.add('ex-canvas-host');
  observer.observe(heading,{box:'border-box'});
  observer.observe(footer,{box:'border-box'});
  measure();
  return ()=>{
    observer.disconnect();
    sheet.classList.remove('ex-canvas-host');
    sheet.style.removeProperty('--neon-canvas-top');
    sheet.style.removeProperty('--ex-footer-height');
  };
}
function mountExplainLayout(grid,spatial){
  if(!grid?.isConnected||!grid.children.length||explainPrinting||matchMedia('print').matches)return false;
  try{
    if(spatial){
      const fill=NEONSpatialCanvas.supportsFill===true;
      const release=fill?prepareCanvasHost(grid.parentElement):null;
      explainLayoutStop=release;
      explainCanvas=NEONSpatialCanvas.mount(grid,{fill,
        initialView:explainSavedView,onRead:readExplainCloud,
        onError(error){
          if(!grid.isConnected)return;
          stopExplainLayout();explainSavedView=null;
          showExplainSheetFallback(grid,error);
        }
      });
      const stop=explainCanvas.stop;
      explainLayoutStop=()=>{try{stop()}finally{release?.()}};
    }else{
      if(typeof NEONSheetLayout==='undefined'||typeof NEONJointLayout==='undefined')return false;
      explainLayoutStop=NEONSheetLayout.observe(grid,{jointPlanner:NEONJointLayout.compose});
    }
    // Core can replace its entire shell (including About) without a product hook.
    const watch=new MutationObserver(()=>{
      if(!grid.isConnected&&explainLayoutWatch===watch)stopExplainLayout();
    });
    explainLayoutWatch=watch;
    for(let el=grid.parentElement;el;el=el.parentElement)watch.observe(el,{childList:true});
    return true;
  }catch(error){
    stopExplainLayout();
    if(spatial)throw error;
    console.warn('Adaptive Visual layout unavailable.',error);return false;
  }
}
function showExplainSheetFallback(grid,error){
  const sheet=grid.closest('#explain-sheet');
  if(!sheet)return;
  explainCanvasFailed=true;
  console.warn('Spatial Visual layout unavailable.',error);
  fitExplainTypography();mountExplainLayout(grid,false);updateExplainViewControls(sheet);
  const message=sheet.querySelector('.ex-view-error');
  if(message)message.hidden=false;
}
function fitExplainSheet(){
  scrollTraceNote("layout-fit-start");
  try{
    stopExplainLayout();
    const sheet=document.getElementById('explain-sheet');
    if(!sheet||explainPrinting||matchMedia('print').matches)return;
    const key=explainRecord?JSON.stringify([explainRecord.document.id,explainRecord.revision]):null;
    if(key!==explainViewDocument){
      explainViewDocument=key;explainSavedView=null;explainReading=false;explainCanvasFailed=false;
    }
    const grid=sheet.querySelector('.ex-grid');
    if(!grid){fitExplainTypography();return}
    const message=sheet.querySelector('.ex-view-error');
    if(message)message.hidden=!explainCanvasFailed;
    if(typeof NEONSpatialCanvas!=='undefined'&&!explainCanvasFailed&&!explainReading&&preferredExplainView()==='canvas'){
      sheet.style.setProperty('--ex-scale','1');
      try{
        if(mountExplainLayout(grid,true)){updateExplainViewControls(sheet);return}
      }catch(error){explainSavedView=null;showExplainSheetFallback(grid,error);return}
    }
    // Measure both entry paths with the same header. The temporary return
    // button must not reduce the sheet's type scale or change tile widths.
    const restoreFocus=explainReading&&document.activeElement?.matches('[data-ex-return]');
    updateExplainViewControls(sheet,false);
    try{fitExplainTypography()}finally{
      if(explainReading)updateExplainViewControls(sheet);
      if(restoreFocus)sheet.querySelector('[data-ex-return]')?.focus({preventScroll:true});
    }
    mountExplainLayout(grid,false);
  }finally{scrollTraceNote("layout-fit-end")}
}
// Use spare viewport height for typography; never shrink below the normal layout.
function fitExplainTypography(){
  const sheet=document.getElementById('explain-sheet');
  if(!sheet)return;
  const set=scale=>sheet.style.setProperty('--ex-scale',String(scale));
  set(1);
  if(!sheet.querySelector('.ex-grid')||!matchMedia('(min-width:1201px) and (min-height:700px)').matches||matchMedia('print').matches)return;
  const available=explainAvailableHeight(sheet);
  const fits=()=>sheet.getBoundingClientRect().height<=available&&sheet.scrollWidth<=sheet.clientWidth+1;
  if(!fits())return;
  let low=1,high=Math.max(1.8,Math.min(2.4,window.innerHeight/900));
  set(high);
  if(fits())return;
  for(let i=0;i<9;i++){
    const mid=(low+high)/2;set(mid);
    if(fits())low=mid;else high=mid;
  }
  set(low);
}
let explainViewportWidth=window.innerWidth;
window.addEventListener('resize',()=>{
  const width=window.innerWidth, widthChanged=width!==explainViewportWidth;
  explainViewportWidth=width;
  if(explainCanvas||explainPrinting)return;
  // Narrow sheets have no viewport-height typography budget. Mobile browser
  // chrome can change the height during scrolling without changing their layout.
  if(!widthChanged&&width<=1200)return;
  if(!explainLayoutStop){fitExplainSheet();return}
  // Visual handles live resizing; only recompute the host font budget after it settles.
  clearTimeout(explainResizeTimer);explainResizeTimer=setTimeout(fitExplainSheet,150);
});
window.addEventListener('beforeprint',()=>{
  explainPrinting=true;stopExplainLayout();document.getElementById('explain-sheet')?.style.removeProperty('--ex-scale');
});
window.addEventListener('afterprint',()=>{explainPrinting=false;fitExplainSheet()});
document.fonts?.ready.then(()=>{if(!explainCanvas)fitExplainSheet()});
function renderUpdatedSheet(){
  scrollTraceNote("sheet-replace");
  stopExplainLayout();
  const active=document.activeElement;
  const key=active?.matches('.ex-controls button')?Object.keys(active.dataset)[0]:null;
  const view=active?.dataset?.exView;
  const localeFocused=active?.id==='ex-locale';
  const sheet=document.getElementById('explain-sheet');
  if(sheet){sheet.outerHTML=explainSheet(explainRecord,explainFollow);bindLocale();fitExplainSheet()}else renderView();
  if(localeFocused)document.getElementById('ex-locale')?.focus({preventScroll:true});
  if(key)document.querySelectorAll('.ex-controls button').forEach(button=>{
    if(Object.hasOwn(button.dataset,key)&&(!view||button.dataset.exView===view))button.focus({preventScroll:true});
  });
}
async function pollExplain(){
  if(explainPollBusy||!session?.user||page!=='dashboard'||!explainFollow||document.hidden)return;
  const epoch=explainEpoch; explainPollBusy=true;
  try{
    const marker=await api('/api/explain/display');
    if(epoch!==explainEpoch||page!=='dashboard'||!explainFollow)return;
    if(marker.id!==(explainRecord?.document.id??null)||marker.revision!==(explainRecord?.revision??null)||marker.display_revision!==explainDisplay?.display_revision||JSON.stringify(marker.localization_revision)!==JSON.stringify(explainDisplay?.localization_revision)){
      const active=await api('/api/explain/active');
      if(epoch!==explainEpoch||page!=='dashboard'||!explainFollow)return;
      explainRecord=active.explanation;explainDisplay=active.display;explainPollFailed=false;renderUpdatedSheet();
    }
    explainPollFailed=false;
  }catch(e){explainPollFailed=true}finally{explainPollBusy=false;const el=document.getElementById('ex-connection');if(el)el.textContent=explainPollFailed?'Display sync unavailable · retrying':explainFollow?'Following shared display':'Local preview'}
}
Object.assign(NEON_UI,{
  nav: role=>role==='admin'?['dashboard','catalog','audit']:['dashboard','catalog'],
  onLoad(){explainEpoch++;explainCatalog=state.catalog||[];explainDisplay=state.display;if(explainFollow||!explainRecord)explainRecord=state.explanation},
  views:()=>{stopExplainLayout();return {dashboard:()=>explainSheet(explainRecord,explainFollow),catalog:catalogView}},
  breadcrumb: p=>p==='dashboard'?'VISUAL REFERENCE':p==='catalog'?'KNOWLEDGE CATALOG':'SYSTEM',
  async enter(p){
    const epoch=++catalogSearchEpoch;clearTimeout(catalogSearchTimer);catalogSearchTimer=null;explainEpoch++;
    catalogFocusOnBind=p==='catalog';
    if(p!=='dashboard')explainReading=false;
    if(p!=='dashboard'&&p!=='catalog')document.body.classList.remove('ex-focus');
    if(p==='catalog'){
      await loadCatalogPage('',0,epoch,false);
    }
  },
  bind(p){
    if(p==='dashboard'){fitExplainSheet();bindLocale();exChatMount();if(session?.user?.role==='admin'&&typeof EXPLAIN_SCROLL_TRACE!=='undefined')EXPLAIN_SCROLL_TRACE.arm();}
    if(p==='catalog'){
      const input=document.getElementById('ex-search');
      input?.addEventListener('input',e=>searchCatalog(e.target));
      if(catalogFocusOnBind){catalogFocusOnBind=false;input?.focus()}
    }
  },
  async action(d){
    if(d.exView){switchExplainView(d.exView);return}
    if(d.exReturn){returnToExplainCanvas();return}
    if(d.exDelete){await confirmExplanationDelete(explainRecord);return}
    if(d.exExport){await openRevisionExport(explainRecord);return}
    if(d.exChat){exChatToggle(!exChatOpen);return}
    if(Object.hasOwn(d,'exChatHistory')){exChatHistoryToggle(!exChatHistoryOpen);return}
    if(Object.hasOwn(d,'exChatHistoryClose')){exChatCloseHistory();return}
    if(Object.hasOwn(d,'exChatClose')){exChatToggle(false);return}
    if(Object.hasOwn(d,'exChatClear')){exChatClear();return}
    if(d.exArchive&&session?.user?.role==='admin'){
      clearTimeout(catalogSearchTimer);catalogSearchTimer=null;
      const q=document.getElementById('ex-search')?.value??catalogQuery;
      await loadCatalogPage(q,0,++catalogSearchEpoch,!catalogArchived);return
    }
    if(d.exPage){clearTimeout(catalogSearchTimer);catalogSearchTimer=null;const epoch=++catalogSearchEpoch;const q=document.getElementById('ex-search')?.value??catalogQuery;const offset=q===catalogQuery?Math.max(0,catalogOffset+(d.exPage==='next'?catalogPageSize:-catalogPageSize)):0;await loadCatalogPage(q,offset,epoch);return}
    if(d.exOpen&&catalogArchived&&page==='catalog'){
      const record=explainCatalog.find(r=>r.id===d.exOpen);
      if(record)confirmExplanationDelete(record);return
    }
    if(d.exOpen){const epoch=++explainEpoch;const record=await api('/api/explain/document?id='+encodeURIComponent(d.exOpen));if(epoch!==explainEpoch)return;explainRecord=record;explainFollow=false;await enterPage('dashboard')}
    if(d.exFollow){if(page==='dashboard'&&explainFollow){explainEpoch++;explainFollow=false;renderView()}else await followDisplay()}
    if(d.exFocus){document.body.classList.toggle('ex-focus');if(page==='dashboard')renderView()}
  }
});
setInterval(pollExplain,2000);
document.addEventListener('keydown',e=>{
  if(e.defaultPrevented||e.isComposing||e.ctrlKey||e.altKey||e.metaKey||e.shiftKey||!session?.user||document.querySelector('dialog[open]'))return;
  const editable=[e.target,document.activeElement].some(el=>el instanceof Element&&
    (el.matches('input,textarea,select')||el.isContentEditable||el.closest('[role="textbox"],#ex-locale-list')));
  if(page==='catalog'&&catalogKeydown(e,editable))return;
  if(e.repeat)return;
  if(e.key==='Escape'&&document.body.classList.contains('ex-focus')&&!editable){
    e.preventDefault();document.body.classList.remove('ex-focus');if(page==='dashboard')renderView();return;
  }
  const key=e.key.toLowerCase();
  if(page==='dashboard'&&key==='l'&&(!editable||e.target.id==='ex-locale')){
    const select=document.getElementById('ex-locale');
    if(select){e.preventDefault();openLocaleList(select)}
    return;
  }
  if(editable)return;
  if(/^[1-9]$/.test(key)){
    const button=document.querySelectorAll('.side .nav button[data-nav]')[Number(key)-1];
    if(button){e.preventDefault();button.click()}
    return;
  }
  if(page==='dashboard'&&key==='f'){e.preventDefault();NEON_UI.action({exFocus:'1'})}
  else if(page==='dashboard'&&key==='a'&&session.user.role==='admin'){e.preventDefault();exChatToggle(!exChatOpen)}
  else if((page==='dashboard'||page==='catalog')&&(key==='c'||key==='/')){
    e.preventDefault();if(page==='catalog')document.getElementById('ex-search')?.focus();
    else enterPage('catalog').catch(e=>toast(e.message));
  }
});
