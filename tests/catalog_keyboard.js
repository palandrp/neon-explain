'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
class Element {
  constructor(name,dataset={},box={left:0,top:0,width:100}){this.name=name;this.dataset=dataset;this.box=box;this.value='';this.listeners={};this.id=name==='input'?'ex-search':''}
  focus(){document.activeElement=this}
  blur(){if(document.activeElement===this)body.focus()}
  matches(selector){return selector.split(',').includes(this.name)}
  closest(){return null}
  getBoundingClientRect(){return {...this.box,right:this.box.left+this.box.width}}
  addEventListener(name,fn){this.listeners[name]=fn}
  click(){if(this.dataset.nav)navClicks.push(this.dataset.nav)}
}
const input=new Element('input'),follow=new Element('button'),body=new Element('body');
const cards=Array.from({length:6},(_,i)=>new Element('button',{exOpen:'card-'+i},{left:(i%3)*120,top:Math.floor(i/3)*100,width:100}));
const classes=new Set();
body.classList={remove:name=>classes.delete(name),contains:name=>classes.has(name),
  toggle(name){if(!classes.delete(name))classes.add(name)}};
const navClicks=[],navs=['dashboard','catalog','audit','users','diagnostics','help'].map(nav=>new Element('button',{nav}));
let visible=cards,dialog=false;
const listeners={},results={contains:el=>visible.includes(el),innerHTML:''},pages={innerHTML:''};
const document={body,activeElement:body,
  getElementById:id=>({'ex-search':input,'ex-catalog-results':results,'ex-catalog-pages':pages}[id]),
  querySelector:s=>s==='dialog[open]'?(dialog?{}:null):s.includes('data-ex-follow')?follow:null,
  querySelectorAll:s=>s.includes('ex-catalog-results')?visible:s.includes('.side .nav')?navs:[],
  addEventListener:(name,fn)=>listeners[name]=fn};
const context=vm.createContext({document,Element,NEON_UI:{},session:{user:{role:'admin'}},state:{},page:'catalog',
  window:{addEventListener(){}},setInterval(){},setTimeout,clearTimeout,esc:String,toast:msg=>{throw Error(msg)},
  api:async()=>cards.map((card,i)=>({id:card.dataset.exOpen,title:'Card '+i,revision:1,subtitle:'Topic',tile_count:1,language:'en',tags:[]}))});
