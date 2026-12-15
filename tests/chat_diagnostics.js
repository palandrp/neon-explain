'use strict';
// Exercise caught failures in the real chat controller; no raw content goes to recorder.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'../static/chat.js'),'utf8');
async function scenario(which){
  const seen=[], input={value:'SECRET CHAT CONTENT',focus(){}}, status={},activity={},detail={};
  const elements={'input':input,'[type=submit]':{},'[data-ex-chat-clear]':{},'.ex-chat-status':status,'.ex-chat-activity':activity,'.ex-chat-detail':detail};
  let watchdog;
  const sandbox={TextEncoder,document:{addEventListener(){},querySelector(){return null}},state:{chat_enabled:true},session:{user:{role:'admin'}},page:'dashboard',explainEpoch:0,explainFollow:which!=='tools',
    DIAGNOSTICS:{call:name=>seen.push(name)},crypto:{getRandomValues(a){a.fill(1);return a}},
    explainChatContext(){if(which==='context')throw Error('SECRET CONTEXT ERROR');return {view:{mode:which==='tools'?'local_preview':'following'}}},
    api(){if(which==='request')return Promise.reject(Error('SECRET NETWORK ERROR'));if(which==='watchdog')return new Promise(()=>{});return Promise.resolve(which==='tools'?{reply:'Explain tools unavailable.',reply_kind:'status',outcome:'tools_unavailable'}:{reply:'SECRET AGENT REPLY',reply_kind:'status'})},
    setInterval(){return 1},clearInterval(){},setTimeout(fn){watchdog=fn;return 2},clearTimeout(){},pollExplain(){},
    panel:{dataset:{},querySelector:s=>elements[s],contains(){return false}}};
  vm.createContext(sandbox);
  vm.runInContext(source+'\nexChatPanel=panel;exChatMessage=()=>{};',sandbox);
  const task=vm.runInContext('exChatSend({preventDefault(){}})',sandbox);
  if(which==='watchdog')watchdog();
  await task;
  const expected={context:'exChatContextFailed',request:'exChatRequestFailed',watchdog:'exChatWatchdog',ok:'exChatComplete',tools:'exChatOutcomeFailed'}[which];
  assert.deepEqual(seen,['exChatSend',expected]);
  assert.equal(status.textContent,which==='ok'?'Ready':which==='tools'?'Tools unavailable':'Error');
  if(which==='tools'){assert.equal(sandbox.explainFollow,false);assert.equal(detail.textContent,'Explain tools unavailable.');}
  assert.equal(input.disabled,false);
  assert.ok(!JSON.stringify(seen).includes('SECRET'));
}
(async()=>{for(const which of ['context','request','watchdog','ok','tools'])await scenario(which);console.log('PASS: fixed diagnostic markers for caught failures and completion');})().catch(e=>{console.error(e);process.exitCode=1});
