'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
class Element {
  constructor(name,dataset={},box={left:0,top:0,width:100}){this.name=name;this.dataset=dataset;this.box=box;this.value='';this.listeners={};this.id=name==='input'?'ex-search':''}
  focus(){document.activeElement=this}
  matches(selector){return selector.split(',').includes(this.name)}
  closest(){return null}
  getBoundingClientRect(){return {...this.box,right:this.box.left+this.box.width}}
  addEventListener(name,fn){this.listeners[name]=fn}
  click(){if(this.dataset.nav)navClicks.push(this.dataset.nav)}
}
const input=new Element('input'),follow=new Element('button'),body=new Element('body');
const cards=Array.from({length:6},(_,i)=>new Element('button',{exOpen:'card-'+i},{left:(i%3)*120,top:Math.floor(i/3)*100,width:100}));
body.classList={remove(){},contains(){return false}};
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
  // Browsing locales must not select a document until Enter.
  context.page='dashboard';
  const changes=[],locale=new Element('select'),lookup=document.getElementById;
  locale.id='ex-locale';locale.options=['en','ru','fr'];locale.value='en';locale.selectedIndex=0;
  let list;
  locale.cloneNode=()=>{
    const box=new Element('select');
    box.options=locale.options.map(value=>({value,scrollIntoView(){}}));
    Object.defineProperty(box,'value',{get(){return this.options[this.selectedIndex].value}});
    box.remove=()=>{box.isConnected=false;body.focus()};
    return box;
  };
  locale.after=box=>{list=box;box.isConnected=true};
  document.getElementById=id=>id===locale.id?locale:lookup(id);
  context.selectLocale=el=>changes.push(el.value);
  input.focus();assert.equal(key('l'),false);
  body.focus();dialog=true;assert.equal(key('l'),false);dialog=false;
  assert.equal(key('l',{ctrlKey:true}),false);
  assert.equal(key('l'),true);assert.equal(document.activeElement,list);assert.equal(list.value,'en');
  const browse=k=>{
    const e={key:k,target:list,preventDefault(){this.defaultPrevented=true}};
    list.listeners.keydown(e);listeners.keydown(e);assert.ok(e.defaultPrevented);
  };
  browse('l');assert.equal(list.value,'ru');browse('ArrowDown');assert.equal(list.value,'fr');
  browse('l');assert.equal(list.value,'en');browse('ArrowUp');assert.equal(list.value,'fr');
  browse('Escape');assert.ok(!list.isConnected);assert.equal(locale.value,'en');
  locale.focus();assert.ok(key('l'));browse('l');list.listeners.blur();assert.ok(!list.isConnected);
  assert.deepEqual(changes,[]);
  assert.ok(key('l'));browse('l');browse('Enter');
  assert.deepEqual(changes,['ru']);assert.ok(!list.isConnected);
  console.log('Catalog and locale keyboard contracts passed');
})().catch(error=>{console.error(error);process.exitCode=1});
