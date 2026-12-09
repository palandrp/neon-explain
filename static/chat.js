"use strict";
// Keep the composer and transcript outside the sheet subtree.
let exChatPanel=null, exChatOpen=false, exChatBusy=false, exChatHistory=[], exChatHistoryOpen=false;
// UI deadline is independent of gateway completion; it does not cancel agent work.
const EX_CHAT_WAIT_MS=210000;
async function exChatWait(promise){
  let timer;
  try{
    return await Promise.race([promise,new Promise((_,reject)=>{
      timer=setTimeout(()=>reject(new Error('Agent response deadline exceeded. The agent may still be running; check the shared display before retrying.')),EX_CHAT_WAIT_MS);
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
  let stopped=false, pending=false, last='waiting';
  const phases={waiting:['Waiting for the agent…','Working'],thinking:['The agent is thinking…','Thinking'],tools:['The agent is using tools…','Using tools'],working:['The agent is working…','Working']};
  const timer=setInterval(async()=>{
    if(stopped||pending||document.hidden)return;
    pending=true;
    try{
      const result=await api('/api/explain/chat-progress?id='+id);
      if(!stopped&&state.chat_enabled&&Object.hasOwn(phases,result.phase)&&last!==result.phase){
        last=result.phase;exChatStatus(...phases[last]);
      }
    }catch(error){/* A failed activity probe must not affect the running request. */}
    finally{pending=false}
  },1500);
  return ()=>{stopped=true;clearInterval(timer)};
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
  exChatPanel.dataset.busy=String(exChatBusy);
  const enabled=Boolean(state.chat_enabled);
  exChatPanel.querySelector('input').disabled=!enabled||exChatBusy;
  exChatPanel.querySelector('[type=submit]').disabled=!enabled||exChatBusy;
  exChatPanel.querySelector('[data-ex-chat-clear]').disabled=exChatBusy;
  if(!enabled)exChatStatus('Agent chat is unavailable. Check the gateway settings and local access mode.','Not configured');
  const toggle=document.querySelector('[data-ex-chat]');if(toggle)toggle.setAttribute('aria-expanded',String(exChatOpen));
}
function exChatMount(){
  if(session?.user?.role!=='admin')return;
  if(!exChatPanel){
    exChatOpen=Boolean(state.chat_enabled);
    exChatPanel=document.createElement('aside');exChatPanel.className='ex-chat-panel';exChatPanel.id='ex-chat-panel';exChatPanel.setAttribute('aria-label','Agent chat');
    exChatPanel.innerHTML='<section class="ex-chat-history" id="ex-chat-history" aria-label="Chat history" hidden><header><strong>AGENT // HISTORY</strong><div><button type="button" data-ex-chat-clear>Clear</button> <button type="button" data-ex-chat-history-close aria-label="Close history">×</button></div></header><div class="ex-chat-log" role="log" aria-live="polite"></div><div class="ex-chat-detail"></div></section><form class="ex-chat-bar"><input id="ex-chat-input" type="text" maxlength="12000" aria-label="Message to agent" placeholder="Ask the agent…" autocomplete="off" required><span class="ex-chat-activity" aria-hidden="true"></span><span class="ex-chat-status" role="status"></span><button class="primary" type="submit" aria-label="Send">↑</button><button type="button" data-ex-chat-history aria-label="Chat history" aria-controls="ex-chat-history" aria-expanded="false">≡</button><button type="button" data-ex-chat-close aria-label="Close chat">×</button></form>';
    exChatPanel.querySelector('form').addEventListener('submit',exChatSend);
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
function exChatClear(){if(exChatBusy||!exChatPanel)return;exChatHistory=[];exChatPanel.querySelector('.ex-chat-log').replaceChildren();exChatPanel.querySelector('input').value='';exChatStatus('');exChatSync()}
async function exChatSend(event){
  event.preventDefault();if(exChatBusy||!state.chat_enabled||session?.user?.role!=='admin')return;
  const input=exChatPanel.querySelector('input'), message=input.value.trim();if(!message)return;
  if(exChatBytes(message)>12000){exChatStatus('Message exceeds 12,000 UTF-8 bytes.','Too long');return}
  const messages=exChatContext(message);exChatBusy=true;exChatSync();exChatStatus('Waiting for the agent…','Working');
  let stopProgress=()=>{};
  try{
    if(!explainFollow)await exChatWait(followDisplay());
    input.value='';exChatMessage('user',message);
    const id=exChatRequestId();
    stopProgress=exChatWatchProgress(id);
    const response=await exChatWait(api('/api/explain/chat',id?{messages,request_id:id}:{messages}));
    exChatHistory=[...messages,{role:'assistant',content:response.reply}].slice(-20);
    exChatMessage('assistant',response.reply,response.reply_kind);
    if(response.reply_kind==='status')exChatStatus('','Ready');
    else exChatStatus('Reply available in chat history.','Reply ready');
  }catch(error){exChatStatus(error.message+' No automatic retry.','Error');input.value=message;}
  finally{stopProgress();exChatBusy=false;exChatSync();if(page==='dashboard'&&exChatOpen&&!exChatHistoryOpen&&(document.activeElement===document.body||exChatPanel.contains(document.activeElement)))input.focus();pollExplain()}
}
