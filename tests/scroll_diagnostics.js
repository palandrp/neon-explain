'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
class Target{
  constructor(){this.events={}}
  addEventListener(name,fn){(this.events[name]??=[]).push(fn)}
  fire(name,event={}){for(const fn of this.events[name]??[])fn(event)}
}
class Element extends Target{
  constructor(){super();this.children=[];this.classList={contains:()=>false};this.isConnected=false}
  set innerHTML(html){this.children=[new Element(),new Element(),new Element()]}
  append(el){this.children.push(el);el.parent=this;el.isConnected=true}
  remove(){if(this.parent)this.parent.children=this.parent.children.filter(el=>el!==this);this.isConnected=false}
  setAttribute(){}
  closest(){return null}
  click(){this.fire('click')}
}
const document=new Target(),body=new Element(),grid=new Element(),tile=new Element(),win=new Target();
document.body=body;document.documentElement={scrollHeight:2500};
document.createElement=()=>new Element();document.querySelector=()=>grid;
grid.getBoundingClientRect=()=>({top:100-win.scrollY,width:390,height:2200});
tile.getBoundingClientRect=()=>({top:100-win.scrollY,bottom:800-win.scrollY,height:700});
grid.children=[tile];
win.location={search:''};win.scrollY=0;win.visualViewport=Object.assign(new Target(),{width:390,height:640,offsetTop:0,pageTop:0,scale:1});
let clock=0,id=0,blob,frames=new Map();
const observer=class{observe(){}disconnect(){}};
const sandbox=vm.createContext({document,window:win,Element,MutationObserver:observer,ResizeObserver:observer,
  requestAnimationFrame:fn=>{frames.set(++id,fn);return id},cancelAnimationFrame:id=>frames.delete(id),
  performance:{now:()=>clock},innerWidth:390,innerHeight:640,devicePixelRatio:2,navigator:{maxTouchPoints:5},
  matchMedia:()=>({matches:true}),AbortController,URLSearchParams,Blob,
  URL:{createObjectURL:value=>{blob=value;return 'blob:test'},revokeObjectURL(){}},
  setTimeout:()=>1,clearTimeout(){},session:{product_version:'0.1.32',user:{email:'not-in-trace@example.test'}}});
vm.runInContext(fs.readFileSync('static/scroll-diagnostics.js','utf8'),sandbox);
const trace=vm.runInContext('EXPLAIN_SCROLL_TRACE',sandbox);
function flush(){clock+=16;const pending=[...frames.values()];frames.clear();pending.forEach(fn=>fn())}
(async()=>{
  trace.note('inactive');trace.arm();assert.equal(body.children.length,0);
  win.location.search='?scroll-trace=1';trace.arm();trace.arm();assert.equal(body.children.length,1);
  body.children[0].children[0].click();flush();
  document.fire('touchstart',{touches:[{clientY:300}]});
  document.fire('touchmove',{touches:[{clientY:250}]});
  win.scrollY=400;document.fire('scroll',{target:document});flush();
  win.scrollY=100;win.fire('resize');
  trace.note('layout-fit-start');trace.note('layout-fit-end');flush();
  body.children[0].children[1].click();
  const report=JSON.parse(await blob.text());
  assert.equal(report.kind,'explain-scroll-trace');assert.equal(report.application_version,'0.1.32');
  assert.equal(report.dropped_events,0);
  assert(report.events.some(e=>e.event==='sample'&&e.scroll_y===400&&e.finger_dy===-50));
  assert(report.events.some(e=>e.event==='layout-fit-end'&&e.scroll_y===100));
  assert(!JSON.stringify(report).includes('not-in-trace'));
  assert(!JSON.stringify(report).includes('clientY'));
  assert.equal(body.children.length,1);
  // Discard does not create a download.
  blob=null;body.children[0].children[0].click();
  body.children[0].children[2].click();assert.equal(blob,null);
  console.log('Opt-in scroll diagnostics contracts passed');
})().catch(error=>{console.error(error);process.exitCode=1});
