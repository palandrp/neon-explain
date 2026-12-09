'use strict';
// Exercise the real composer state machine with controllable HTTP promises/timers.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const source=fs.readFileSync(path.join(__dirname,'../static/chat.js'),'utf8');
const flush=()=>new Promise(resolve=>setImmediate(resolve));
function fixture(){
  const input={value:'Show DevOps',disabled:false,focus(){}};
  const submit={}, clear={}, status={}, detail={}, log=[];
  const elements={'input':input,'[type=submit]':submit,'[data-ex-chat-clear]':clear,'.ex-chat-status':status,'.ex-chat-detail':detail};
  const pending=[], timers=new Map();let seq=0;
  const sandbox={TextEncoder,document:{addEventListener(){},querySelector(){return null}},
    state:{chat_enabled:true},session:{user:{role:'admin'}},page:'catalog',explainFollow:true,
    followDisplay:async()=>{},pollExplain(){},
    api(url,body){return new Promise((resolve,reject)=>pending.push({url,body,resolve,reject}))},
    setTimeout(fn,ms){assert.equal(ms,210000);timers.set(++seq,fn);return seq},clearTimeout(id){timers.delete(id)},
    panel:{querySelector:s=>elements[s]},log};
  vm.createContext(sandbox);
  vm.runInContext(source+`\nexChatPanel=panel;exChatOpen=true;exChatMessage=(...args)=>log.push(args);`,sandbox);
  const send=()=>vm.runInContext('exChatSend({preventDefault(){}})',sandbox);
  const expire=()=>{assert.equal(timers.size,1);[...timers.values()][0]()};
  return {input,submit,clear,status,detail,log,pending,timers,send,expire};
}
(async()=>{
  const f=fixture();
  const first=f.send(); await flush();
  assert.equal(f.input.disabled,true);assert.equal(f.submit.disabled,true);
  await f.send();assert.equal(f.pending.length,1);
  f.pending[0].resolve({reply:'Request returned.',reply_kind:'status'});await first;
  assert.equal(f.status.textContent,'Request returned');assert.equal(f.input.disabled,false);
  assert.equal(f.submit.disabled,false);assert.equal(f.clear.disabled,false);assert.equal(f.timers.size,0);
  assert.equal(f.log[1][2],'status');
  f.input.value='Show SRE';const second=f.send();await flush();
  f.pending[1].resolve({reply:'Opened SRE'});await second;
  assert.equal(f.status.textContent,'Reply ready');assert.equal(f.input.disabled,false);
  assert.equal(f.pending[1].body.messages.length,3);
  f.input.value='Show TCP';const third=f.send();await flush();f.expire();await third;
  assert.equal(f.status.textContent,'Error');assert.match(f.detail.textContent,/may still be running/);
  assert.equal(f.input.value,'Show TCP');assert.equal(f.input.disabled,false);assert.equal(f.timers.size,0);
  const count=f.log.length;f.pending[2].resolve({reply:'Late response'});await flush();
  assert.equal(f.log.length,count);assert.equal(f.status.textContent,'Error');
  const fourth=f.send();await flush();f.pending[3].reject(new Error('Gateway unavailable'));await fourth;
  assert.equal(f.input.disabled,false);assert.equal(f.timers.size,0);assert.match(f.detail.textContent,/No automatic retry/);
  console.log('PASS: command receipt, dialogue, duplicate submission, timeout, late completion, HTTP failure');
})().catch(err=>{console.error(err);process.exitCode=1});
