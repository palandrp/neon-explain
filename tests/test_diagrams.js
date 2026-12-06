'use strict';
// Standalone contract tests: no DOM, Core, application or assets implementation.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const context=vm.createContext({});
vm.runInContext(fs.readFileSync(require('node:path').join(__dirname,'../static/diagrams.js'),'utf8')+'\nthis.port=NEONDiagrams;',context);
const {layout,render}=context.port;
const nodes=n=>Array.from({length:n},(_,i)=>({id:'n-'+i,lines:['Node '+i],tone:'cyan',icon:'mock:node'}));
function check(tile,edges){
  const model=layout(tile);assert.equal(model.nodes.length,tile.nodes.length);assert.equal(model.edges.length,edges);
  assert.equal(JSON.stringify(model),JSON.stringify(layout(tile)));
  for(const [i,n] of model.nodes.entries()){
    assert(n.x>=0&&n.y>=0&&n.x+n.w<=model.width&&n.y+n.h<=model.height,`bounds ${tile.type} ${n.id}`);
    for(const other of model.nodes.slice(i+1))assert(!(n.x<other.x+other.w&&other.x<n.x+n.w&&n.y<other.y+other.h&&other.y<n.y+n.h),`overlap ${tile.type} ${n.id} ${other.id}`);
  }
  for(const e of model.edges){assert(!/NaN|Infinity/.test(e.path));assert(e.path.startsWith('M'));}
  const html=render(tile,{renderIcon:(id,p)=>{assert.equal(id,'mock:node');assert(p.size>0);return '<g class="mock-icon"/>';}});
  assert(html.includes('<desc>'));assert(!/NaN|Infinity/.test(html));assert(!html.includes('<script>'));
  return model;
}
const base={id:'fixture',title:'<script>',caption:'',tone:'cyan'};
for(let n=3;n<=8;n++)check({...base,type:'cycle',nodes:nodes(n),center:'Center'},n);
for(let l=2;l<=5;l++)for(let r=2;r<=5;r++)check({...base,type:'loop',nodes:nodes(l+r),split:l,labels:['Left','Right']},l+r);
for(let n=2;n<=14;n++)check({...base,type:'hierarchy',nodes:nodes(n),edges:nodes(n).slice(1).map((v,i)=>({from:'n-'+Math.floor(i/2),to:v.id}))},n-1);
const objects=[{kind:'service'},{kind:'database'},{kind:'load-balancer'},{kind:'cluster',count:6},{kind:'replicas',count:3},{kind:'queue',count:6},{kind:'circuit-breaker',state:'open'},{kind:'circuit-breaker',state:'closed'}];
const arch={...base,type:'architecture',nodes:objects.map((object,i)=>({id:'n-'+i,lines:['Node '+i],tone:'green',object,layer:Math.floor(i/2)})),edges:[{from:'n-0',to:'n-1'},{from:'n-1',to:'n-2'},{from:'n-2',to:'n-1'},{from:'n-0',to:'n-7'},{from:'n-7',to:'n-0'}]};
check(arch,5);assert.equal((render(arch).match(/class="ex-diagram-object"/g)||[]).length,8);
assert.equal(render({...base,type:'unknown'}),'');assert.equal(layout({...base,type:'unknown'}),null);
console.log('Diagram layout contract: PASS');
