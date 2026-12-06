'use strict';
// Pure chart layout/renderer contract. No DOM or other NEON modules.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),path=require('node:path');
const context=vm.createContext({});
vm.runInContext(fs.readFileSync(path.join(__dirname,'../static/charts.js'),'utf8')+'\nthis.port=NEONCharts;',context);
const {layout,render}=context.port;
const fixture=JSON.parse(fs.readFileSync(path.join(__dirname,'chart_fixture.json'),'utf8'));
for(const t of fixture.tiles){
  const m=layout(t);assert(m);assert.equal(JSON.stringify(m),JSON.stringify(layout(t)));
  const html=render(t);assert(html);assert(!/NaN|Infinity/.test(html));
  if(t.type!=='formula')assert(html.includes(t.data_kind==='illustrative'?'Illustrative data':'Derived data'));
  const escaped=render({...t,title:'<script>bad</script>',caption:'<img src=x onerror=alert(1)>'});
  assert(!escaped.includes('<script>'));assert(!escaped.includes('<img'));assert(escaped.includes('&lt;img'));
}
const [bar,line,donut,hist,heat,metric,gauge,formula]=fixture.tiles;
const direct={...bar,labels:['99%','99.9%','99.99%'],series:[{label:'Minutes',tone:'amber',values:[432,43.2,4.32]}],thresholds:[]};
assert.equal((render(direct).match(/class="ex-chart-value"/g)||[]).length,3);
assert(render(direct).includes('>4.32</text>'));
const signed=layout({...bar,labels:['A','B'],series:[{label:'x',tone:'blue',values:[-4,8]}]});
assert(signed.zero>signed.marks[0].marks[1].y);assert.equal(signed.marks[0].marks[0].y,signed.zero);
assert(Math.abs(signed.marks[0].marks[0].h*2-signed.marks[0].marks[1].h)<1e-8);
const equal=layout({...hist,bin_edges:[0,1,3],series:[{label:'x',tone:'cyan',values:[10,10]}]});
const [a,b]=equal.marks[0].marks;assert(Math.abs(a.w*a.h-b.w*b.h)<1e-8);assert(Math.abs(b.w-a.w*2)<1e-8);
const parts=layout(donut).segments;assert(Math.abs(parts.reduce((s,v)=>s+v.part,0)-1)<1e-9);
assert.equal(layout({...gauge,value:0}).ratio,0);assert.equal(layout({...gauge,value:100}).ratio,1);
assert.equal(layout(heat).cells.length,15);
for(const t of [bar,line,heat]){
  for(const v of [0,-3,1e-9,1e12]){
    const constant={...t,series:t.series.map(s=>({...s,values:s.values.map(()=>v)})),thresholds:[]};
    assert(!/NaN|Infinity/.test(render(constant)));
  }
}
assert.equal(layout({type:'list'}),null);assert.equal(render({type:'list'}),'');
console.log('Chart layout contract: PASS');
