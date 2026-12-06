'use strict';
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),path=require('node:path');
const root=path.join(__dirname,'..');
const ctx=vm.createContext({esc:s=>s,attr:s=>s});
for(const file of ['visual-assets.js','diagrams.js','charts.js','renderer.js'])
  vm.runInContext(fs.readFileSync(path.join(root,'static',file),'utf8'),ctx);
const {dispatch,compose}=vm.runInContext('({dispatch:exTileBody,compose:createTileDispatcher})',ctx);
const expected=JSON.parse(require('node:child_process').execFileSync('python3',['-c','import json; from neon_explain.visual_composition import TILES; print(json.dumps(TILES.kinds))'],{cwd:root,encoding:'utf8'}));
assert.deepEqual(Array.from(dispatch.kinds),expected,'Python and browser tile registration must agree');
for(const fixture of ['tests/chart_fixture.json','tests/diagram_fixture.json','catalog/devops.json','catalog/sre.json']){
  for(const t of JSON.parse(fs.readFileSync(path.join(root,fixture),'utf8')).tiles){
    const html=dispatch.render(t);assert(html&&!html.includes('Unsupported tile type.'),t.type);
  }
}
const namedCell=dispatch.render({type:'table',title:'Tools',headers:['Layer','Examples'],rows:[['CI','Jenkins · GitLab CI']],cell_icons:[{row:0,column:1,icons:['brand:gitlab'],labels:['GitLab CI']}]});
assert(namedCell.includes('Jenkins · <span class="ex-cell-labeled"><svg'));
assert(namedCell.includes('</svg>GitLab CI</span>'));
const visual=vm.runInContext('NEONVisualAssets',ctx);
const original=visual.createProvider('original'),mono=visual.createProvider('monochrome');
assert(visual.renderIcon('brand:trivy').includes('ex-asset-plate'));
assert(visual.renderIcon('brand:trivy').includes('fill="#1904DA"'));
assert(!original.renderIcon('brand:trivy').includes('ex-asset-plate'));
assert.equal(mono.renderIcon('brand:trivy'),visual.renderIcon('brand:trivy'));
assert.equal(mono.renderIcon('brand:opa'),visual.renderIcon('brand:opa'));
assert(!visual.renderIcon('lucide:rocket').includes('ex-asset-plate'));
assert(visual.renderIcon('brand:trivy',{x:4,y:6,size:30}).includes('width="30"'));
assert.throws(()=>visual.createProvider('invalid'),/Unknown brand appearance mode/);
let called=[];
const fake=compose([{kinds:['x'],render:()=>{called.push('x');return 'X';}},{kinds:['y'],render:()=>{called.push('y');return 'Y';}}]);
assert.equal(fake.render({type:'y'}),'Y');assert.deepEqual(called,['y']);
assert.throws(()=>compose([{kinds:['x'],render:()=>''},{kinds:['x'],render:()=>''}]),/Duplicate tile renderer/);
assert.equal(fake.render({type:'missing'}),'<p>Unsupported tile type.</p>');
console.log('Tile dispatch contract passed.');
