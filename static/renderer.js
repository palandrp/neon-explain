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
  const cells = new Map((tile.cell_icons||[]).map(c=>[`${c.row}:${c.column}`,c]));
  const cell = (text,r,c) => {
    const entry = cells.get(`${r}:${c}`);
    if (!entry) return exEsc(text);
    if (entry.labels) {
      const spans = entry.labels.map((label,i)=>({label, start:text.indexOf(label),icon:entry.icons[i]})).sort((a,b)=>a.start-b.start);
      let result='', cursor=0;
      for (const s of spans) {
        if (s.start<cursor) return exEsc(text);
        result += exEsc(text.slice(cursor,s.start)) + `<span class="ex-cell-labeled">${exIcon(s.icon)}${exEsc(s.label)}</span>`;
        cursor=s.start+s.label.length;
      }
      return result+exEsc(text.slice(cursor));
    }
    const icons = entry.icons.map(id=>exIcon(id)).join('');
    return (icons?`<span class="ex-cell-assets">${icons}</span>`:'')+exEsc(text);
  };
  return `<div class="ex-table-scroll" tabindex="0" role="region" aria-label="${exAttr(tile.title)}"><table class="ex-table"><thead><tr>${tile.headers.map(x=>`<th scope="col">${exEsc(x)}</th>`).join('')}</tr></thead><tbody>${tile.rows.map((row,r)=>`<tr>${row.map((x,c)=>c===0?`<th scope="row">${cell(x,r,c)}</th>`:`<td>${cell(x,r,c)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
}
// Compose providers once; each tile type has exactly one owner.
function createTileDispatcher(providers) {
  const routes = new Map();
  for (const provider of providers) {
    for (const kind of provider.kinds) {
      if (routes.has(kind)) throw new Error(`Duplicate tile renderer: ${kind}`);
      routes.set(kind, provider.render);
    }
  }
  return Object.freeze({
    kinds: Object.freeze([...routes.keys()]),
    render(tile) {
      const render = routes.get(tile.type);
      return render ? render(tile) : '<p>Unsupported tile type.</p>';
    }
  });
}
const exTileBody = createTileDispatcher([
  {
    kinds: ['list','table','flow','levels'],
    render: tile => tile.type === 'table' ? tableHTML(tile) :
      `<div class="ex-${tile.type}">${tile.items.map(itemHTML).join('')}</div>`
  },
  {kinds: NEONDiagrams.kinds, render: tile => NEONDiagrams.render(tile,{renderIcon:exIcon})},
  {kinds: NEONCharts.kinds, render: tile => NEONCharts.render(tile)}
]);
function tileHTML(tile,index) {
  const content=exTileBody.render(tile);
  return `<section class="ex-tile ex-span-${exSpan(tile.span)} ex-tone-${exTone(tile.tone)} ex-type-${exAttr(tile.type)}" aria-labelledby="ex-t-${index}"><header><span class="ex-index">${String(index+1).padStart(2,'0')}</span>${exIcon(tile.icon)}<h2 id="ex-t-${index}">${exEsc(tile.title)}</h2></header>${content}</section>`;
}
