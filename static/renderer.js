"use strict";
// Pure rendering of validated DSL v1; no API, state, timers or navigation.
const exTones = new Set(['cyan','pink','blue','amber','neutral','green','red']);
const exTone = value => exTones.has(value) ? value : 'neutral';
const exSpan = value => Number.isInteger(value) && value>=2 && value<=12 ? value : 12;
const exEsc = value => esc(String(value??''));
const exAttr = value => attr(String(value??''));
const exIcon = (id,position) => NEONVisualAssets.renderIcon(id,position);
function itemHTML(item) {
  return `<div class="ex-item ex-tone-${exTone(item.tone)}">${exIcon(item.icon)||'<span class="ex-mark" aria-hidden="true"></span>'}<div><strong>${exEsc(item.label)}</strong>${item.body?`<span class="ex-body">${exEsc(item.body)}</span>`:''}</div></div>`;
}
function graphHTML(tile) {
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
function tableHTML(tile) {
  const cells = new Map((tile.cell_icons||[]).map(c=>[`${c.row}:${c.column}`,c.icons]));
  const cell = (text,r,c) => {
    const icons = (cells.get(`${r}:${c}`)||[]).map(id=>exIcon(id)).join('');
    return (icons?`<span class="ex-cell-assets">${icons}</span>`:'')+exEsc(text);
  };
  return `<div class="ex-table-scroll" tabindex="0" role="region" aria-label="${exAttr(tile.title)}"><table class="ex-table"><thead><tr>${tile.headers.map(x=>`<th scope="col">${exEsc(x)}</th>`).join('')}</tr></thead><tbody>${tile.rows.map((row,r)=>`<tr>${row.map((x,c)=>c===0?`<th scope="row">${cell(x,r,c)}</th>`:`<td>${cell(x,r,c)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
}
function tileHTML(tile,index) {
  let content='';
  switch(tile.type){
    case 'list': content=`<div class="ex-list">${tile.items.map(itemHTML).join('')}</div>`;break;
    case 'table': content=tableHTML(tile);break;
    case 'flow': case 'levels':content=`<div class="ex-${tile.type}">${tile.items.map(itemHTML).join('')}</div>`;break;
    case 'graph': content=graphHTML(tile);break;
    default: content='<p>Unsupported tile type.</p>';
  }
  return `<section class="ex-tile ex-span-${exSpan(tile.span)} ex-tone-${exTone(tile.tone)} ex-type-${exAttr(tile.type)}" aria-labelledby="ex-t-${index}"><header><span class="ex-index">${String(index+1).padStart(2,'0')}</span>${exIcon(tile.icon)}<h2 id="ex-t-${index}">${exEsc(tile.title)}</h2></header>${content}</section>`;
}