vm.runInContext(fs.readFileSync('static/app.js','utf8'),context);
function key(k,opts={}){
  const event={target:document.activeElement,key:k,preventDefault(){this.defaultPrevented=true},...opts};
  listeners.keydown(event);
  return Boolean(event.defaultPrevented);
}
(async()=>{
  // Bind focuses search only on entry.
  await context.NEON_UI.enter('catalog');context.NEON_UI.bind('catalog');
  assert.equal(document.activeElement,input);
  assert.equal(key('/'),false); // Keep slash available for normal search input.
  body.focus();assert.equal(key('/'),true);assert.equal(document.activeElement,input);
  // Switching cards must preserve the workspace mode through both page entries.
  context.enterPage=async p=>{context.page=p;await context.NEON_UI.enter(p);body.focus()};
  context.renderView=()=>body.focus();
  await context.enterPage('dashboard');
  const focused=()=>classes.has('ex-focus');
  assert.ok(key('f'));assert.ok(focused());
  for(const card of [cards[0],cards[1]]){
    await context.enterPage('catalog');context.NEON_UI.bind('catalog');
    assert.ok(focused());assert.equal(document.activeElement,input);assert.equal(key('f'),false);
    await context.NEON_UI.action(card.dataset);
    assert.equal(context.page,'dashboard');assert.ok(focused());
  }
  await context.enterPage('catalog');context.NEON_UI.bind('catalog');
  // Escape leaves search without clearing it. Only the next press exits focus view.
  input.value='query';
  assert.ok(key('Escape'));assert.equal(document.activeElement,body);
  assert.equal(input.value,'query');assert.ok(focused());
  assert.ok(key('Escape'));assert.ok(!focused());assert.equal(input.value,'query');
  input.value='';
  cards[0].focus();assert.ok(key('f'));assert.ok(focused());assert.equal(document.activeElement,cards[0]);
  await context.enterPage('audit');assert.ok(!focused());
  await context.enterPage('catalog');context.NEON_UI.bind('catalog');assert.ok(!focused());
  assert.equal(document.activeElement,input);
  assert.ok(key('Escape'));assert.equal(document.activeElement,body);assert.ok(!focused());
  // Directional entry when nothing in the catalog has focus.
  for(const [direction,expected] of [['ArrowDown',input],['ArrowUp',cards[3]],
      ['ArrowRight',cards[0]],['ArrowLeft',cards[5]]]){
    body.focus();assert.equal(key(direction),true);assert.equal(document.activeElement,expected);
  }
  // A partial last row uses its actual left/right edges, not the full grid width.
  visible=cards.slice(0,5);
  body.focus();assert.equal(key('ArrowUp'),true);assert.equal(document.activeElement,cards[3]);
  body.focus();assert.equal(key('ArrowLeft'),true);assert.equal(document.activeElement,cards[4]);
  follow.focus();assert.equal(key('ArrowRight'),true);assert.equal(document.activeElement,cards[0]);
  // Geometry, not array order, determines the visual entry points.
  visible=[cards[4],cards[2],cards[3],cards[0],cards[1]];
  body.focus();assert.equal(key('ArrowRight'),true);assert.equal(document.activeElement,cards[0]);
  body.focus();assert.equal(key('ArrowLeft'),true);assert.equal(document.activeElement,cards[4]);
  // A single-column mobile layout and one-result page.
  const originalBoxes=cards.map(card=>card.box);
  cards.forEach((card,i)=>card.box={left:0,top:i*100,width:100});
  visible=cards;
  for(const [direction,expected] of [['ArrowUp',cards[5]],['ArrowLeft',cards[5]],['ArrowRight',cards[0]]]){
    body.focus();assert.equal(key(direction),true);assert.equal(document.activeElement,expected);
  }
  visible=[cards[2]];
  for(const direction of ['ArrowUp','ArrowLeft','ArrowRight']){
    body.focus();assert.equal(key(direction),true);assert.equal(document.activeElement,cards[2]);
  }
  cards.forEach((card,i)=>card.box=originalBoxes[i]);visible=cards;
  input.focus();
  for(const direction of ['ArrowLeft','ArrowRight','ArrowUp']){
    assert.equal(key(direction),false);assert.equal(document.activeElement,input);
  }
  assert.equal(key('1'),false);assert.deepEqual(navClicks,[]);
  assert.equal(key('Tab'),true);assert.equal(document.activeElement,cards[0]);
  assert.equal(key('ArrowRight'),true);assert.equal(document.activeElement,cards[1]);
  assert.equal(key('ArrowDown'),true);assert.equal(document.activeElement,cards[4]);
  assert.equal(key('ArrowUp',{repeat:true}),true);assert.equal(document.activeElement,cards[1]);
  assert.equal(key('ArrowUp'),true);assert.equal(document.activeElement,input);
  assert.equal(key('ArrowDown'),true);assert.equal(document.activeElement,cards[0]);
  assert.equal(key('3'),true);assert.deepEqual(navClicks,['audit']);
  assert.equal(key('6'),true);assert.deepEqual(navClicks,['audit','help']);
  assert.equal(key('9'),false);
  assert.equal(key('1',{ctrlKey:true}),false);
  dialog=true;body.focus();assert.equal(key('2'),false);assert.equal(key('ArrowRight'),false);dialog=false;
  const editor=new Element('div');editor.isContentEditable=true;editor.focus();
  assert.equal(key('2'),false);assert.equal(key('ArrowLeft'),false);assert.equal(document.activeElement,editor);
  const select=new Element('select');select.focus();assert.equal(key('ArrowDown'),false);assert.equal(document.activeElement,select);
  // Role-specific menu order comes from rendered buttons.
  navs.splice(2,3);
  body.focus();assert.equal(key('3'),true);assert.equal(navClicks.at(-1),'help');
  visible=[];input.focus();assert.equal(key('Tab'),false);assert.equal(key('ArrowDown'),false);
  body.focus();assert.equal(key('ArrowUp'),false);assert.equal(key('ArrowLeft'),false);assert.equal(key('ArrowRight'),false);
  assert.equal(key('ArrowDown'),true);assert.equal(document.activeElement,input);
  visible=cards;
  // A pending query is loaded immediately; don't focus a stale card.
  input.value='new';input.listeners.input({target:input});
  assert.equal(key('Tab'),true);await new Promise(resolve=>setImmediate(resolve));
  assert.equal(document.activeElement,cards[0]);
  assert.equal(vm.runInContext('catalogQuery',context),'new');
  // When focus leaves search before its debounce fires, wait for the new
  // results rather than entering a stale grid.
  input.focus();input.value='filtered';input.listeners.input({target:input});
  body.focus();visible=cards.slice(0,4);
  assert.equal(key('ArrowLeft'),true);assert.equal(document.activeElement,body);
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(document.activeElement,cards[3]);assert.equal(vm.runInContext('catalogQuery',context),'filtered');
  // Do not steal focus if the user has moved while an edge search is pending.
  input.focus();input.value='second';input.listeners.input({target:input});body.focus();
  assert.equal(key('ArrowRight'),true);input.focus();
  await new Promise(resolve=>setImmediate(resolve));assert.equal(document.activeElement,input);
  // A newer directional entry supersedes an older in-flight search.
  const originalApi=context.api, resolvers=[];
  context.api=()=>new Promise(resolve=>resolvers.push(resolve));
  input.value='third';input.listeners.input({target:input});body.focus();
  assert.equal(key('ArrowUp'),true);assert.equal(key('ArrowRight'),true);
  assert.equal(resolvers.length,2);
  resolvers[0]([]);await new Promise(resolve=>setImmediate(resolve));
  assert.equal(document.activeElement,body);
  resolvers[1](await originalApi());await new Promise(resolve=>setImmediate(resolve));
  assert.equal(document.activeElement,cards[0]);context.api=originalApi;
  // Exercise the actual selection request and state update. A browser can
  // dispatch blur synchronously while a focused element is being removed.
  context.page='dashboard';
  const changes=[],locale=new Element('select'),lookup=document.getElementById;
  locale.id='ex-locale';locale.isConnected=true;
  locale.options=['en','ru','fr'].map(value=>({value,textContent:value.toUpperCase()}));
  locale.selectedIndex=0;
  Object.defineProperty(locale,'value',{
    get(){return this.options[this.selectedIndex].value},
    set(value){this.selectedIndex=this.options.findIndex(option=>option.value===value)}
  });
  let list, rendered=0;
  document.createElement=name=>{
    const el=new Element(name);
    el.children=[];el.attributes={};el.scrollTop=0;el.clientHeight=100;
    el.offsetTop=0;el.offsetHeight=20;
    el.append=child=>el.children.push(child);
    el.setAttribute=(key,value)=>el.attributes[key]=value;
    el.closest=selector=>selector==='[role="option"]'&&el.attributes.role==='option'?el:
      selector.includes('#ex-locale-list')&&el.attributes.role==='listbox'?el:null;
    el.remove=()=>{
      assert.ok(!el.removing,'Repeated removal of the locale list');
      el.removing=true;
      if(document.activeElement===el)el.listeners.blur?.();
      el.isConnected=false;body.focus();
    };
    return el;
  };
  locale.after=box=>{list=box;box.isConnected=true};
  document.getElementById=id=>id===locale.id?locale:id==='ex-locale-list'&&list?.isConnected?list:lookup(id);
  context.api=async path=>{
    const id=decodeURIComponent(path.split('=')[1]);
    assert.ok(path.startsWith('/api/explain/document?id='));
    changes.push(id);
    return {document:{id,language:id}};
  };
  context.renderUpdatedSheet=()=>{rendered++};
  vm.runInContext("explainRecord={document:{id:'en',language:'en'}};explainFollow=true",context);
  const current=()=>vm.runInContext('explainRecord.document.id',context);
  const following=()=>vm.runInContext('explainFollow',context);
  const selected=()=>{
    const items=list.children.filter(el=>el.attributes['aria-selected']==='true');
    assert.equal(items.length,1);
    assert.equal(list.attributes['aria-activedescendant'],items[0].id);
    return items[0].dataset.localeId;
  };
  const browse=k=>{
    const e={key:k,target:list,preventDefault(){this.defaultPrevented=true},stopPropagation(){this.stopped=true}};
    list.listeners.keydown(e);
    if(!e.stopped)listeners.keydown(e);
    assert.ok(e.defaultPrevented&&e.stopped);
  };
  const settle=()=>new Promise(resolve=>setImmediate(resolve));
  input.focus();assert.equal(key('l'),false);
  body.focus();dialog=true;assert.equal(key('l'),false);dialog=false;
  assert.equal(key('l',{ctrlKey:true}),false);
  assert.ok(key('l'));assert.equal(document.activeElement,list);assert.equal(selected(),'en');
  browse('l');assert.equal(selected(),'ru');browse('ArrowDown');assert.equal(selected(),'fr');
  browse('l');assert.equal(selected(),'en');browse('ArrowUp');assert.equal(selected(),'fr');
  assert.deepEqual(changes,[]);assert.ok(following());
  browse('Escape');assert.ok(!list.isConnected);assert.equal(locale.value,'en');
  assert.equal(current(),'en');assert.ok(following());
  // Reopen immediately after Escape and commit the next language.
  assert.ok(key('l'));assert.equal(document.activeElement,list);assert.equal(selected(),'en');
  browse('l');assert.equal(selected(),'ru');browse('Enter');
  await settle();
  assert.deepEqual(changes,['ru']);assert.ok(!list.isConnected);
  assert.equal(locale.value,'ru');assert.equal(current(),'ru');assert.equal(rendered,1);assert.ok(!following());
  // Blur (including Tab) cancels. An unchanged selection is also a no-op.
  locale.focus();assert.ok(key('l'));browse('l');list.listeners.blur();assert.ok(!list.isConnected);
  assert.ok(key('l'));assert.equal(selected(),'ru');browse('Enter');await settle();
  assert.deepEqual(changes,['ru']);assert.equal(rendered,1);
  // Pointer selection in the keyboard list uses the same single commit path.
  assert.ok(key('l'));list.listeners.click({target:list.children[0]});await settle();
  assert.deepEqual(changes,['ru','en']);assert.equal(current(),'en');assert.equal(rendered,2);
  // The original native select is still bound for pointer/touch changes.
  context.bindLocale();locale.value='fr';locale.listeners.change({target:locale});await settle();
  assert.deepEqual(changes,['ru','en','fr']);assert.equal(current(),'fr');assert.equal(rendered,3);
  console.log('Catalog and locale keyboard contracts passed');
})().catch(error=>{console.error(error);process.exitCode=1});
