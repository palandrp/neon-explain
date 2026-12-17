'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
class Element {
  constructor(name,dataset={},box={left:0,top:0,width:100}){this.name=name;this.dataset=dataset;this.box=box;this.value='';this.listeners={};this.id=name==='input'?'ex-search':''}
  focus(){document.activeElement=this}
  matches(selector){return selector.split(',').includes(this.name)}
  closest(){return null}
  getBoundingClientRect(){return this.box}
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
  dialog=true;assert.equal(key('2'),false);dialog=false;
  const editor=new Element('div');editor.isContentEditable=true;editor.focus();
  assert.equal(key('2'),false);
  // Role-specific menu order comes from rendered buttons.
  navs.splice(2,3);
  body.focus();assert.equal(key('3'),true);assert.equal(navClicks.at(-1),'help');
  visible=[];input.focus();assert.equal(key('Tab'),false);assert.equal(key('ArrowDown'),false);
  visible=cards;
  // A pending query is loaded immediately; don't focus a stale card.
  input.value='new';input.listeners.input({target:input});
  assert.equal(key('Tab'),true);await new Promise(resolve=>setImmediate(resolve));
  assert.equal(document.activeElement,cards[0]);
  assert.equal(vm.runInContext('catalogQuery',context),'new');
  console.log('Catalog keyboard contracts passed');
})().catch(error=>{console.error(error);process.exitCode=1});
