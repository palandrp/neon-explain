'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const listeners={},timers=new Map();
let timerId=0,fits=0;
const window={innerWidth:392,innerHeight:785,addEventListener:(name,fn)=>listeners[name]=fn};
const context=vm.createContext({window,document:{addEventListener(){}},NEON_UI:{},setInterval(){},
  setTimeout:fn=>{timers.set(++timerId,fn);return timerId},clearTimeout:id=>timers.delete(id),
  recordFit:()=>fits++});
vm.runInContext(fs.readFileSync('static/app.js','utf8'),context);
vm.runInContext('fitExplainSheet=()=>recordFit()',context);
function resize(width,height){
  Object.assign(window,{innerWidth:width,innerHeight:height});
  listeners.resize();
}
function flush(){const pending=[...timers.values()];timers.clear();pending.forEach(fn=>fn())}

// Even without an adaptive mount, height-only narrow viewport changes are inert.
resize(392,841);assert.equal(fits,0);
resize(390,841);assert.equal(fits,1);
vm.runInContext('explainLayoutStop=()=>{}',context);
for(const height of [785,841,785,841])resize(390,height);
assert.equal(timers.size,0);assert.equal(fits,1);

// A height-only event must not cancel a pending real width change.
resize(420,841);assert.equal(timers.size,1);
const pending=[...timers.keys()][0];
resize(420,785);assert(timers.has(pending));
flush();assert.equal(fits,2);

// Desktop height budgets still trigger a fit, including crossing responsive thresholds.
resize(1920,1080);flush();assert.equal(fits,3);
resize(1920,850);flush();assert.equal(fits,4);
resize(1200,850);flush();assert.equal(fits,5);
resize(1200,785);assert.equal(timers.size,0);
resize(1201,785);flush();assert.equal(fits,6);
resize(1201,690);flush();assert.equal(fits,7);
// The spatial camera owns resizing, without resetting its world layout.
vm.runInContext('explainCanvas={}',context);
resize(1920,1080);resize(390,844);flush();assert.equal(fits,7);
console.log('Explain viewport resize contracts passed');
