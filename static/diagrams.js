"use strict";
// Diagram rendering port: validated tile + trusted icon provider -> markup.
const NEONDiagrams = (() => {
const tones=new Set(['cyan','pink','blue','amber','neutral','green','red']);
const exTone=value=>tones.has(value)?value:'neutral';
const exEsc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const exAttr=exEsc;
function graphHTML(tile, exIcon) {
  const nodes = new Map(tile.nodes.map(n=>[n.id,n]));
  const marker = 'arrow-'+tile.id;
  const edgeKeys = new Set(tile.edges.map(e=>`${e.from}:${e.to}`));
  const center = n => [n.x+n.w/2,n.y+n.h/2];
  function boundary(n,other) {
    const [x,y]=center(n),[ox,oy]=center(other),dx=ox-x,dy=oy-y;
    const k=Math.min((n.w/2)/Math.abs(dx||0.000001),(n.h/2)/Math.abs(dy||0.000001));
    return [x+dx*k,y+dy*k];
  }
  const edges=tile.edges.map(e=>{
    const from=nodes.get(e.from),to=nodes.get(e.to);if(!from||!to)return '';
    const [x1,y1]=boundary(from,to),[x2,y2]=boundary(to,from);
    const reverse = edgeKeys.has(`${e.to}:${e.from}`);
    const dx=x2-x1,dy=y2-y1,length=Math.hypot(dx,dy)||1;
    const cx=(x1+x2)/2-dy/length*16,cy=(y1+y2)/2+dx/length*16;
    const path=reverse?`M${x1} ${y1} Q${cx} ${cy} ${x2} ${y2}`:`M${x1} ${y1} L${x2} ${y2}`;
    return `<path d="${path}" class="ex-edge" marker-end="url(#${exAttr(marker)})"/>`;
  }).join('');
  const shapes=tile.nodes.map(n=>`<g class="ex-tone-${exTone(n.tone)}"><rect class="ex-node" x="${Number(n.x)}" y="${Number(n.y)}" width="${Number(n.w)}" height="${Number(n.h)}" rx="7"/>${exIcon(n.icon,{x:n.x+5,y:n.y+n.h/2-9,size:18})}${n.lines.map((line,i)=>`<text x="${n.x+n.w/2+(n.icon?11:0)}" y="${n.y+n.h/2+(i-(n.lines.length-1)/2)*15+4}" class="${i===0?'ex-node-title':'ex-node-sub'}">${exEsc(line)}</text>`).join('')}</g>`).join('');
  const description=tile.edges.map(e=>`${nodes.get(e.from).lines.join(' ')} → ${nodes.get(e.to).lines.join(' ')}`).join('; ');
  return `<div class="ex-graph-scroll" tabindex="0" role="region" aria-label="${exAttr(tile.title)}"><svg class="ex-graph" viewBox="0 0 600 220" role="img" aria-label="${exAttr(tile.title)}"><desc>${exEsc(description)}</desc><defs><marker id="${exAttr(marker)}" markerWidth="6" markerHeight="6" refX="6" refY="3" orient="auto" markerUnits="strokeWidth"><path d="M0 0 L6 3 L0 6 Z" class="ex-arrow"/></marker></defs>${edges}${shapes}</svg></div>${tile.caption?`<p class="ex-caption">${exEsc(tile.caption)}</p>`:''}`;
}
// Layout produces rectangles and directed paths, independent of artwork and theme.
const point=(x,y)=>({x,y});
const box=(node,x,y,w=172,h=70)=>({...node,x,y,w,h});
const center=n=>point(n.x+n.w/2,n.y+n.h/2);
function boundary(n,p){
  const c=center(n),dx=p.x-c.x,dy=p.y-c.y;
  const k=Math.min(n.w/2/(Math.abs(dx)||1e-9),n.h/2/(Math.abs(dy)||1e-9));
  return point(c.x+dx*k,c.y+dy*k);
}
function route(a,b,via=[]){
  const inside=(p,n)=>p.x>=n.x&&p.x<=n.x+n.w&&p.y>=n.y&&p.y<=n.y+n.h;
  let first=0,last=via.length;
  while(first<last&&inside(via[first],a))first++;
  while(last>first&&inside(via[last-1],b))last--;
  via=via.slice(first,last);
  const pts=[boundary(a,via[0]||center(b)),...via,boundary(b,via.at(-1)||center(a))];
  return pts.map((p,i)=>`${i?'L':'M'}${p.x.toFixed(2)} ${p.y.toFixed(2)}`).join(' ');
}
const edge=(a,b,via)=>({from:a.id,to:b.id,path:route(a,b,via)});
const ellipse=(cx,cy,rx,ry,t)=>point(cx+rx*Math.cos(t),cy+ry*Math.sin(t));
function arcPoints(cx,cy,rx,ry,a,b){
  return Array.from({length:11},(_,i)=>ellipse(cx,cy,rx,ry,a+(b-a)*(i+1)/12));
}
function circular(tile){
  const width=860,height=340,cx=430,cy=170,rx=300,ry=110,step=2*Math.PI/tile.nodes.length;
  const angles=tile.nodes.map((_,i)=>-Math.PI/2+i*step);
  const nodes=tile.nodes.map((n,i)=>{const p=ellipse(cx,cy,rx,ry,angles[i]);return box(n,p.x-86,p.y-35);});
  const edges=nodes.map((n,i)=>edge(n,nodes[(i+1)%nodes.length],arcPoints(cx,cy,rx,ry,angles[i],angles[i]+step)));
  return {width,height,nodes,edges,centers:[{x:cx,y:cy,label:tile.center}],tracks:[{cx,cy,rx,ry}]};
}
function loop(tile){
  const width=1000,height=334,cy=167,rx=160,ry=126;
  const groups=[tile.nodes.slice(0,tile.split),tile.nodes.slice(tile.split)];
  const nodes=[],edges=[],tracks=[],centers=[];
  for(let i=0;i<2;i++){
    const cx=i?740:260,start=i?-140:-40,end=i?140:-320;
    const angles=groups[i].map((_,j)=>(start+(end-start)*j/(groups[i].length-1))*Math.PI/180);
    const group=groups[i].map((n,j)=>{const p=ellipse(cx,cy,rx,ry,angles[j]);return box(n,p.x-86,p.y-35);});
    group.slice(0,-1).forEach((n,j)=>edges.push(edge(n,group[j+1],arcPoints(cx,cy,rx,ry,angles[j],angles[j+1]))));
    centers.push({x:cx,y:cy,label:tile.labels[i]});nodes.push(...group);
  }
  edges.push(edge(nodes[tile.split-1],nodes[tile.split]),edge(nodes.at(-1),nodes[0]));
  return {width,height,nodes,edges,centers,tracks};
}
function hierarchy(tile){
  const children=new Map(tile.nodes.map(n=>[n.id,[]])),data=new Map(tile.nodes.map(n=>[n.id,n])),childIds=new Set();
  tile.edges.forEach(e=>{children.get(e.from).push(e.to);childIds.add(e.to);});
  const root=tile.nodes.find(n=>!childIds.has(n.id)).id;
  let leaves=0,depth=0;const nodes=[];
  function visit(id,level){
    depth=Math.max(depth,level);const start=leaves;
    if(children.get(id).length)children.get(id).forEach(c=>visit(c,level+1));else leaves++;
    const x=22+(start+leaves-1)/2*196;nodes.push(box(data.get(id),x,22+level*124));
  }
  visit(root,0);const byId=new Map(nodes.map(n=>[n.id,n]));
  const edges=tile.edges.map(e=>{const a=byId.get(e.from),b=byId.get(e.to),y=a.y+a.h+27;return edge(a,b,[point(center(a).x,y),point(center(b).x,y)]);});
  return {width:44+172+(leaves-1)*196,height:44+70+depth*124,nodes,edges,centers:[],tracks:[]};
}
function architecture(tile){
  const count=Math.max(...tile.nodes.map(n=>n.layer))+1;
  const groups=Array.from({length:count},(_,i)=>tile.nodes.filter(n=>n.layer===i));
  const rows=Math.max(...groups.map(g=>g.length)),w=184,h=104,dx=260,dy=124,top=48;
  const width=2*48+w+(count-1)*dx,height=top+rows*dy-dy+h+26;
  const nodes=groups.flatMap((g,i)=>g.map((n,j)=>box(n,48+i*dx,top+(rows-g.length)*dy/2+j*dy,w,h)));
  const byId=new Map(nodes.map(n=>[n.id,n]));
  const edges=tile.edges.map((e,i)=>{
    const a=byId.get(e.from),b=byId.get(e.to),ac=center(a),bc=center(b);
    if(a.layer===b.layer){const x=a.x+w+18+i%3*7;return edge(a,b,[point(x,ac.y),point(x,bc.y)]);}
    const dir=Math.sign(b.layer-a.layer),ax=ac.x+dir*(w/2+18+i%3*7),bx=bc.x-dir*(w/2+18+i%3*7);
    if(Math.abs(a.layer-b.layer)===1){const x=(ax+bx)/2;return edge(a,b,[point(x,ac.y+(dir>0?-5:5)),point(x,bc.y+(dir>0?-5:5))]);}
    const y=dir>0?12+i%5*7:height-12-i%3*7;
    return edge(a,b,[point(ax,ac.y),point(ax,y),point(bx,y),point(bx,bc.y)]);
  });
  return {width,height,nodes,edges,centers:[],tracks:[]};
}
const layouts={cycle:circular,loop,hierarchy,architecture};
function layout(tile){return Object.hasOwn(layouts,tile.type)?layouts[tile.type](tile):null;}
function objectGlyph(shape,x,y){
  // Fixed viewBox, no external markup. Parameters are bounded by the DSL.
  const rect=(x,y,w,h)=>`<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="2"/>`;
  let body='';
  switch(shape.kind){
    case 'service':body=rect(20,4,32,28)+'<path d="M26 12h20M26 20h20M26 26h12"/>';break;
    case 'database':body='<ellipse cx="36" cy="6" rx="17" ry="5"/><path d="M19 6v23a17 5 0 0 0 34 0V6M19 17a17 5 0 0 0 34 0"/>';break;
    case 'load-balancer':body='<circle cx="36" cy="6" r="4"/><path d="M36 10v9H12v5M36 19v5M36 19h24v5"/>'+[5,29,53].map(v=>rect(v,24,14,10)).join('');break;
    case 'cluster':case 'replicas':case 'queue':{
      const count=shape.count;
      const cols=shape.kind==='queue'?count:Math.min(3,count),rows=Math.ceil(count/cols),cw=60/cols,ch=25/rows;
      body=rect(2,2,68,34)+Array.from({length:count},(_,i)=>rect(6+i%cols*cw,6+Math.floor(i/cols)*ch,cw-3,ch-3)).join('');break;}
    case 'circuit-breaker':body='<path d="M2 20h22m24 0h22"/><circle cx="24" cy="20" r="3"/><circle cx="48" cy="20" r="3"/>'+`<path d="M27 20L45 ${shape.state==='open'?5:20}"/>`;break;
  }
  return `<g class="ex-diagram-object" transform="translate(${x} ${y})">${body}</g>`;
}
function label(line,x,y,available,cls){
  // Constrain long labels without accepting caller-supplied geometry.
  const font=cls==='ex-diagram-title'?21:cls==='ex-diagram-center'?28:17;
  const fit=[...line].length*font*.59>available?` textLength="${available}" lengthAdjust="spacingAndGlyphs"`:'';
  return `<text x="${x}" y="${y}" class="${cls}"${fit}>${exEsc(line)}</text>`;
}
function automaticHTML(tile,renderIcon){
  const model=layout(tile),marker='diagram-arrow-'+tile.id;
  const tracks=(tile.type==='loop'?model.edges.map((e,i)=>`<path class="ex-diagram-track ${i<tile.split-1?'ex-tone-blue':i<model.nodes.length-2?'ex-tone-green':'ex-tone-cyan'}" d="${e.path}"/>`).join(''):'')+model.tracks.map(t=>`<ellipse class="ex-diagram-track" cx="${t.cx}" cy="${t.cy}" rx="${t.rx}" ry="${t.ry}"/>`).join('');
  const edges=model.edges.map(e=>`<path class="ex-diagram-edge" d="${e.path}" marker-end="url(#${exAttr(marker)})"/>`).join('');
  const centers=model.centers.map(c=>{
    const rx=Math.min(100,Math.max(38,[...c.label].length*8+12));
    const hub=tile.type==='cycle'?`<ellipse class="ex-diagram-hub" cx="${c.x}" cy="${c.y}" rx="${rx}" ry="38"/>`:'';
    return hub+label(c.label,c.x,c.y+9,tile.type==='cycle'?2*rx-12:150,'ex-diagram-center');
  }).join('');
  const nodes=model.nodes.map(n=>{
    const c=center(n),object=n.object,icon=n.icon&&!object;
    const stacked=tile.type==='architecture'&&(object||icon);
    const artwork=object?`<g transform="translate(${c.x-43.2} ${n.y+4}) scale(1.2)">${objectGlyph(object,0,0)}</g>`:icon?renderIcon(n.icon,stacked?{x:c.x-18,y:n.y+6,size:36}:{x:n.x+7,y:c.y-15,size:30}):'';
    const textX=c.x+(icon&&!stacked?16:0),textY=stacked?n.y+59+(3-n.lines.length)*4:c.y-(n.lines.length-1)*10+6;
    return `<g class="ex-tone-${exTone(n.tone)}"><rect class="ex-diagram-node" x="${n.x}" y="${n.y}" width="${n.w}" height="${n.h}" rx="${tile.type==='cycle'||tile.type==='loop'?14:8}"/>${artwork}${n.lines.map((line,i)=>label(line,textX,textY+i*19,n.w-(icon&&!stacked?48:16),i?'ex-diagram-sub':'ex-diagram-title')).join('')}</g>`;
  }).join('');
  const byId=new Map(model.nodes.map(n=>[n.id,n]));
  const details=model.nodes.map(n=>`${n.lines.join(' ')}${n.object?` (${n.object.kind}${n.object.count?`, ${n.object.count}`:''}${n.object.state?`, ${n.object.state}`:''})`:''}`);
  const description=[...model.centers.map(c=>c.label),...details,...model.edges.map(e=>`${byId.get(e.from).lines[0]} → ${byId.get(e.to).lines[0]}`)].join('; ');
  return `<div class="ex-diagram-scroll" tabindex="0" role="region" aria-label="${exAttr(tile.title)}"><svg class="ex-diagram-svg ex-diagram-${tile.type}${model.width>1600?' ex-diagram-dense':''}" width="${Math.ceil(model.width*.85)}" height="${Math.ceil(model.height*.85)}" viewBox="0 0 ${model.width} ${model.height}" role="img" aria-label="${exAttr(tile.title)}"><desc>${exEsc(description)}</desc><defs><marker id="${exAttr(marker)}" markerWidth="7" markerHeight="7" refX="7" refY="3.5" orient="auto"><path d="M0 0 L7 3.5 L0 7 Z" class="ex-diagram-arrow"/></marker></defs>${tracks}${edges}${centers}${nodes}</svg></div>${tile.caption?`<p class="ex-caption">${exEsc(tile.caption)}</p>`:''}`;
}
function render(tile,{renderIcon=()=>''}={}){
  if(tile.type==='graph')return graphHTML(tile,renderIcon);
  return Object.hasOwn(layouts,tile.type)?automaticHTML(tile,renderIcon):'';
}
return Object.freeze({kinds:Object.freeze(['graph',...Object.keys(layouts)]),layout,render});
})();
