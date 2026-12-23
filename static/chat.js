"use strict";
// Keep the composer and transcript outside the sheet subtree.
let exChatPanel=null, exChatOpen=false, exChatBusy=false, exChatHistory=[], exChatHistoryOpen=false;
let exChatRun=null, exChatPrevious=null;
// Server owns inactivity decisions. Browser is a final safety net (15 min server
// budget plus request/connection/delivery grace); it does not cancel agent work.
const EX_CHAT_WAIT_MS=960000;
class ExChatWatchdogError extends Error {}
// Fixed function markers, never the message, draft, exception text or DOM.
function exChatDiag(name){if(typeof DIAGNOSTICS!=='undefined')DIAGNOSTICS.call(name)}
async function exChatWait(promise){
  let timer;
  try{
    return await Promise.race([promise,new Promise((_,reject)=>{
      timer=setTimeout(()=>reject(new ExChatWatchdogError('Agent response deadline exceeded. The agent may still be running; check the shared display before retrying.')),EX_CHAT_WAIT_MS);
    })]);
  }finally{clearTimeout(timer)}
}
// Progress is optional: no retry or change to the command if polling fails.
function exChatRequestId(){
  if(!globalThis.crypto?.getRandomValues)return null;
  return Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,'0')).join('');
}
function exChatWatchProgress(id){
  if(!id)return ()=>{};
  let stopped=false, pending=false, last='';
  const phases={waiting:['Waiting for the agent…','Working'],thinking:['The agent is thinking…','Thinking'],tools:['The agent is using tools…','Using tools'],working:['The agent is working…','Working']};
  const timer=setInterval(async()=>{
    if(stopped||pending||document.hidden)return;
    pending=true;
    try{
      const result=await api('/api/explain/chat-progress?id='+id);
      if(!stopped&&!exChatRun?.stopping&&state.chat_enabled&&Object.hasOwn(phases,result.phase)){
        const [message,short]=phases[result.phase];
        const counts=result.active===true&&[result.elapsed_seconds,result.idle_seconds,result.completed_tools].every(n=>Number.isSafeInteger(n)&&n>=0);
        const detail=counts?`${message} · ${result.completed_tools} tool calls completed · Last progress ${result.idle_seconds}s ago · ${result.elapsed_seconds}s elapsed`:message;
        if(last!==detail){last=detail;exChatStatus(detail,short)}
      }
    }catch(error){/* A failed activity probe must not affect the running request. */}
    finally{pending=false}
  },1500);
  return ()=>{stopped=true;clearInterval(timer)};
}

// Decorative activity only; the gateway phase remains in the accessible status,
// tooltip and history. Shuffle separate bags so short requests also get variety.
const EX_CHAT_FACE_MS=3000;
const EX_CHAT_FACES=Object.freeze([
  '(o_o)','(^_^)','(-_-)','(>_<)','(O_O)','(._.)','(u_u)','(n_n)',
  '(x_x)','(z_z)','(T_T)','(Q_Q)','(V_V)','(U_U)','(X_X)','(0_0)',
  '(o_O)','(O_o)','(^_~)','(~_^)','(-_o)','(o_-)','(>_o)','(o_<)',
  '(+_+)','(*_*)','(=_=)','(@_@)','(#_#)','($_$)','(?_?)','(!_!)',
  '(^.^)','(o.o)','(-.-)','(>.<)','(u.u)','(x.x)','(o~o)','(^-^)',
  '(o-v)','(v-o)','(o3o)','(^3^)','(=^=)','(o=o)','(oWo)','(^w^)',
]);
const EX_CHAT_WORDS=Object.freeze([
  'processing','squidding','cubaturing','crunching','arbeiting',
  'pondering','pixelating','neuroning','scheming','untangling',
  'tinkering','sprocketing','blooping','beepbooping','grokking',
  'brainstorming','noodling','doodling','whirring','humming',
  'juggling','simmering','brewing','percolating','marinating',
  'synthesizing','calibrating','calculating','tabulating','iterating',
  'vectorizing','matrixing','tensoring','bitshifting','bytesizing',
  'compiling','linking','parsing','tokenizing','buffering',
  'stacking','heaping','hashing','caching','paging',
  'pinging','ponging','packeting','routing','handshaking',
  'orchestrating','scheduling','balancing','multiplexing','sharding',
  'kubing','poddering','containering','dockering','helmcrafting',
  'packetcraft','meshcrafting','graphing','charting','tiling',
  'diagramming','mapping','plotting','sketching','outlining',
  'weaving','stitching','folding','unfolding','origamiing',
  'triangulating','squaring','circling','spiraling','tessellating',
  'quantizing','qubiting','photoning','orbiting','gravitating',
  'cosmicing','stargazing','wormholing','teleporting','timewarping',
  'octopusing','tentacling','jellyfishing','krakening','penguining',
  'hamstering','roboting','wizarding','alchemying','braincrafting',
]);
function exChatShuffleBag(values,random=Math.random){
  let bag=[],last;
  return ()=>{
    if(!bag.length){
      bag=[...values];
      for(let i=bag.length-1;i>0;i--){const j=Math.floor(random()*(i+1));[bag[i],bag[j]]=[bag[j],bag[i]]}
      // Avoid an immediate repeat across two shuffled cycles.
      if(bag.length>1&&bag.at(-1)===last){[bag[0],bag[bag.length-1]]=[bag[bag.length-1],bag[0]]}
    }
    return last=bag.pop();
  };
}
const exChatNextFace=exChatShuffleBag(EX_CHAT_FACES),exChatNextWord=exChatShuffleBag(EX_CHAT_WORDS);
function exChatStartActivity(){
  const activity=exChatPanel.querySelector('.ex-chat-activity');
  const draw=()=>{activity.textContent=exChatNextFace()+' '+exChatNextWord()};
  draw();
  const timer=setInterval(()=>{
    if(document.hidden||!exChatOpen||exChatPanel.isConnected===false||!state.chat_enabled||
      globalThis.matchMedia?.('(prefers-reduced-motion: reduce)').matches)return;
    draw();
  },EX_CHAT_FACE_MS);
  return ()=>{clearInterval(timer);activity.textContent=''};
}

