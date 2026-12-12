'use strict';
// Exercise the real composer state machine with controllable HTTP promises/timers.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const source=fs.readFileSync(path.join(__dirname,'../static/chat.js'),'utf8');
const flush=()=>new Promise(resolve=>setImmediate(resolve));
function fixture(){
  let reduced=false;
  const input={value:'Show DevOps',disabled:false,focus(){}};
  const submit={}, clear={}, status={}, activity={}, detail={}, log=[];
  const elements={'input':input,'[type=submit]':submit,'[data-ex-chat-clear]':clear,'.ex-chat-status':status,'.ex-chat-activity':activity,'.ex-chat-detail':detail};
  const pending=[], progress=[], intervals=new Map(), timers=new Map();let seq=0;
  const sandbox={TextEncoder,crypto:{getRandomValues(a){a.fill(10);return a}},document:{addEventListener(){},querySelector(){return null}},
    matchMedia:()=>({matches:reduced}),state:{chat_enabled:true},session:{user:{role:'admin'}},page:'catalog',explainFollow:true,explainEpoch:0,
    explainChatContext(){return {context_version:1,viewport:{width:1800,height:900,focus_mode:true},view:{mode:sandbox.explainFollow?'following':'local_preview',document_id:'open-sheet',revision:2}}},
    renderUpdatedSheet(){},pollExplain(){},
    api(url,body){return new Promise((resolve,reject)=>(url.includes('chat-progress')?progress:pending).push({url,body,resolve,reject}))},
    setInterval(fn,ms){assert.ok([1500,3000].includes(ms));intervals.set(++seq,{fn,ms});return seq},clearInterval(id){intervals.delete(id)},
    setTimeout(fn,ms){assert.equal(ms,960000);timers.set(++seq,fn);return seq},clearTimeout(id){timers.delete(id)},
    panel:{dataset:{},querySelector:s=>elements[s]},log};
  vm.createContext(sandbox);
  vm.runInContext(source+`\nexChatPanel=panel;exChatOpen=true;exChatMessage=(...args)=>log.push(args);`,sandbox);
  const send=()=>vm.runInContext('exChatSend({preventDefault(){}})',sandbox);
  const expire=()=>{assert.equal(timers.size,1);[...timers.values()][0]()};
  return {input,submit,clear,status,activity,detail,log,pending,progress,intervals,timers,send,expire,panel:sandbox.panel,
    evaluate:code=>vm.runInContext(code,sandbox),tick:ms=>[...intervals.values()].find(t=>t.ms===ms).fn,
    reduce:value=>{reduced=value},hide:value=>{sandbox.document.hidden=value}};
}
(async()=>{
  const f=fixture();
  // Both pools contain unique printable ASCII values and each shuffled cycle
  // consumes every value exactly once, including when crossing request boundaries.
  f.evaluate(`(()=>{
    if(EX_CHAT_WORDS.length!==100||EX_CHAT_FACES.length!==48||!EX_CHAT_WORDS.includes('arbeiting'))throw Error('Pool size');
    for(const values of [EX_CHAT_WORDS,EX_CHAT_FACES]){
      if(new Set(values).size!==values.length||values.some(v=>!/^[ -~]+$/.test(v)))throw Error('Invalid pool');
      for(const random of [()=>0,()=>.999999]){
        const next=exChatShuffleBag(values,random),seen=new Set();let previous;
        for(let i=0;i<values.length*3;i++){
          if(i%values.length===0)seen.clear();
          const value=next();if(value===previous||seen.has(value))throw Error('Repeated status');
          seen.add(value);previous=value;
        }
      }
    }
    if(EX_CHAT_FACES.some(face=>EX_CHAT_WORDS.some(word=>(face+' '+word+'...').length>24)))throw Error('Status exceeds slot');
  })()`);
  const first=f.send(); await flush();
  assert.equal(f.input.disabled,true);assert.equal(f.submit.disabled,true);
  await f.send();assert.equal(f.pending.length,1);
  assert.equal(f.panel.dataset.busy,'true');assert.match(f.pending[0].body.request_id,/^[0-9a-f]{32}$/);
  assert.equal(f.pending[0].body.context.view.document_id,'open-sheet');
  assert.equal(f.pending[0].body.context.viewport.width,1800);
  assert.equal(f.intervals.size,2);assert.ok(f.activity.textContent);
  const rotate=f.tick(3000),tick=f.tick(1500),initial=f.activity.textContent;
  rotate();assert.notEqual(f.activity.textContent,initial);
  const rotated=f.activity.textContent;
  f.reduce(true);rotate();assert.equal(f.activity.textContent,rotated);
  f.reduce(false);f.hide(true);rotate();assert.equal(f.activity.textContent,rotated);
  f.hide(false);rotate();assert.notEqual(f.activity.textContent,rotated);
  const current=f.activity.textContent;tick();tick();assert.equal(f.progress.length,1);
  f.progress[0].resolve({phase:'tools'});await flush();assert.equal(f.status.textContent,'Using tools');assert.equal(f.activity.title,'The agent is using tools…');assert.equal(f.activity.textContent,current);
  tick();f.progress[1].resolve({phase:'thinking',active:true,elapsed_seconds:240,idle_seconds:3,completed_tools:7});await flush();assert.equal(f.status.textContent,'Thinking');
  assert.match(f.detail.textContent,/7 tool calls completed.*Last progress 3s ago.*240s elapsed/);
  assert.equal(f.timers.size,1);
  tick();
  f.pending[0].resolve({reply:'Ready for your next question.',reply_kind:'status'});await first;
  assert.equal(f.status.textContent,'Ready');assert.equal(f.detail.textContent,'');assert.equal(f.intervals.size,0);assert.equal(f.panel.dataset.busy,'false');assert.equal(f.activity.textContent,'');
  f.progress[2].resolve({phase:'tools'});await flush();assert.equal(f.status.textContent,'Ready');assert.equal(f.input.disabled,false);
  assert.equal(f.submit.disabled,false);assert.equal(f.clear.disabled,false);assert.equal(f.timers.size,0);
  assert.equal(f.log[1][2],'status');
  f.input.value='Show SRE';const second=f.send();await flush();
  f.pending[1].resolve({reply:'Opened SRE'});await second;
  assert.equal(f.status.textContent,'Reply ready');assert.equal(f.input.disabled,false);
  assert.equal(f.pending[1].body.messages.length,3);
  f.input.value='Show TCP';const third=f.send();await flush();f.expire();await third;
  assert.equal(f.status.textContent,'Error');assert.match(f.detail.textContent,/may still be running/);
  assert.equal(f.input.value,'Show TCP');assert.equal(f.input.disabled,false);assert.equal(f.timers.size,0);assert.equal(f.intervals.size,0);assert.equal(f.activity.textContent,'');
  const count=f.log.length;f.pending[2].resolve({reply:'Late response'});await flush();
  assert.equal(f.log.length,count);assert.equal(f.status.textContent,'Error');
  const fourth=f.send();await flush();f.pending[3].reject(new Error('Gateway unavailable'));await fourth;
  assert.equal(f.input.disabled,false);assert.equal(f.timers.size,0);assert.equal(f.intervals.size,0);assert.match(f.detail.textContent,/No automatic retry/);
  const preview=fixture();preview.evaluate("page='dashboard';explainFollow=false");
  const fifth=preview.send();await flush();
  assert.equal(preview.pending[0].body.context.view.mode,'local_preview');
  assert.equal(preview.evaluate('explainFollow'),false);
  preview.evaluate('explainEpoch++'); // User chose another sheet during the request.
  preview.pending[0].resolve({reply:'Ready',reply_kind:'status'});await fifth;
  assert.equal(preview.evaluate('explainFollow'),false);
  preview.input.value='Show another sheet';const sixth=preview.send();await flush();
  preview.pending[1].resolve({reply:'Ready',reply_kind:'status'});await sixth;
  assert.equal(preview.evaluate('explainFollow'),true);
  console.log('PASS: shuffled pools, phase isolation, rotation, reduced motion, hidden view, command receipt, dialogue, duplicate submission, timeout, late completion, HTTP failure, preview snapshot');
})().catch(err=>{console.error(err);process.exitCode=1});
