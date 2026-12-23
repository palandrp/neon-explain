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
  const submit={}, stop={}, clear={}, status={}, activity={}, detail={}, log=[];
  const elements={'input':input,'[data-ex-chat-stop]':stop,'[type=submit]':submit,'[data-ex-chat-clear]':clear,'.ex-chat-status':status,'.ex-chat-activity':activity,'.ex-chat-detail':detail};
  const pending=[], progress=[], intervals=new Map(), timers=new Map();let seq=0;
  const sandbox={TextEncoder,crypto:{getRandomValues(a){a.fill(++seq);return a}},document:{addEventListener(){},querySelector(){return null}},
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
  return {input,submit,stop,clear,status,activity,detail,log,pending,progress,intervals,timers,send,expire,panel:sandbox.panel,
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
  assert.equal(f.input.disabled,false);assert.equal(f.submit.disabled,false);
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
  const cancelled={reply:'Stopped.',reply_kind:'status',outcome:'cancelled'};
  const fix=fixture();fix.evaluate("page='dashboard'");
  const initialSend=fix.send();await flush();
  assert.equal(fix.stop.hidden,false);assert.equal(fix.input.disabled,false);
  fix.input.value='Use the original language';
  const interrupt=fix.send();await flush();
  assert.equal(fix.pending.length,2);
  assert.equal(fix.pending[1].url,'/api/explain/chat-stop');
  assert.equal(fix.pending[1].body.request_id,fix.pending[0].body.request_id);
  await fix.send();assert.equal(fix.pending.length,2);
  fix.pending[1].resolve({stopped:true});await interrupt;
  assert.equal(fix.pending.length,2); // Wait for the original request to release the slot.
  fix.pending[0].resolve(cancelled);await flush();
  assert.equal(fix.pending.length,3);
  const next=fix.pending[2].body;
  assert.equal(next.previous_id,fix.pending[0].body.request_id);
  assert.notEqual(next.request_id,next.previous_id);
  assert.equal(next.messages[0].content,'Show DevOps');
  assert.equal(next.messages[2].content,'Use the original language');
  fix.pending[2].resolve({reply:'Done',reply_kind:'status',outcome:'changes_recorded'});
  await initialSend;assert.equal(fix.stop.hidden,true);assert.equal(fix.input.value,'');
  assert.equal(fix.intervals.size,0);assert.equal(fix.timers.size,0);
  const stopOnly=fixture(), old=stopOnly.send();
  stopOnly.input.value='Keep my draft';
  const stopped=stopOnly.evaluate('exChatStop()');
  stopOnly.pending[0].resolve(cancelled);await old;
  stopOnly.pending[1].resolve({stopped:true});await stopped;
  assert.equal(stopOnly.input.value,'Keep my draft');assert.equal(stopOnly.pending.length,2);
  assert.equal(stopOnly.status.textContent,'Stopped');
  const late=fixture();late.evaluate("page='dashboard'");
  const sent=late.send();late.input.value='New request';
  const correction=late.send();late.pending[0].resolve({reply:'Completed',reply_kind:'status',outcome:'changes_recorded'});
  await sent;late.pending[1].resolve({stopped:false});await correction;
  assert.equal(late.pending.length,2);assert.equal(late.input.value,'New request');
  const switched=fixture();switched.evaluate("page='dashboard'");
  const original=switched.send();switched.input.value='Another request';
  const follow=switched.send();switched.evaluate('explainEpoch++');
  switched.pending[1].resolve({stopped:true});await follow;
  switched.pending[0].resolve(cancelled);await original;
  assert.equal(switched.pending.length,2);assert.equal(switched.input.value,'Another request');
  console.log('PASS: stop, draft preservation, interrupt and follow up, stale completion and changed view');
  console.log('PASS: shuffled pools, phase isolation, rotation, reduced motion, hidden view, command receipt, dialogue, duplicate submission, timeout, late completion, HTTP failure, preview snapshot');
})().catch(err=>{console.error(err);process.exitCode=1});