const exChatBytes=text=>new TextEncoder().encode(text).length;
function exChatContext(message){
  const result=[{role:'user',content:message}];
  let bytes=exChatBytes(message);
  for(let i=exChatHistory.length-2;i>=0&&result.length<21;i-=2){
    const pair=exChatHistory.slice(i,i+2), size=pair.reduce((n,m)=>n+exChatBytes(m.content),0);
    if(bytes+size>40000)break;
    result.unshift(...pair);bytes+=size;
  }
  return result;
}
function exChatMessage(role,content,kind){
  const el=document.createElement('div'), label=document.createElement('strong'), body=document.createElement('div');
  el.className='ex-chat-message';label.textContent=role==='user'?'You':kind==='status'?'Explain':'Agent';body.textContent=content;
  el.append(label,body);const log=exChatPanel.querySelector('.ex-chat-log');log.append(el);
  while(log.children.length>42)log.firstElementChild.remove();log.scrollTop=log.scrollHeight;
}
function exChatStatus(text,short=text){
  const status=exChatPanel.querySelector('.ex-chat-status');status.textContent=short;status.title=text;
  exChatPanel.querySelector('.ex-chat-activity').title=text;
  exChatPanel.querySelector('.ex-chat-detail').textContent=text;
}
function exChatHistoryToggle(open){
  if(!exChatPanel)return;
  exChatHistoryOpen=open;
  const history=exChatPanel.querySelector('.ex-chat-history'),button=exChatPanel.querySelector('[data-ex-chat-history]');
  history.hidden=!open;button.setAttribute('aria-expanded',String(open));
  if(open){const log=history.querySelector('.ex-chat-log');log.scrollTop=log.scrollHeight}
}
function exChatSync(){
  if(!exChatPanel)return;
  exChatPanel.hidden=!exChatOpen;
  const enabled=Boolean(state.chat_enabled);
  exChatPanel.dataset.busy=String(enabled&&exChatBusy);
  const input=exChatPanel.querySelector('input'), send=exChatPanel.querySelector('[type=submit]');
  const stop=exChatPanel.querySelector('[data-ex-chat-stop]');
  const stopping=Boolean(exChatRun?.stopping);
  input.disabled=!enabled;
  input.placeholder=stopping?'Stopping…':exChatBusy?'Interrupt with a follow-up…':'Ask the agent…';
  send.disabled=!enabled||stopping;
  send.title=exChatBusy?'Stop and send follow-up (Enter)':'Send (Enter)';
  send.setAttribute?.('aria-label',exChatBusy?'Stop and send follow-up':'Send');
  if(stop){
    stop.hidden=!enabled||!exChatBusy;
    stop.disabled=stopping||!exChatRun?.id;
    stop.title=stopping?'Stopping…':'Stop the current request';
  }
  exChatPanel.querySelector('[data-ex-chat-clear]').disabled=exChatBusy;
  if(!enabled)exChatStatus('Agent chat is unavailable. Check the gateway settings and local access mode.','Not configured');
  const toggle=document.querySelector('[data-ex-chat]');if(toggle)toggle.setAttribute('aria-expanded',String(exChatOpen));
}
function exChatMount(){
  if(session?.user?.role!=='admin')return;
  if(!exChatPanel){
    exChatOpen=Boolean(state.chat_enabled);
    exChatPanel=document.createElement('aside');exChatPanel.className='ex-chat-panel';exChatPanel.id='ex-chat-panel';exChatPanel.setAttribute('aria-label','Agent chat');
    exChatPanel.innerHTML='<section class="ex-chat-history" id="ex-chat-history" aria-label="Chat history" hidden><header><strong>AGENT // HISTORY</strong><div><button type="button" data-ex-chat-clear>Clear</button> <button type="button" data-ex-chat-history-close aria-label="Close history">×</button></div></header><div class="ex-chat-log" role="log" aria-live="polite"></div><div class="ex-chat-detail"></div></section><form class="ex-chat-bar"><input id="ex-chat-input" type="text" maxlength="12000" aria-label="Message to agent" placeholder="Ask the agent…" autocomplete="off" required><span class="ex-chat-activity" aria-hidden="true"></span><span class="ex-chat-status" role="status"></span><button type="button" data-ex-chat-stop aria-label="Stop request" title="Stop the current request" hidden>■</button><button class="primary" type="submit" data-ex-chat-send aria-label="Send">↑</button><button type="button" data-ex-chat-history aria-label="Chat history" aria-controls="ex-chat-history" aria-expanded="false">≡</button><button type="button" data-ex-chat-close aria-label="Close chat">×</button></form>';
    exChatPanel.querySelector('form').addEventListener('submit',exChatSend);
    exChatPanel.querySelector('[data-ex-chat-stop]').addEventListener('click',()=>exChatStop());
  }
  document.querySelector('#view')?.append(exChatPanel);exChatSync();
}
function exChatToggle(open){
  exChatMount();if(!exChatPanel)return;exChatOpen=open;
  if(!open)exChatHistoryToggle(false);exChatSync();
  if(open)exChatPanel.querySelector('input').focus();else document.querySelector('[data-ex-chat]')?.focus();
}
function exChatCloseHistory(){exChatHistoryToggle(false);exChatPanel.querySelector('[data-ex-chat-history]').focus()}
// Escape dismisses the transcript before leaving presentation focus mode.
document.addEventListener('keydown',e=>{
  if(e.defaultPrevented||e.isComposing||document.querySelector('dialog[open]')||e.key!=='Escape'||page!=='dashboard'||!exChatPanel?.isConnected||!exChatOpen)return;
  if(exChatHistoryOpen){e.preventDefault();e.stopImmediatePropagation();exChatCloseHistory()}
  else if(exChatPanel.contains(document.activeElement)){e.preventDefault();e.stopImmediatePropagation();exChatToggle(false)}
});
function exChatClear(){if(exChatBusy||!exChatPanel)return;exChatHistory=[];exChatPrevious=null;exChatPanel.querySelector('.ex-chat-log').replaceChildren();exChatPanel.querySelector('input').value='';exChatStatus('');exChatSync()}
async function exChatStop(message=null){
  const run=exChatRun;
  if(!run?.id||run.stopping||!state.chat_enabled||session?.user?.role!=='admin')return;
  if(message){
    try{run.next={message,context:explainChatContext(),epoch:explainEpoch}}
    catch(error){exChatStatus(error.message,'Check display');return}
  }
  run.stopping=true;exChatSync();exChatStatus('Stopping the current request…','Stopping');
  try{
    // A very early click can arrive before the chat POST has been admitted.
    for(let attempt=0;attempt<5&&exChatRun===run;attempt++){
      const result=await api('/api/explain/chat-stop',{request_id:run.id});
      if(exChatRun!==run||result.stopped)return;
      await new Promise(resolve=>setTimeout(resolve,150));
    }
  }catch(error){/* Keep the draft. A lost stop acknowledgement must not replay it. */}
  if(exChatRun===run){
    run.stopping=false;run.next=null;exChatSync();
    exChatStatus('Stop was not confirmed. Check the current request before sending again.','Check stop');
  }
}
async function exChatSend(event){
  event.preventDefault();if(!state.chat_enabled||session?.user?.role!=='admin')return;
  const input=exChatPanel.querySelector('input'), message=input.value.trim();if(!message)return;
  exChatDiag('exChatSend');
  if(exChatBytes(message)>12000){exChatDiag('exChatTooLong');exChatStatus('Message exceeds 12,000 UTF-8 bytes.','Too long');return}
  if(exChatBusy)return exChatStop(message);
  return exChatDispatch(input,message);
}
async function exChatDispatch(input,message,next=null){
  const run={id:exChatRequestId(),stopping:false,next:null};
  exChatRun=run;
  const messages=exChatContext(message);exChatBusy=true;exChatSync();exChatStatus('Waiting for the agent…','Working');
  let stopProgress=()=>{},stopActivity=()=>{},diagnosticStage='exChatContextFailed';
  try{
    // Snapshot the actual open sheet before any await or display transition.
    const context=next?.context??explainChatContext(), epoch=next?.epoch??explainEpoch;
    stopActivity=exChatStartActivity();
    if(input.value.trim()===message)input.value='';
    exChatMessage('user',message);
    const id=run.id;
    stopProgress=exChatWatchProgress(id);
    diagnosticStage='exChatRequestFailed';
    const payload={messages,context};
    if(id)payload.request_id=id;
    if(exChatPrevious)payload.previous_id=exChatPrevious;
    const response=await exChatWait(api('/api/explain/chat',payload));
    run.outcome=response.outcome;exChatPrevious=id;
    diagnosticStage='exChatApplyFailed';
    exChatHistory=[...messages,{role:'assistant',content:response.reply}].slice(-20);
    exChatMessage('assistant',response.reply,response.reply_kind);
    const labels={cancelled:'Stopped',changes_recorded:'Changes recorded',no_changes:'No changes',tools_unavailable:'Tools unavailable',failed:'Failed',partial:'Partial',clarification_required:'Clarify',unverified:'Unverified',invalid_outcome:'Invalid outcome'};
    const hasOutcome=response.reply_kind==='status'&&Object.hasOwn(labels,response.outcome);
    const successful=!hasOutcome||['changes_recorded','no_changes','clarification_required','cancelled'].includes(response.outcome);
    if(hasOutcome)exChatStatus(response.reply,labels[response.outcome]);
    else if(response.reply_kind==='status')exChatStatus('','Ready');
    else exChatStatus('Reply available in chat history.','Reply ready');
    // Do not take the user away from a sheet chosen while the agent was working.
    // Resume the existing shared-display following behavior only after HTTP completion.
    if((!hasOutcome||response.outcome==='changes_recorded')&&context.view.mode==='local_preview'&&page==='dashboard'&&epoch===explainEpoch){
      explainEpoch++;explainFollow=true;renderUpdatedSheet();
    }
    exChatDiag(successful?'exChatComplete':'exChatOutcomeFailed');
  }catch(error){
    exChatDiag(error instanceof ExChatWatchdogError?'exChatWatchdog':diagnosticStage);
    if(diagnosticStage==='exChatRequestFailed'){
      exChatPrevious=run.id;
      exChatHistory=[...messages,{role:'assistant',content:'Delivery unconfirmed.'}].slice(-20);
      exChatMessage('assistant','Delivery unconfirmed. No automatic retry.','status');
    }
    exChatStatus(error.message+' No automatic retry.','Error');
    if(!input.value)input.value=message;
  }finally{
    stopProgress();stopActivity();exChatBusy=false;exChatRun=null;exChatSync();
    if(page==='dashboard'&&exChatOpen&&!exChatHistoryOpen&&(document.activeElement===document.body||exChatPanel.contains(document.activeElement)))input.focus();
    pollExplain();
  }
  // The original POST, not the Stop acknowledgement, releases the gateway slot.
  if(run.next&&run.outcome==='cancelled'&&state.chat_enabled&&session?.user?.role==='admin'){
    const pending=run.next;
    if(input.value.trim()===pending.message&&page==='dashboard'&&explainEpoch===pending.epoch){
      return exChatDispatch(input,pending.message,pending);
    }
    exChatStatus('Draft or display changed. Review the follow-up before sending.','Review draft');
  }else if(run.next){
    exChatStatus('The previous request finished before Stop was confirmed. Review your draft.','Review draft');
  }
}
