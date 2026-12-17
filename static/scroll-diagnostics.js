'use strict';
// Opt-in, local-only scroll trace. No document text, URLs, input values,
// account identifiers or touch coordinates are retained or sent to the server.
const EXPLAIN_SCROLL_TRACE=(()=>{
  const MAX_EVENTS=6000, MAX_MS=120000;
  let capture=null,launcher=null;
  const round=n=>Number.isFinite(n)?Math.round(n*100)/100:null;
  const now=c=>round(performance.now()-c.started);
  function add(c,event,fields={}){
    if(c.events.length>=MAX_EVENTS){c.events.splice(0,100);c.dropped+=100}
    c.events.push({ms:now(c),event,...fields});
  }
  function bindGrid(c,grid){
    if(grid===c.grid)return;
    c.mutation?.disconnect();c.resize?.disconnect();c.grid=grid;
    if(grid){
      c.mutation=new MutationObserver(()=>schedule(c,'grid-mutation'));
      c.mutation.observe(grid,{attributes:true,attributeFilter:['class','style']});
      c.resize=new ResizeObserver(()=>schedule(c,'grid-resize'));
      c.resize.observe(grid);
    }
  }
  function sample(c){
    const grid=document.querySelector('#explain-sheet .ex-grid');
    bindGrid(c,grid);
    const vv=window.visualViewport, y=window.scrollY, rect=grid?.getBoundingClientRect();
    let anchor=null;
    if(grid){
      for(const [index,tile] of Array.from(grid.children).entries()){
        const r=tile.getBoundingClientRect();
        if(r.bottom>(vv?.offsetTop??0)&&r.top<(vv?.offsetTop??0)+(vv?.height??innerHeight)){
          anchor={index,top:round(r.top),height:round(r.height)};break;
        }
      }
    }
    add(c,'sample',{
      causes:[...c.causes],scroll_y:round(y),scroll_height:document.documentElement.scrollHeight,
      viewport:{width:innerWidth,height:innerHeight},
      visual_viewport:vv?{width:round(vv.width),height:round(vv.height),
        top:round(vv.offsetTop),page_top:round(vv.pageTop),scale:round(vv.scale)}:null,
      grid:rect?{top:round(rect.top+y),height:round(rect.height),width:round(rect.width),
        adaptive:grid.classList.contains('ex-sheet-active')}:null,
      anchor,focus_mode:document.body.classList.contains('ex-focus'),
      finger_dy:round(c.fingerDelta),wheel_dy:round(c.wheelDelta),
      wheel_mode:c.wheelMode,nested_scroll:c.nested,
    });
    c.causes.clear();c.fingerDelta=c.wheelDelta=0;c.wheelMode=c.nested=null;
  }
  function schedule(c,cause){
    if(c!==capture||!c.active)return;
    c.causes.add(cause);
    if(c.frame===null)c.frame=requestAnimationFrame(()=>{
      c.frame=null;if(c===capture&&c.active)sample(c);
    });
  }
  function note(kind){
    const c=capture;
    if(!c?.active)return;
    add(c,kind,{scroll_y:round(window.scrollY),height:innerHeight});schedule(c,kind);
  }
  function stop(c,reason){
    if(!c.active)return;
    c.active=false;clearTimeout(c.timer);
    if(c.frame!==null)cancelAnimationFrame(c.frame);
    c.frame=null;c.abort.abort();c.mutation?.disconnect();c.resize?.disconnect();
    c.causes.add(reason);sample(c);c.mutation?.disconnect();c.resize?.disconnect();
    c.duration=now(c);add(c,reason);
    c.status.textContent='Scroll trace ready';c.download.textContent='Download JSON';
  }
  function discard(c){
    c.active=false;clearTimeout(c.timer);
    if(c.frame!==null)cancelAnimationFrame(c.frame);
    c.abort.abort();c.mutation?.disconnect();c.resize?.disconnect();
    c.panel.remove();if(capture===c)capture=null;
  }
  function download(c){
    if(c.active)stop(c,'stop');
    const report={format_version:1,kind:'explain-scroll-trace',
      application_version:typeof session==='undefined'?null:session?.product_version??null,
      duration_ms:c.duration,dropped_events:c.dropped,
      device:{pixel_ratio:devicePixelRatio,max_touch_points:navigator.maxTouchPoints,
        coarse_pointer:matchMedia('(pointer:coarse)').matches},events:c.events};
    const url=URL.createObjectURL(new Blob([JSON.stringify(report)],{type:'application/json'}));
    const a=document.createElement('a');a.href=url;a.download='neon-explain-scroll-trace.json';
    document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);
    discard(c);arm();
  }
  function start(){
    if(capture)return;
    launcher?.remove();launcher=null;
    const panel=document.createElement('aside');panel.className='ex-scroll-trace-panel';
    panel.setAttribute('aria-label','Scroll diagnostics');
    panel.innerHTML='<span role="status">Recording scroll</span><button type="button">Stop &amp; download</button><button type="button">Discard</button>';
    const [status,downloadButton,cancel]=panel.children;
    const c={active:true,started:performance.now(),events:[],dropped:0,
      frame:null,causes:new Set(),abort:new AbortController(),grid:null,
      fingerDelta:0,wheelDelta:0,wheelMode:null,lastTouchY:null,nested:null,
      panel,status,download:downloadButton};
    capture=c;document.body.append(panel);
    downloadButton.addEventListener('click',()=>download(c));
    cancel.addEventListener('click',()=>{discard(c);arm()});
    const listen=(target,event,fn,extra={})=>target?.addEventListener(event,fn,{passive:true,signal:c.abort.signal,...extra});
    listen(document,'scroll',e=>{
      const target=e.target;
      if(target===document||target===document.documentElement||target===document.body)schedule(c,'page-scroll');
      else if(target instanceof Element){
        c.nested={kind:target.closest('.ex-tile')?'tile':target.closest('.ex-chat-panel')?'chat':'other',
          top:round(target.scrollTop),left:round(target.scrollLeft)};
        schedule(c,'nested-scroll');
      }
    },{capture:true});
    listen(window,'resize',()=>{add(c,'window-resize',{width:innerWidth,height:innerHeight,scroll_y:round(window.scrollY)});schedule(c,'window-resize')});
    listen(window.visualViewport,'resize',()=>schedule(c,'visual-resize'));
    listen(window.visualViewport,'scroll',()=>schedule(c,'visual-scroll'));
    listen(document,'touchstart',e=>{c.lastTouchY=e.touches.length===1?e.touches[0].clientY:null;schedule(c,'touch-start')},{capture:true});
    listen(document,'touchmove',e=>{
      if(e.touches.length===1){
        const y=e.touches[0].clientY;
        if(c.lastTouchY!==null)c.fingerDelta+=y-c.lastTouchY;
        c.lastTouchY=y;
      }else c.lastTouchY=null;
      schedule(c,'touch-move');
    },{capture:true});
    for(const name of ['touchend','touchcancel'])listen(document,name,()=>{c.lastTouchY=null;schedule(c,name)},{capture:true});
    listen(document,'wheel',e=>{c.wheelDelta+=e.deltaY;c.wheelMode=e.deltaMode;schedule(c,'wheel')},{capture:true});
    listen(document,'focusin',e=>{
      const target=e.target;
      add(c,'focus',{region:target.closest?.('.ex-chat-panel')?'chat':target.closest?.('.ex-tile')?'tile':
        target.closest?.('.ex-scroll-trace-panel')?'diagnostics':target.closest?.('.ex-controls')?'controls':'other'});
      schedule(c,'focus');
    },{capture:true});
    listen(window,'pagehide',()=>discard(c));
    add(c,'start');schedule(c,'start');
    c.timer=setTimeout(()=>stop(c,'timeout'),MAX_MS);
  }
  function arm(){
    // An explicit URL parameter avoids adding controls to the normal sheet or
    // changing its measured geometry while we investigate the jump.
    if(capture||launcher?.isConnected||new URLSearchParams(window.location.search).get('scroll-trace')!=='1')return;
    launcher=document.createElement('aside');launcher.className='ex-scroll-trace-panel';
    const button=document.createElement('button');button.type='button';button.textContent='Record scroll';
    launcher.append(button);document.body.append(launcher);
    button.addEventListener('click',start);
  }
  return Object.freeze({arm,note});
})();
