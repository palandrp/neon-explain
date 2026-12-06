'use strict';
// Public chart port: pure layout and rendering of validated numerical tiles.
const NEONCharts = (() => {
  const kinds = new Set(['chart','metric','gauge','formula']);
  const tones = ['cyan','blue','pink','amber','green','red','neutral'];
  const tone = t => tones.includes(t) ? t : 'neutral';
  const esc = v => String(v ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const fmt = n => String(Number(n.toPrecision(6)));
  const axisFmt = n => n!==0&&(Math.abs(n)>=1e6||Math.abs(n)<.001)?n.toExponential(2):fmt(n);
  const short = (s,n=13) => Array.from(s).length>n ? Array.from(s).slice(0,n-1).join('')+'…' : s;
  const cls = t => `ex-tone-${tone(t)}`;
  const point = (x,y) => ({x,y});
  function domain(values, zero) {
    let min=Math.min(...values),max=Math.max(...values);
    if(zero){min=Math.min(0,min);max=Math.max(0,max);}
    if(min===max){const delta=Math.abs(min)*.1||1;min-=delta;max+=delta;if(zero&&values.every(v=>v>=0))min=0;if(zero&&values.every(v=>v<=0)&&values.some(v=>v<0))max=0;}
    // Keep the exact domain; ticks are evenly spaced, with actual data units.
    return {min,max};
  }
  function layout(tile) {
    if(!kinds.has(tile.type))return null;
    if(tile.type==='formula')return {kind:'formula',expression:tile.expression,variables:tile.variables};
    if(tile.type==='metric')return {kind:'metric',value:tile.value};
    if(tile.type==='gauge')return {kind:'gauge',ratio:(tile.value-tile.min)/(tile.max-tile.min),min:tile.min,max:tile.max,value:tile.value};
    const kind=tile.chart_type,series=tile.series;
    if(kind==='donut'){
      const total=series[0].values.reduce((a,b)=>a+b,0);let start=0;
      return {kind,total,segments:series[0].values.map((v,i)=>{const part=v/total,segment={label:tile.labels[i],value:v,part,start,tone:tones[i%tones.length]};start+=part;return segment;})};
    }
    if(kind==='heatmap'){
      const n=tile.labels.length, rows=series.length,vals=series.flatMap(s=>s.values),min=Math.min(...vals),max=Math.max(...vals);
      const width=Math.max(440,124+n*56),height=76+rows*42;
      return {kind,width,height,min,max,cells:series.flatMap((s,r)=>s.values.map((v,c)=>({x:116+c*(width-128)/n,y:36+r*42,w:(width-128)/n-3,h:39,value:v,level:min===max?2:Math.min(4,Math.floor((v-min)/(max-min)*5)),r,c}))) };
    }
    const histogram=kind==='histogram', labels=histogram?tile.bin_edges:tile.labels;
    const n=series[0].values.length, bars=kind==='bar'||histogram;
    const width=Math.max(480,n*(bars?Math.max(42,series.length*17):27)+110),height=histogram?220:210;
    const plot={x:86,y:32,w:width-110,h:145};
    const values=histogram?series[0].values.map((v,i)=>v/(labels[i+1]-labels[i])):series.flatMap(s=>s.values);
    const range=domain([...values,...(tile.thresholds||[]).map(t=>t.value)],bars);
    const y=v=>plot.y+plot.h*(1-(v-range.min)/(range.max-range.min));
    const x=i=>histogram?plot.x+plot.w*(labels[i]-labels[0])/(labels.at(-1)-labels[0]):plot.x+plot.w*(bars?(i+.5)/n:i/(n-1));
    const ticks=Array.from({length:5},(_,i)=>{let v=range.min+(range.max-range.min)*i/4;return {value:v,y:y(v)};});
    const allTicks=labels.map((label,i)=>({label,x:x(i)}));
    const xTicks=[allTicks[0]];
    for(const t of allTicks.slice(1,-1)){if(t.x-xTicks.at(-1).x>=96&&allTicks.at(-1).x-t.x>=96)xTicks.push(t);}
    if(allTicks.length>1&&allTicks.at(-1).x-xTicks.at(-1).x>=96)xTicks.push(allTicks.at(-1));
    const marks=series.map((s,j)=>({tone:s.tone,label:s.label,marks:s.values.map((v,i)=>{
      if(histogram){const l=x(i),r=x(i+1),top=y(values[i]);return {x:l,y:top,w:r-l,h:Math.max(0,y(0)-top),value:v,label:`${labels[i]} – ${labels[i+1]}`};}
      if(bars){const step=plot.w/n,bw=step*.78/series.length,top=y(v);return {x:x(i)-step*.39+j*bw,y:Math.min(top,y(0)),w:bw*.94,h:Math.abs(y(0)-top),value:v,label:labels[i]};}
      return {...point(x(i),y(v)),value:v,label:labels[i]};
    })}));
    return {kind,width,height,plot,range,ticks,xTicks,marks,zero:range.min<=0&&range.max>=0?y(0):null,thresholds:(tile.thresholds||[]).map(t=>({...t,y:y(t.value)}))};
  }
  const svgText=(x,y,text,anchor='middle',className='ex-chart-label')=>`<text x="${x}" y="${y}" text-anchor="${anchor}" class="${className}">${esc(text)}</text>`;
  const legend=(items)=>`<div class="ex-chart-legend">${items.map(s=>`<span class="${cls(s.tone)}"><i aria-hidden="true"></i>${esc(s.label)}</span>`).join('')}</div>`;
  function dataTable(tile) {
    const histogram=tile.chart_type==='histogram';
    const labels=histogram?tile.bin_edges.slice(0,-1).map((v,i)=>`${v} – ${tile.bin_edges[i+1]}`):tile.labels;
    return `<details class="ex-chart-data"><summary>Data</summary><div class="ex-chart-scroll" tabindex="0" role="region" aria-label="${esc(tile.title)} data"><table class="ex-table"><thead><tr><th scope="col">${histogram?'Bin':'Category'}</th>${tile.series.map(s=>`<th scope="col">${esc(s.label)}</th>`).join('')}</tr></thead><tbody>${labels.map((l,i)=>`<tr><th scope="row">${esc(l)}</th>${tile.series.map(s=>`<td>${esc(s.values[i])}</td>`).join('')}</tr>`).join('')}</tbody></table></div></details>`;
  }
  function svg(model,body,title) {
    return `<div class="ex-chart-scroll" tabindex="0" role="region" aria-label="${esc(title)}"><svg class="ex-chart-svg" width="${model.width}" height="${model.height}" viewBox="0 0 ${model.width} ${model.height}" role="img" aria-label="${esc(title)}"><title>${esc(title)}</title>${body}</svg></div>`;
  }
  function render(tile) {
    const m=layout(tile);if(!m)return '';
    if(m.kind==='formula')return `<div class="ex-chart-formula"><p>${esc(m.expression)}</p><dl>${m.variables.map(v=>`<dt>${esc(v.symbol)}</dt><dd>${esc(v.meaning)}</dd>`).join('')}</dl></div>${caption(tile)}`;
    let content='';
    if(m.kind==='metric'||m.kind==='gauge'){
      content=`<div class="ex-chart-metric"><strong>${esc(tile.value)} <small>${esc(tile.unit)}</small></strong><span>${esc(tile.label)}</span></div>`;
      if(m.kind==='gauge')content+=`<svg class="ex-chart-gauge" viewBox="0 0 320 20" role="img" aria-label="${esc(`${tile.value} ${tile.unit}; range ${m.min} to ${m.max}`)}"><rect class="ex-chart-track" x="1" y="2" width="318" height="16" rx="4"/><rect class="ex-chart-fill" x="1" y="2" width="${318*m.ratio}" height="16" rx="4"/></svg><div class="ex-chart-range"><span>${esc(m.min)}</span><span>${esc(m.max)}</span></div>`;
    }else if(m.kind==='donut'){
      const circumference=2*Math.PI*64;
      content=`<div class="ex-chart-donut"><svg viewBox="0 0 160 160" role="img" aria-label="${esc(tile.title)}"><title>${esc(tile.title)}</title><circle class="ex-chart-ring-track" cx="80" cy="80" r="64"/>${m.segments.filter(s=>s.part>0).map(s=>`<circle class="ex-chart-ring ${cls(s.tone)}" cx="80" cy="80" r="64" stroke-dasharray="${s.part*circumference} ${Math.max(0,1-s.part)*circumference}" stroke-dashoffset="${-s.start*circumference}" transform="rotate(-90 80 80)"><title>${esc(`${s.label}: ${s.value} ${tile.unit}`)}</title></circle>`).join('')}${svgText(80,79,fmt(m.total),'middle','ex-chart-total')}${svgText(80,96,short(tile.unit,15))}</svg>${legend(m.segments.map(s=>({...s,label:`${s.label}: ${fmt(s.part*100)}% (${s.value})` })))}</div>`;
    }else if(m.kind==='heatmap'){
      const n=tile.labels.length;
      let body=tile.labels.map((l,c)=>svgText(116+(c+.5)*(m.width-128)/n,24,short(l,5))).join('');
      body+=tile.series.map((s,r)=>svgText(108,60+r*42,short(s.label,12),'end')).join('');
      body+=m.cells.map(c=>`<g><rect class="ex-chart-heat-${c.level}" x="${c.x}" y="${c.y}" width="${c.w}" height="${c.h}" rx="3"/><title>${esc(`${tile.series[c.r].label} / ${tile.labels[c.c]}: ${c.value} ${tile.unit}`)}</title>${svgText(c.x+c.w/2,c.y+c.h/2+4,String(Number(c.value.toPrecision(3))),'middle','ex-chart-heat-label')}</g>`).join('');
      content=svg(m,body,tile.title)+`<div class="ex-chart-range"><span>${esc(fmt(m.min))}</span><span>Linear color scale · ${esc(tile.unit)}</span><span>${esc(fmt(m.max))}</span></div>`;
    }else{
      const p=m.plot;
      let body=m.ticks.map(t=>`<path class="ex-chart-gridline" d="M${p.x} ${t.y}H${p.x+p.w}"/>${svgText(p.x-8,t.y+4,axisFmt(t.value),'end')}`).join('');
      body+=`<path class="ex-chart-axis" d="M${p.x} ${p.y}V${p.y+p.h}H${p.x+p.w}"/>`;
      if(m.zero!==null)body+=`<path class="ex-chart-zero" d="M${p.x} ${m.zero}H${p.x+p.w}"/>`;
      for(const s of m.marks){
        if(m.kind==='line'){
          body+=`<polyline class="ex-chart-line ${cls(s.tone)}" points="${s.marks.map(v=>`${v.x},${v.y}`).join(' ')}"/>`;
          body+=s.marks.map(v=>`<circle class="ex-chart-fill ${cls(s.tone)}" cx="${v.x}" cy="${v.y}" r="3.5"><title>${esc(`${s.label} / ${v.label}: ${v.value}`)}</title></circle>`).join('');
        }else body+=s.marks.map(v=>`<rect class="ex-chart-fill ${cls(s.tone)}" x="${v.x}" y="${v.y}" width="${v.w}" height="${v.h}"><title>${esc(`${s.label} / ${v.label}: ${v.value}`)}</title></rect>`).join('');
      }
      body+=m.thresholds.map(t=>`<path class="ex-chart-threshold ${cls(t.tone)}" d="M${p.x} ${t.y}H${p.x+p.w}"><title>${esc(`${t.label}: ${t.value}`)}</title></path>`).join('');
      body+=m.xTicks.map((t,i)=>svgText(t.x,p.y+p.h+17,short(typeof t.label==='number'?axisFmt(t.label):t.label,10),t.x===p.x?'start':t.x===p.x+p.w?'end':'middle')).join('');
      // Label sparse, non-negative bars directly; the full dataset stays in the table.
      if(m.kind==='bar'&&m.marks.length===1&&m.marks[0].marks.length<=6&&m.marks[0].marks.every(v=>v.value>=0&&axisFmt(v.value).length*10<=m.plot.w/m.marks[0].marks.length-8)&&!m.thresholds.length){
        body+=m.marks[0].marks.map(v=>svgText(v.x+v.w/2,v.y-5,axisFmt(v.value),'middle','ex-chart-value')).join('');
      }
      const axis=m.kind==='histogram'?`Count density (count / ${tile.unit||'unit'})`:tile.unit;
      body+=svgText(p.x,15,short(axis,48),'start');
      if(m.kind==='histogram')body+=svgText(p.x+p.w,p.y+p.h+35,tile.unit,'end');
      content=svg(m,body,tile.title)+legend([...tile.series,...m.thresholds.map(t=>({...t,label:`${t.label}: ${t.value} ${tile.unit}`}))]);
    }
    if(tile.type==='chart')content+=dataTable(tile);
    return content+`<p class="ex-chart-provenance">${esc({illustrative:'Illustrative data',observed:'Observed data',derived:'Derived data'}[tile.data_kind])}${tile.source?' · '+esc(tile.source):''}</p>`+caption(tile);
  }
  function caption(tile){return tile.caption?`<p class="ex-chart-caption">${esc(tile.caption)}</p>`:'';}
  return Object.freeze({kinds:Object.freeze([...kinds]),layout,render});
})();
