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
    default: content=NEONCharts.render(tile)||NEONDiagrams.render(tile,{renderIcon:exIcon})||'<p>Unsupported tile type.</p>';
  }
  return `<section class="ex-tile ex-span-${exSpan(tile.span)} ex-tone-${exTone(tile.tone)} ex-type-${exAttr(tile.type)}" aria-labelledby="ex-t-${index}"><header><span class="ex-index">${String(index+1).padStart(2,'0')}</span>${exIcon(tile.icon)}<h2 id="ex-t-${index}">${exEsc(tile.title)}</h2></header>${content}</section>`;
}
