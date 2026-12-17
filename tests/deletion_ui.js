'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const record={document:{id:'topic',title:'Topic'},revision:2,owner_id:'owner',archived:false};
const archived={id:'archived-topic',title:'Archive',revision:3,archived:true,tile_count:1,language:'en',tags:[]};
const requests=[],notices=[];
const checkbox={checked:false,addEventListener(name,fn){this[name]=fn}};
const button={disabled:false,textContent:''},error={textContent:''},dialog={close(){this.closed=true}};
let modalHTML='',form,archiveButton={setAttribute(name,value){this[name]=value}},input={value:'',focus(){}};
const document={
  addEventListener(){},body:{classList:{remove(){}}},
  getElementById(id){return {'ex-delete-form':form,'ex-search':input,'ex-catalog-archive':archiveButton}[id]}
};
const context=vm.createContext({document,window:{addEventListener(){}},NEON_UI:{},session:{user:{role:'admin',id:'admin'}},
  state:{},page:'catalog',saving:false,esc:String,setInterval(){},clearTimeout(){},
  showModal(html){
    modalHTML=html;checkbox.checked=false;button.disabled=html.includes('type="submit" disabled');dialog.closed=false;
    form={querySelector(s){return s==='#ex-delete-permanent'?(html.includes('id="ex-delete-permanent"')?checkbox:null):s==='button'?button:error},
      closest(){return dialog},addEventListener(name,fn){this[name]=fn}};
  },
  api:async(path,body)=>{requests.push({path,body});return path.includes('archived=1')?[archived]:[]},
  enterPage:async()=>{},toast:m=>notices.push(m)
});
vm.runInContext(fs.readFileSync('static/app.js','utf8'),context);
const confirm=()=>context.confirmExplanationDelete(record);
const submit=async()=>form.submit({preventDefault(){}});
(async()=>{
  confirm();
  assert.match(modalHTML,/id="ex-delete-permanent"/);
  assert.equal(checkbox.checked,false);
  await submit();
  assert.equal(requests.at(-1).body.permanent,false);
  confirm();checkbox.checked=true;checkbox.change();assert.equal(button.textContent,'Permanently delete');
  await submit();assert.equal(requests.at(-1).body.permanent,true);assert.equal(dialog.closed,true);
  for(const [role,id] of [['manager','manager'],['viewer','owner']]){
    context.session.user={role,id};confirm();
    assert.doesNotMatch(modalHTML,/id="ex-delete-permanent"/);
    await submit();assert.equal(requests.at(-1).body.permanent,false);
    assert.doesNotMatch(context.catalogView(),/data-ex-archive/);
  }
  context.session.user={role:'admin',id:'admin'};
  assert.match(context.catalogView(),/data-ex-archive/);
  await context.NEON_UI.action({exArchive:'1'});
  assert.match(requests.at(-1).path,/archived=1/);
  assert.equal(archiveButton['aria-pressed'],'true');
  await context.NEON_UI.action({exOpen:archived.id});
  assert.match(modalHTML,/Permanently remove the archived family/);
  assert.equal(button.disabled,true);
  const before=requests.length;
  await submit();assert.equal(requests.length,before);
  checkbox.checked=true;checkbox.change();assert.equal(button.disabled,false);
  await submit();
  assert.equal(requests.at(-2).body.id,archived.id);
  assert.equal(requests.at(-2).body.permanent,true);
  assert.match(requests.at(-1).path,/archived=1/);
  console.log('Deletion consent and archive catalog: PASS');
})().catch(error=>{console.error(error);process.exitCode=1});
