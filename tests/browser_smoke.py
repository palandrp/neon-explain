import json, os, sys
from pathlib import Path
from playwright.sync_api import sync_playwright
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root));sys.path.insert(0,str(root/'visual'))
FIXTURES={d["id"]:d for d in (json.loads(p.read_text()) for p in (root/"catalog").glob("*.json"))}
SEED=FIXTURES["devops-approach"]
from neon_explain.schema import validate
# Browser harness mimics the documented Core extension globals. Not an integration test of Core.
base='''<style>:root{color-scheme:dark;--bg:#090c14;--panel:#101622;--panel2:#151d2a;--line:#273447;--text:#e6edf8;--muted:#90a2b9;--cyan:#43f2db;--pink:#ff63bf;--red:#ff7790;--amber:#ffcb77;--blue:#83adff;font-family:Inter,ui-sans-serif,system-ui,sans-serif;font-size:14px}*{box-sizing:border-box}body{margin:0;background:radial-gradient(ellipse at 75% 0,#162034 0,transparent 46%),var(--bg);color:var(--text)}button{cursor:pointer;border:1px solid var(--line);border-radius:7px;background:var(--panel2);padding:8px 12px;color:var(--text);font:inherit}h1,h2,h3,p{margin:0}.shell{display:grid;grid-template-columns:214px minmax(0,1fr);min-height:100vh}.side{position:sticky;top:0;height:100vh;background:#0a0f19;border-right:1px solid var(--line);padding:22px 15px;display:flex;flex-direction:column;gap:22px}.main{padding:25px 40px;min-width:0}.top{display:flex;justify-content:space-between;align-items:center;margin-bottom:22px}.brand{font-size:17px;font-weight:800;letter-spacing:1px}.brand span{color:var(--pink)}.eyebrow{font-size:11px;letter-spacing:2px;color:var(--cyan)}.nav{display:grid;gap:4px}.nav button{border:0;text-align:left;background:none;color:var(--muted);padding:11px 12px}.nav button.active{color:var(--cyan);background:#14312f;border-left:2px solid var(--cyan)}.sidefoot{margin-top:auto;display:grid;gap:8px}@media(max-width:760px){.shell{display:block}.side{position:relative;height:auto}}</style>'''
core='''const NEON_UI={guide:{pages:{}}};const esc=v=>String(v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));const attr=esc;let session={user:{role:'admin'}},page='dashboard',state={display:{id:'devops-approach',revision:1,display_revision:1},catalog:[],explanation:RECORD};let api=async path=>{if(path.includes('/active'))return {display:state.display,explanation:state.explanation};if(path.includes('display'))return state.display;if(path.includes('document'))return state.explanation;if(path.includes('catalog')){window.lastCatalogQuery=path;return state.catalog}};function toast(message){throw Error(message)}function renderView(){document.querySelector('#view').innerHTML='<div class=guide-context>Core guide</div>'+(NEON_UI.views()[page]||(()=>'<div>System page</div>'))();NEON_UI.bind(page)}async function enterPage(p){page=p;await NEON_UI.enter(p);renderView()}document.addEventListener('click',async e=>{const b=e.target.closest('button');if(!b)return;if(b.dataset.nav)await enterPage(b.dataset.nav);else await NEON_UI.action(b.dataset,b)});'''.replace('RECORD',json.dumps({'document':SEED,'revision':1},ensure_ascii=False))
html='<!doctype html><meta charset=utf-8>'+base+'<style>'+ (root/'visual/static/visual-assets.css').read_text()+(root/'visual/static/tiles.css').read_text()+(root/'static/explain.css').read_text()+(root/'visual/static/diagrams.css').read_text()+(root/'visual/static/charts.css').read_text()+'</style><body><div class=shell><aside class=side><div class=brand>NEON <span>//</span> EXPLAIN</div><div class=eyebrow>EXPLANATIONS</div><nav class=nav><button class=active data-nav=dashboard>01 Explain</button><button data-nav=catalog>02 Catalog</button><button data-nav=audit>03 Audit trail</button><button data-nav=users>04 Access control</button></nav><div class=sidefoot><small>Local account · admin</small><button>Sign out</button><small>Product / Core</small></div></aside><main class=main><header class=top><div><div class=eyebrow>VISUAL REFERENCE</div><h1>Explain</h1></div><button>↻ Refresh</button></header><div id=view></div></main></div><script>'+core+'\n'+(root/'static/ui-config.js').read_text()+'\n'+(root/'visual/static/visual-assets.js').read_text()+'\n'+(root/'visual/static/diagrams.js').read_text()+'\n'+(root/'visual/static/charts.js').read_text()+'\n'+(root/'visual/static/renderer.js').read_text()+'\n'+(root/'static/chat.js').read_text()+'\n'+(root/'static/scroll-diagnostics.js').read_text()+'\n'+(root/'static/app.js').read_text()+'\nNEON_UI.onLoad();renderView();</script>'
# Exercise the same renderer with an unrelated, deliberately narrow document.
item = dict(label='Queue', body='x'*120, tone='cyan', icon='lucide:package')
base_tile = dict(title='Generic component', span=2, tone='cyan', icon='lucide:network')
fixture = dict(schema_version=1, id='queue-demo', title='Queue semantics', subtitle='Independent renderer fixture', language='en', tags=['queue'], sources=[], tiles=[
    dict(base_tile, id='facts', type='list', items=[item]),
    dict(base_tile, id='matrix', type='table', headers=['Key','Value'], rows=[['identifier','x'*240]],cell_icons=[{'row':0,'column':1,'icons':['brand:docker','brand:kubernetes']}]),
    dict(base_tile, id='stages', type='flow', items=[item]*7),
    dict(base_tile, id='states', type='levels', items=[item]*6),
    dict(base_tile, id='links', type='graph', nodes=[
        dict(id='a',lines=['Producer'],x=10,y=80,w=120,h=50,tone='blue',icon='lucide:server'),
        dict(id='b',lines=['Consumer'],x=420,y=80,w=120,h=50,tone='pink')],
        edges=[{'from':'a','to':'b'},{'from':'b','to':'a'}],caption='Bidirectional control')])
validate(fixture)

with sync_playwright() as p:
    b=p.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH','/usr/bin/chromium'),args=['--no-sandbox'])
    pg=b.new_page(viewport={'width':1920,'height':1080},device_scale_factor=1)
    errors=[];pg.on('pageerror',lambda e:errors.append(str(e)))
    pg.set_content(html);pg.wait_for_selector('.ex-tile')
    assert pg.locator('.ex-tile').count()==14
    assert not pg.locator('.guide-context').is_visible()
    assert pg.locator('#ex-connection').text_content()=='Following shared display'
    def check_focus_fhd():
        # Fit at normal scale or scroll; font metrics vary across hosts.
        sizing = pg.evaluate("""async()=>{
            await document.fonts.ready;
            const sheet=document.querySelector('#explain-sheet');
            const scale=sheet.style.getPropertyValue('--ex-scale');
            const rect=sheet.getBoundingClientRect();
            const available=innerHeight-rect.top-scrollY-54;
            sheet.style.setProperty('--ex-scale','1');
            const base=sheet.getBoundingClientRect().height;
            sheet.style.setProperty('--ex-scale',scale);
            return {scale:Number(scale),height:rect.height,base,available,
                    bottom:rect.bottom+scrollY,viewport:innerHeight};
        }""")
        assert sizing['scale']>=1, sizing
        assert pg.evaluate('document.documentElement.scrollWidth<=innerWidth'), sizing
        if sizing['base']<=sizing['available']:
            assert sizing['height']<=sizing['available']+1, sizing
        else:
            assert sizing['scale']==1, sizing
        # Keep the existing Full HD scroll budget for dense shipped sheets.
        assert sizing['bottom']<=sizing['viewport']+350, sizing
        if sizing['bottom']>sizing['viewport']:
            assert pg.evaluate("""()=>{
                const sheet=document.querySelector('#explain-sheet');
                const y=scrollY;
                window.scrollTo(0,Math.ceil(sheet.getBoundingClientRect().bottom+y-innerHeight));
                const reachable=sheet.getBoundingClientRect().bottom<=innerHeight+1;
                window.scrollTo(0,y);
                return reachable;
            }"""), sizing
        print('DevOps Full HD focus:',sizing)
        return sizing
    assert pg.evaluate('document.documentElement.scrollWidth<=innerWidth')
    assert pg.locator('.ex-diagram-svg').count()==2
    assert pg.locator('.ex-tile .ex-asset').count()>40
    pg.get_by_text('Focus view',exact=True).click()
    check_focus_fhd()
    # Exercise the scroll fallback even on hosts with compact fonts.
    dense=pg.add_style_tag(content='#explain-sheet{min-height:calc(100vh + 80px)}')
    pg.evaluate('fitExplainSheet()')
    assert check_focus_fhd()['bottom']>1080
    dense.evaluate('e=>e.remove()');pg.evaluate('fitExplainSheet()')
    # SVG labels and nested icon dimensions must survive viewBox scaling.
    assert pg.locator('.ex-diagram-title').evaluate_all('els=>els.every(e=>parseFloat(getComputedStyle(e).fontSize)*e.getScreenCTM().a>=12)')
    assert pg.locator('.ex-diagram-svg .ex-asset-positioned').evaluate_all('els=>els.every(e=>e.width.baseVal.value>=30)')
    assert pg.locator('.ex-cell-labeled').filter(has_text='GitLab CI').locator('svg').count()==1
    assert pg.locator('.ex-levels>.ex-item').first.bounding_box()['y']>pg.locator('.ex-levels>.ex-item').last.bounding_box()['y']
    print('DevOps desktop and focus sizing passed')
    pg.keyboard.press('Escape');assert not pg.locator('body').evaluate("e=>e.classList.contains('ex-focus')")
    pg.evaluate("state.explanation.document.title='<img src=x onerror=alert(1)>';NEON_UI.onLoad();renderView()")
    assert pg.locator('#explain-sheet img').count()==0
    pg.set_viewport_size({'width':390,'height':844})
    assert pg.evaluate('document.documentElement.scrollWidth<=innerWidth')
    pg.set_viewport_size({'width':1920,'height':1080})
    pg.get_by_role('button',name='Focus view').focus()
    pg.evaluate("state.display={id:'new-sheet',revision:2,display_revision:1};state.explanation={revision:2,document:{...state.explanation.document,id:'new-sheet',title:'New active sheet'}};pollExplain()")
    pg.get_by_role('heading',name='New active sheet').wait_for()
    assert pg.evaluate("document.activeElement.dataset.exFocus==='1'")
    pg.get_by_role('button',name='Catalog ↗').click();pg.locator('#ex-search').fill('tile topic')
    pg.wait_for_function("window.lastCatalogQuery.includes('query=tile%20topic')")
    pg.get_by_role('button',name='Follow agent display').click();pg.get_by_role('heading',name='New active sheet').wait_for()
    # Delay the preview fetch, navigate away, then release its stale response.
    pg.evaluate("""async()=>{
      const original=api;let release;
      api=path=>path.includes('/document')?new Promise(resolve=>release=()=>resolve(state.explanation)):original(path);
      await enterPage('catalog');
      const pending=NEON_UI.action({exOpen:'new-sheet'});
      await enterPage('dashboard');release();await pending;api=original;
      if(!explainFollow)throw Error('Stale preview changed the display mode');
    }""")
    pg.evaluate("""doc=>{state.display={id:doc.id,revision:3,display_revision:2};state.explanation={document:doc,revision:3};NEON_UI.onLoad();renderView()}""",fixture)
    assert pg.locator('.ex-tile').count()==5
    assert pg.locator('.ex-tile>header>.ex-asset').count()==5
    assert pg.locator('.ex-item>.ex-asset').count()==14
    assert pg.locator('.ex-cell-assets .ex-asset-brand').count()==2
    assert pg.locator('.ex-graph .ex-asset-positioned').count()==1
    assert pg.locator('.ex-cell-assets .ex-asset-brand').first.get_attribute('fill')=='#2496ED'
    assert pg.locator('.ex-graph .ex-asset-positioned').evaluate('e=>e.getBBox().width>0')
    assert pg.evaluate("NEONVisualAssets.renderIcon('<script>') === ''")
    assert pg.locator('#explain-sheet').evaluate("e=>Number(e.style.getPropertyValue('--ex-scale'))>=1"), 'Dense fixture must not shrink'
    assert pg.locator('.ex-type-flow .ex-flow').evaluate("e=>getComputedStyle(e).display==='grid'")
    assert pg.locator('.ex-graph-scroll').evaluate('e=>e.scrollWidth>e.clientWidth')
    paths=pg.locator('.ex-edge').evaluate_all("els=>els.map(e=>e.getAttribute('d'))")
    assert len(paths)==2 and all(' Q' in path for path in paths) and paths[0]!=paths[1]
    assert 'Producer → Consumer' in pg.locator('svg desc').text_content()
    for width in (1920,1024,390,320):
        pg.set_viewport_size({'width':width,'height':1080})
        assert pg.evaluate('document.documentElement.scrollWidth<=innerWidth'),width
    # The chat panel remains mounted, with draft and history intact, while the agent switches sheets.
    pg.set_viewport_size({'width':1920,'height':1080})
    pg.evaluate("state.chat_enabled=true;renderView()")
    def geometry():
        return pg.locator('#explain-sheet, .ex-tile').evaluate_all("els=>els.map(e=>{const r=e.getBoundingClientRect();return [r.x,r.y,r.width,r.height]})")
    for width in (1920,1440,1024,390,320):
        pg.set_viewport_size({'width':width,'height':1080})
        before=geometry()
        pg.get_by_role('button',name='Agent chat').click()
        assert geometry()==before, ('composer reflow',width)
        assert pg.locator('.ex-chat-bar').bounding_box()['height']==40
        assert not pg.locator('.ex-chat-history').is_visible()
        pg.get_by_role('button',name='Chat history').click()
        assert pg.locator('.ex-chat-history').is_visible()
        assert geometry()==before, ('history reflow',width)
        assert pg.evaluate('document.documentElement.scrollWidth<=innerWidth'),width
        pg.keyboard.press('Escape')
        assert not pg.locator('.ex-chat-history').is_visible()
        pg.get_by_role('button',name='Close chat').click()
        assert geometry()==before
    pg.set_viewport_size({'width':1920,'height':1080})
    pg.get_by_role('button',name='Focus view',exact=True).click()
    before=geometry()
    pg.get_by_role('button',name='Agent chat').click()
    assert geometry()==before
    pg.get_by_role('button',name='Chat history').click()
    assert geometry()==before
    pg.keyboard.press('Escape')
    assert pg.locator('body').evaluate("e=>e.classList.contains('ex-focus')")
    pg.get_by_role('button',name='Close chat').click()
    pg.get_by_role('button',name='Exit focus').click()
    pg.get_by_role('button',name='Agent chat').click()
    pg.locator('#ex-chat-input').fill('Rearrange the sheet')
    pg.evaluate("""()=>{const original=api;api=async(path,body)=>{
      if(path==='/api/explain/chat'){window.sentChat=body;return new Promise(resolve=>window.finishChat=resolve)}
      return original(path,body)}}""")
    pg.locator('#ex-chat-input').press('Enter')
    pg.wait_for_function('window.sentChat?.messages[0].content==="Rearrange the sheet"')
    pg.evaluate("""doc=>{state.display={id:doc.id,revision:4,display_revision:3};state.explanation={document:doc,revision:4};pollExplain()}""",SEED)
    pg.get_by_role('heading',name=SEED['title'],exact=True).wait_for()
    assert pg.locator('.ex-tile').count()==14
    assert pg.locator('.ex-chat-panel').is_visible()
    assert not pg.locator('.ex-chat-history').is_visible()
    assert pg.locator('.ex-chat-status').text_content()=='Working'
    assert pg.locator('.ex-chat-panel').get_attribute('data-busy')=='true'
    pg.get_by_role('button',name='Chat history').click()
    assert pg.locator('.ex-chat-log').get_by_text('Rearrange the sheet').is_visible()
    pg.evaluate("window.finishChat({reply:'<img src=x onerror=alert(1)> Done'})")
    pg.locator('.ex-chat-log').get_by_text('<img src=x onerror=alert(1)> Done').wait_for()
    assert pg.locator('.ex-chat-log img').count()==0
    assert pg.locator('.ex-chat-status').text_content()=='Reply ready'
    pg.get_by_role('button',name='Close history').click()
    assert not pg.locator('.ex-chat-history').is_visible()
    pg.locator('#ex-chat-input').fill('Keep this draft')
    pg.evaluate("""()=>{state.display={...state.display,revision:5};state.explanation={revision:5,document:{...state.explanation.document,tiles:[...state.explanation.document.tiles].reverse()}};pollExplain()}""")
    pg.wait_for_function("document.querySelector('.ex-kicker').textContent.includes('r5')")
    assert pg.locator('#ex-chat-input').input_value()=='Keep this draft'
    assert pg.locator('.ex-tile').first.locator('h2').text_content()==SEED['tiles'][-1]['title']
    # Switch sheets during an outstanding chat request.
    sre=FIXTURES['sre-approach']
    pg.locator('#ex-chat-input').fill('Explain SRE')
    pg.locator('#ex-chat-input').press('Enter')
    pg.wait_for_function("window.sentChat.messages.at(-1).content==='Explain SRE'")
    pg.evaluate("""doc=>{state.display={id:doc.id,revision:1,display_revision:4};state.explanation={document:doc,revision:1};pollExplain()}""",sre)
    pg.get_by_role('heading',name=sre['title'],exact=True).wait_for()
    assert pg.locator('.ex-tile').count()==16
    assert pg.locator('.ex-chat-status').text_content()=='Working'
    assert pg.locator('.ex-type-cycle').count()==1
    assert pg.locator('.ex-type-metric').count()==1
    assert pg.locator('.ex-type-chart').count()==1
    assert pg.locator('.ex-chart-provenance').count()==2
    assert pg.locator('.ex-chart-value').all_text_contents()==['432','43.2','4.32']
    assert pg.locator('.ex-diagram-hub').count()==1
    for width,height in ((1920,1080),(2048,1152),(2560,1440),(3840,2160)):
        pg.set_viewport_size({'width':width,'height':height})
        pg.evaluate('fitExplainSheet()')
        sizing=pg.locator('#explain-sheet').evaluate("""e=>({scale:Number(e.style.getPropertyValue('--ex-scale')), bottom:e.getBoundingClientRect().bottom, width:e.clientWidth, font:parseFloat(getComputedStyle(e).fontSize)})""")
        assert sizing['scale']>=1, (width,height,sizing)
        if width>=2560:
            assert sizing['scale']>1, sizing
            assert sizing['bottom']<=height, (width,height,sizing)
        else: assert sizing['bottom']<=height+350, (width,height,sizing)
        assert pg.evaluate('document.documentElement.scrollWidth<=innerWidth'), sizing
        assert sizing['width']>=width-260, sizing
        print(f'SRE {width}x{height}: {sizing}')
    pg.set_viewport_size({'width':1920,'height':1080})
    pg.evaluate('fitExplainSheet()')
    pg.set_viewport_size({'width':390,'height':844})
    assert pg.evaluate('document.documentElement.scrollWidth<=innerWidth')
    pg.set_viewport_size({'width':1920,'height':1080})
    print('SRE large desktop fit and mobile width')
    pg.evaluate("window.finishChat({reply:'SRE selected'})")
    pg.wait_for_function("document.querySelector('.ex-chat-status').textContent==='Reply ready'")
    pg.evaluate("""doc=>{state.display={id:doc.id,revision:1,display_revision:5};state.explanation={document:doc,revision:1};pollExplain()}""",SEED)
    pg.get_by_role('heading',name=SEED['title'],exact=True).wait_for()
    assert pg.locator('.ex-tile').count()==14
    assert pg.locator('.ex-chat-panel').is_visible()
    print('DevOps → SRE → DevOps (imported sheets), chat preserved')
    pg.set_viewport_size({'width':320,'height':844});assert pg.evaluate('document.documentElement.scrollWidth<=innerWidth')
    pg.evaluate("state.display={id:null,revision:null,display_revision:6};state.explanation=null;pollExplain()")
    pg.get_by_role('heading',name='No explanation selected').wait_for()
    assert pg.locator('.ex-chat-panel').is_visible()
    pg.evaluate("doc=>{state.display={id:doc.id,revision:1,display_revision:7};state.explanation={document:doc,revision:1};pollExplain()}",SEED)
    pg.get_by_role('heading',name=SEED['title'],exact=True).wait_for()
    pg.get_by_role('button',name='Close chat').click()
    print('Overlay geometry, history, live sheet switch, tile reordering and chat continuity passed')
    pg.get_by_role('button',name='Catalog ↗').click()
    pg.evaluate("explainCatalog=[{id:'long-id',title:'X'.repeat(120),subtitle:'Y'.repeat(280),tags:['Z'.repeat(48)],language:'en',revision:1,tile_count:1}];renderView()")
    assert pg.evaluate('document.documentElement.scrollWidth<=innerWidth')
    # Localized documents and keyboard controls.
    pg.set_viewport_size({'width':1920,'height':1080})
    ru=FIXTURES['devops-approach--l10n--ru']
    locales=[{'id':SEED['id'],'language':'en','revision':1,'stale':False},{'id':ru['id'],'language':'ru','revision':1,'stale':False}]
    pg.evaluate("""([en,ru,locales])=>{state.explanation={document:en,revision:1,localizations:locales};state.display={id:en.id,revision:1,display_revision:8};explainFollow=true;explainRecord=state.explanation;explainDisplay=state.display;const original=api;window.localeRequests=[];api=(path,body)=>{
      if(!path.includes('/document?id='))return original(path,body);
      const id=decodeURIComponent(path.split('=')[1]);window.localeRequests.push(id);
      return Promise.resolve({document:id===ru.id?ru:en,revision:1,localizations:locales});
    };return enterPage('dashboard')}""",[SEED,ru,locales])
    pg.locator('body').click(position={'x':2,'y':2})
    pg.keyboard.press('f');assert pg.locator('body').evaluate("e=>e.classList.contains('ex-focus')")
    pg.keyboard.press('f');assert not pg.locator('body').evaluate("e=>e.classList.contains('ex-focus')")
    pg.keyboard.press('l')
    picker=pg.locator('#ex-locale-list')
    assert picker.is_visible() and picker.evaluate('e=>e===document.activeElement')
    selected=picker.locator('[aria-selected="true"]')
    assert selected.get_attribute('data-locale-id')==SEED['id']
    pg.keyboard.press('l');assert selected.get_attribute('data-locale-id')==ru['id']
    assert pg.locator('#ex-locale').input_value()==SEED['id'] and pg.evaluate('explainFollow')
    pg.keyboard.press('ArrowUp');assert selected.get_attribute('data-locale-id')==SEED['id']
    pg.keyboard.press('ArrowDown');assert selected.get_attribute('data-locale-id')==ru['id']
    pg.keyboard.press('Escape');assert not picker.count() and pg.evaluate('explainFollow')
    assert pg.locator('#ex-locale').input_value()==SEED['id'] and pg.evaluate('window.localeRequests')==[]
    pg.keyboard.press('l')
    assert picker.is_visible() and picker.evaluate('e=>e===document.activeElement')
    assert selected.get_attribute('data-locale-id')==SEED['id']
    pg.keyboard.press('l')
    assert selected.get_attribute('data-locale-id')==ru['id']
    pg.keyboard.press('Enter')
    assert not picker.count() and pg.evaluate('window.localeRequests')==[ru['id']]
    pg.wait_for_function("document.querySelector('#explain-sheet').lang==='ru'")
    pg.keyboard.press('l');pg.keyboard.press('l');assert selected.get_attribute('data-locale-id')==SEED['id']
    pg.keyboard.press('Tab');assert not picker.count() and pg.locator('#ex-locale').input_value()==ru['id']
    assert pg.evaluate('window.localeRequests')==[ru['id']]
    assert pg.locator('#ex-connection').text_content()=='Local preview'
    assert pg.locator('.ex-tile').count()==14
    context=pg.evaluate('explainChatContext()')
    assert context['view']=={'mode':'local_preview','document_id':ru['id'],'revision':1}
    # Export the open locale, keeping its revision selected even beyond the first history page.
    pg.evaluate("""()=>{
      const dialog=document.createElement('dialog');dialog.id='revision-test-modal';document.body.append(dialog);
      window.showModal=html=>{dialog.innerHTML=html;dialog.showModal()};
      window.exportTestApi=api;api=async(path,body)=>{
        if(!path.startsWith('/api/explain/revisions?'))return exportTestApi(path,body);
        const q=new URLSearchParams(path.split('?')[1]);window.exportTestId=q.get('id');
        const offset=Number(q.get('offset'));
        return Array.from({length:offset===0?100:1},(_,i)=>({revision:101-offset-i,created:'2026-12-15T00:00:00+00:00',archived:false}));
      };
    }""")
    pg.get_by_role('button',name='Export JSON').click()
    pg.wait_for_function("!document.querySelector('#ex-export-revision').disabled")
    assert pg.evaluate('exportTestId')==ru['id']
    assert pg.locator('#ex-export-revision').input_value()=='1'
    pg.locator('#ex-export-revision').select_option('101')
    assert pg.locator('#ex-export-download').get_attribute('href')==f"/api/explain/export?id={ru['id']}&revision=101"
    pg.get_by_role('button',name='Older',exact=True).click()
    pg.wait_for_function("document.querySelector('#ex-export-status').textContent.startsWith('101–101')")
    assert pg.locator('#ex-export-revision').input_value()=='101'
    pg.locator('#ex-export-revision').select_option('1')
    assert pg.locator('#ex-export-download').get_attribute('href')==f"/api/explain/export?id={ru['id']}&revision=1"
    pg.evaluate("""()=>{
      const dialog=document.querySelector('#revision-test-modal');
      dialog.close();dialog.remove();api=exportTestApi;
      delete window.exportTestApi;delete window.showModal;
    }""")
    assert pg.evaluate("""()=>{session.user.role='viewer';try{
      const sheet=document.createElement('div');sheet.innerHTML=explainSheet(explainRecord,explainFollow);
      return !sheet.querySelector('[data-ex-export]');
    }finally{session.user.role='admin'}}""")
    assert pg.evaluate('explainChatContext().view')==context['view']
    assert context['viewport']['width']==pg.locator('#explain-sheet').evaluate('e=>e.clientWidth')
    assert context['viewport']['height']<=1080-54
    assert context['viewport']['focus_mode'] is False
    pg.get_by_role('button',name='Focus view').click()
    focused=pg.evaluate('explainChatContext()')
    assert focused['view']==context['view'] and focused['viewport']['focus_mode'] is True
    assert focused['viewport']['width']>context['viewport']['width']
    pg.set_viewport_size({'width':390,'height':844})
    mobile=pg.evaluate('explainChatContext()')
    assert 0<mobile['viewport']['width']<=390 and 0<mobile['viewport']['height']<=844-54
    assert mobile['view']==context['view']
    pg.set_viewport_size({'width':1920,'height':1080})
    pg.get_by_role('button',name='Exit focus').click()
    pg.locator('#ex-locale').select_option(SEED['id']);pg.wait_for_function("document.querySelector('#explain-sheet').lang==='en'")
    pg.locator('#ex-locale').blur();pg.keyboard.press('a');assert pg.locator('.ex-chat-panel').is_visible()
    pg.locator('#ex-chat-input').press_sequentially('facl');assert pg.locator('#ex-chat-input').input_value()=='facl'
    assert not pg.locator('body').evaluate("e=>e.classList.contains('ex-focus')")
    pg.keyboard.press('Escape');assert not pg.locator('.ex-chat-panel').is_visible()
    # Catalog now focuses search on entry. Test the slash shortcut only
    # outside an editable field; inside search it must remain literal text.
    pg.keyboard.press('c')
    pg.wait_for_function("document.activeElement.id==='ex-search'")
    assert pg.locator('#ex-search').input_value()==''
    pg.keyboard.press('Escape')
    assert pg.locator('#ex-search').evaluate('e=>e!==document.activeElement')
    pg.keyboard.press('/')
    assert pg.locator('#ex-search').evaluate('e=>e===document.activeElement')
    assert pg.locator('#ex-search').input_value()==''
    pg.locator('#ex-search').press_sequentially('facl/')
    pg.keyboard.press('Escape')
    assert pg.locator('#ex-search').input_value()=='facl/'
    assert pg.locator('#ex-search').evaluate('e=>e!==document.activeElement')
    # Catalog focus, responsive directional navigation, native activation,
    # and numeric shortcuts follow the actual role-specific menu.
    pg.evaluate("""()=>{state.catalog=Array.from({length:8},(_,i)=>({id:'card-'+i,title:'Card '+i,subtitle:'Topic',tags:[],language:'en',revision:1,tile_count:1}))}""")
    pg.keyboard.press('2')
    pg.wait_for_function("document.activeElement.id==='ex-search' && document.querySelectorAll('.ex-catalog-card').length===8")
    # Entry from outside the catalog controls follows the visual row geometry.
    def assert_catalog_edges():
        edges=pg.evaluate("""()=>{
            const cards=[...document.querySelectorAll('.ex-catalog-card')];
            const top=Math.min(...cards.map(c=>c.getBoundingClientRect().top));
            const bottom=Math.max(...cards.map(c=>c.getBoundingClientRect().top));
            const row=y=>cards.filter(c=>Math.abs(c.getBoundingClientRect().top-y)<=1)
                .sort((a,b)=>a.getBoundingClientRect().left-b.getBoundingClientRect().left);
            return {ArrowRight:row(top)[0].dataset.exOpen,ArrowUp:row(bottom)[0].dataset.exOpen,
                ArrowLeft:row(bottom).at(-1).dataset.exOpen};
        }""")
        for key,ident in edges.items():
            pg.evaluate('document.activeElement.blur()')
            pg.keyboard.press(key)
            assert pg.evaluate('document.activeElement.dataset.exOpen')==ident, (key,ident)
        pg.evaluate('document.activeElement.blur()')
        pg.keyboard.press('ArrowDown')
        assert pg.locator('#ex-search').evaluate('e=>e===document.activeElement')
    assert_catalog_edges()
    pg.keyboard.press('Tab');assert pg.locator('.ex-catalog-card').first.evaluate('e=>e===document.activeElement')
    pg.keyboard.press('ArrowRight');assert pg.locator('.ex-catalog-card').nth(1).evaluate('e=>e===document.activeElement')
    pg.keyboard.press('ArrowDown')
    assert pg.evaluate("""()=>{const cards=[...document.querySelectorAll('.ex-catalog-card')];return document.activeElement.offsetTop>cards[1].offsetTop}""")
    pg.keyboard.press('ArrowUp');assert pg.locator('.ex-catalog-card').nth(1).evaluate('e=>e===document.activeElement')
    pg.keyboard.press('ArrowUp');assert pg.locator('#ex-search').evaluate('e=>e===document.activeElement')
    pg.keyboard.press('1');assert pg.locator('#ex-search').input_value()=='1'
    pg.locator('#ex-search').fill('fresh')
    pg.keyboard.press('ArrowDown')
    pg.wait_for_function("document.activeElement.dataset.exOpen==='card-0' && window.lastCatalogQuery.includes('query=fresh')")
    pg.keyboard.press('3');pg.wait_for_function("page==='audit'")
    pg.keyboard.press('2');pg.wait_for_function("document.activeElement.id==='ex-search'")
    pg.set_viewport_size({'width':390,'height':844})
    assert_catalog_edges()
    pg.keyboard.press('ArrowDown');pg.keyboard.press('ArrowDown')
    assert pg.locator('.ex-catalog-card').nth(1).evaluate('e=>e===document.activeElement')
    pg.keyboard.press('Enter');pg.wait_for_function("page==='dashboard'")
    assert not pg.evaluate('explainFollow')
    pg.set_viewport_size({'width':1920,'height':1080})
    # Use distinct records so the test observes both document changes.
    pg.evaluate("""docs=>{state.catalog=docs.map(d=>({id:d.id,title:d.title,subtitle:d.subtitle,
        tags:d.tags,language:d.language,revision:1,tile_count:d.tiles.length}))}""",[SEED,ru])
    side=pg.locator('.side')
    assert side.is_visible()
    pg.keyboard.press('f')
    for shortcut,index,doc in [('c',1,ru),('2',0,SEED)]:
        pg.keyboard.press(shortcut)
        pg.wait_for_function("document.activeElement.id==='ex-search'")
        assert not side.is_visible() and pg.get_by_role('button',name='Exit focus').is_visible()
        pg.keyboard.press('ArrowDown')
        if index:
            pg.keyboard.press('ArrowRight')
        pg.keyboard.press('Enter')
        pg.wait_for_function("id=>page==='dashboard' && explainRecord.document.id===id",arg=doc['id'])
        assert not side.is_visible()
    pg.keyboard.press('c');pg.wait_for_function("document.activeElement.id==='ex-search'")
    pg.keyboard.press('Escape');assert not side.is_visible()
    assert pg.locator('#ex-search').evaluate('e=>e!==document.activeElement')
    pg.keyboard.press('Escape');assert side.is_visible()
    pg.keyboard.press('f');assert not side.is_visible()
    pg.get_by_role('button',name='Exit focus').click();assert side.is_visible()
    pg.keyboard.press('f');pg.keyboard.press('3')
    pg.wait_for_function("page==='audit'");assert side.is_visible()
    pg.keyboard.press('1');pg.wait_for_function("page==='dashboard'")
    print('Catalog focus, card navigation and menu shortcuts passed')
    print('Locale switch and keyboard shortcuts passed')
    # A configured fresh session shows the composer without opening the transcript.
    fresh=b.new_page(viewport={'width':1920,'height':1080})
    fresh.on('pageerror',lambda e:errors.append(str(e)))
    fresh.set_content(html.replace('state={display:', 'state={chat_enabled:true,display:'))
    assert fresh.locator('.ex-chat-bar').is_visible()
    assert not fresh.locator('.ex-chat-history').is_visible()
    fresh.close()
    print('Generic renderer, narrow tiles, reciprocal edges, focus, catalog and mobile passed; page errors:',errors)
    diagrams=json.loads((root/'visual/tests/diagram_fixture.json').read_text());validate(diagrams)
    pg.evaluate("""doc=>{state.display={id:doc.id,revision:1,display_revision:12};state.explanation={document:doc,revision:1};explainFollow=true;explainRecord=state.explanation;explainDisplay=state.display;return enterPage("dashboard")}""",diagrams)
    assert pg.locator('.ex-diagram-svg').count()==4
    assert pg.locator('.ex-diagram-svg .ex-asset-positioned').count()>0
    assert pg.locator('.ex-diagram-object').count()==4
    for width in (1920,1024,390,320):
        pg.set_viewport_size({'width':width,'height':1080})
        assert pg.evaluate('document.documentElement.scrollWidth<=innerWidth'),width
        assert pg.locator('.ex-diagram-svg').evaluate_all('els=>els.every(e=>e.getBBox().width>0)')
    pg.set_viewport_size({'width':1920,'height':1080})
    charts=json.loads((root/'visual/tests/chart_fixture.json').read_text());validate(charts)
    pg.evaluate("""doc=>{state.display={id:doc.id,revision:1,display_revision:13};state.explanation={document:doc,revision:1};explainFollow=true;explainRecord=state.explanation;explainDisplay=state.display;return enterPage("dashboard")}""",charts)
    assert pg.locator('.ex-type-chart').count()==5
    assert pg.locator('.ex-type-metric').count()==1
    assert pg.locator('.ex-chart-gauge').count()==1
    assert pg.locator('.ex-chart-formula').count()==1
    assert pg.locator('.ex-chart-provenance').count()==7
    assert pg.locator('.ex-chart-data').count()==5
    pg.locator('.ex-chart-data summary').first.click()
    assert pg.locator('.ex-chart-data table').first.is_visible()
    for width in (1920,1024,390,320):
        pg.set_viewport_size({'width':width,'height':1080})
        assert pg.evaluate('document.documentElement.scrollWidth<=innerWidth'),width
        assert pg.locator('.ex-chart-svg').evaluate_all('els=>els.every(e=>e.getBBox().width>0)')
    # The richer shipped sheets fit on large displays without clipping diagrams.
    for doc in FIXTURES.values():
        validate(doc)
        pg.evaluate("""doc=>{state.display={id:doc.id,revision:1,display_revision:20};state.explanation={document:doc,revision:1};explainFollow=true;explainRecord=state.explanation;explainDisplay=state.display;return enterPage('dashboard')}""",doc)
        if not pg.locator('body').evaluate("e=>e.classList.contains('ex-focus')"):
            pg.get_by_role('button',name='Focus view',exact=True).click()
        for width,height in ((1920,1080),(2560,1440),(3840,2160),(390,844)):
            pg.set_viewport_size({'width':width,'height':height});pg.evaluate('fitExplainSheet()')
            assert pg.evaluate('document.documentElement.scrollWidth<=innerWidth'),(doc['id'],width)
            if width>=1920:
                assert pg.locator('.ex-diagram-scroll').evaluate_all('els=>els.every(e=>e.scrollWidth<=e.clientWidth+1)'),(doc['id'],width)
            if width>=2560:
                assert pg.locator('#explain-sheet').evaluate('e=>e.getBoundingClientRect().bottom<=innerHeight'),(doc['id'],width)
        print('Localized rich sheet:',doc['id'])
    print('Quantitative tiles and data tables passed; page errors:',errors)
    assert not errors
    # Keep the legacy renderer regression above, and exercise the actual production
    # adaptive port in a second page. No stub planner or duplicated geometry engine.
    layout_css=''.join((root/'visual/static'/name).read_text() for name in ('tile-layout.css','sheet-layout.css'))
    layout_js='\n'+'\n'.join((root/'visual/static'/name).read_text() for name in
                            ('tile-layout.js','sheet-layout.js','semantic-layout.js','joint-layout.js'))+'\n'
    adaptive_html=html.replace('</style><body>',layout_css+'</style><body>',1).replace(
        '\nNEON_UI.onLoad();renderView();',layout_js+'NEON_UI.onLoad();renderView();',1)
    adaptive=b.new_page(viewport={'width':1920,'height':1080})
    adaptive.on('pageerror',lambda e:errors.append(str(e)))
    adaptive.set_content(adaptive_html)
    def adaptive_check(doc):
        adaptive.get_by_role('heading',name=doc['title'],exact=True).wait_for()
        adaptive.wait_for_selector('.ex-grid.ex-sheet-active')
        adaptive.evaluate('''async()=>{await document.fonts.ready;
            await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));}''')
        assert adaptive.locator('.ex-tile > header > h2').all_text_contents()==[t['title'] for t in doc['tiles']]
        assert adaptive.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        assert adaptive.evaluate('''()=>{
            const boxes=[...document.querySelectorAll('.ex-grid > .ex-tile')].map(t=>t.getBoundingClientRect());
            return boxes.every((a,i)=>boxes.slice(i+1).every(b=>
              Math.min(a.right,b.right)-Math.max(a.left,b.left)<=1||
              Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)<=1));
        }'''),doc['id']
    adaptive_check(SEED)
    # Opt-in geometry trace: no launcher on an ordinary page; recorded resize
    # and scroll events are local and the user explicitly downloads the trace.
    assert adaptive.locator('.ex-scroll-trace-panel').count()==0
    # The fixture is about:blank; use a real URL in the harness via intercepted navigation.
    trace=b.new_page(viewport={'width':390,'height':640},accept_downloads=True)
    trace.route('http://127.0.0.1:9999/**',lambda route:route.fulfill(status=200,content_type='text/html',body=adaptive_html))
    trace.goto('http://127.0.0.1:9999/?scroll-trace=1')
    trace.wait_for_selector('.ex-grid.ex-sheet-active')
    trace.evaluate('async()=>{await document.fonts.ready;await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))}')
    trace.get_by_role('button',name='Record scroll').click()
    trace.evaluate('window.scrollTo(0,500)')
    trace.wait_for_timeout(150)
    for height in (700,640,700):
        trace.set_viewport_size({'width':390,'height':height})
        trace.wait_for_timeout(350)
    trace.set_viewport_size({'width':420,'height':700})
    trace.wait_for_timeout(350)
    with trace.expect_download() as downloaded:
        trace.get_by_role('button',name='Stop & download').click()
    report=json.loads(Path(downloaded.value.path()).read_text())
    assert report['kind']=='explain-scroll-trace'
    resizes=[event for event in report['events'] if event['event']=='window-resize']
    assert [event['height'] for event in resizes if event['width']==390]==[700,640,700],resizes
    width_resize=next(event for event in resizes if event['width']==420)
    fits=[event for event in report['events'] if event['event']=='layout-fit-start']
    assert not any(resizes[0]['ms']<=event['ms']<width_resize['ms'] for event in fits),fits
    assert any(event['ms']>=width_resize['ms'] for event in fits),fits
    assert any(event['event']=='sample' and event['scroll_y']>0 for event in report['events']),report
    assert SEED['title'] not in json.dumps(report)
    assert 'http://127.0.0.1' not in json.dumps(report)
    trace.get_by_role('button',name='Record scroll').click()
    trace.get_by_role('button',name='Discard').click()
    assert trace.get_by_role('button',name='Record scroll').is_visible()
    trace.close()
    print('Opt-in scroll trace and local JSON download passed')
    adaptive.evaluate("window.oldGrid=document.querySelector('.ex-grid');window.oldTiles=JSON.stringify(explainRecord.document.tiles)")
    adaptive.get_by_role('button',name='Focus view').click()
    adaptive_check(SEED)
    assert adaptive.evaluate("!oldGrid.isConnected&&!oldGrid.classList.contains('ex-sheet-active')&&oldTiles===JSON.stringify(explainRecord.document.tiles)")
    for width,height in ((390,844),(2560,1440)):
        adaptive.set_viewport_size({'width':width,'height':height})
        adaptive.evaluate('fitExplainSheet()')
        adaptive_check(SEED)
    adaptive.evaluate("window.oldGrid=document.querySelector('.ex-grid')")
    adaptive.get_by_role('button',name='Catalog ↗').click()
    assert adaptive.evaluate("!oldGrid.isConnected&&!oldGrid.classList.contains('ex-sheet-active')&&explainLayoutStop===null")
    adaptive.get_by_role('button',name='Follow agent display').click()
    adaptive_check(SEED)
    adaptive.evaluate("""doc=>{state.explanation={document:doc,revision:1};state.display={id:doc.id,revision:1,display_revision:30};return pollExplain()}""",sre)
    adaptive_check(sre)
    adaptive.emulate_media(media='print')
    adaptive.evaluate("window.dispatchEvent(new Event('beforeprint'))")
    assert adaptive.locator('.ex-sheet-active,.ex-layout-active').count()==0
    adaptive.emulate_media(media='screen')
    adaptive.evaluate("window.dispatchEvent(new Event('afterprint'))")
    adaptive_check(sre)
    # Simulate Core replacing its shell without the product's view callback.
    adaptive.evaluate("window.oldGrid=document.querySelector('.ex-grid');document.querySelector('#view').replaceChildren()")
    adaptive.wait_for_function("!oldGrid.isConnected&&!oldGrid.classList.contains('ex-sheet-active')&&explainLayoutStop===null")
    adaptive.close()
    assert not errors
    print('Joint Visual composition, immutable document order, responsive mounts, cleanup and print passed')
    # Exercise the view switch using the same dependency assets
    # served by the product, without replacing the renderer or planner.
    from neon_explain.product import STATIC_ASSETS
    spatial_css=(root/'static'/STATIC_ASSETS['/spatial-canvas.css']).read_text()
    spatial_js='\n'.join((root/'static'/STATIC_ASSETS['/'+name]).read_text() for name in
                          ('formation-layout.js','camera.js','spatial-canvas.js'))
    spatial_html=adaptive_html.replace('</style><body>',spatial_css+'</style><body>',1).replace(
        '\nNEON_UI.onLoad();renderView();','\n'+spatial_js+'\nNEON_UI.onLoad();renderView();',1)
    spatial=b.new_page(viewport={'width':1920,'height':1080})
    spatial.on('pageerror',lambda e:errors.append(str(e)))
    spatial.route('http://127.0.0.1:9999/**',lambda route:route.fulfill(status=200,content_type='text/html',body=spatial_html))
    spatial.goto('http://127.0.0.1:9999/')
    spatial.wait_for_function('explainCanvas!==null')
    spatial.evaluate('async()=>{await document.fonts.ready;await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))}')
    spatial.evaluate('window.originalCanvas=explainCanvas;window.originalPlan=JSON.stringify(explainCanvas.getPlan());window.originalDocument=JSON.stringify(explainRecord.document)')
    assert spatial.locator('.ex-tile').count()==len(SEED['tiles'])
    def canvas_bounds():
        return spatial.evaluate("""async()=>{
          await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
          const rect=s=>document.querySelector(s).getBoundingClientRect();
          const header=rect('.ex-heading'),host=rect('.ex-canvas-host');
          const grid=rect('.ex-grid'),tools=rect('.ex-spatial-tools');
          const viewport=rect('.ex-spatial-viewport');
          return {header:header.toJSON(),top:header.top-viewport.top,
            gap:innerHeight-viewport.bottom, height:viewport.height,
            fills:Math.abs(host.height-viewport.height)<=2,
            fits:grid.top>=header.bottom-1&&grid.bottom<=tools.top+1,
            surface:document.querySelector('.ex-grid').style.transform};
        }""")
    assert spatial.evaluate('NEONSpatialCanvas.supportsFill===true')
    normal=canvas_bounds()
    assert normal['fills'] and normal['fits'] and abs(normal['top'])<=1, normal
    assert 0<=normal['gap']<=2, normal
    spatial.evaluate('explainCanvas.pan(75,-40)')
    moved=canvas_bounds()
    assert normal['header']==moved['header'] and normal['surface']!=moved['surface']
    spatial.evaluate('explainCanvas.overview()')
    spatial.get_by_role('button',name='Focus view',exact=True).click()
    focused=canvas_bounds()
    assert focused['fills'] and focused['fits'] and 0<=focused['gap']<=2, focused
    assert focused['height']>normal['height'] and focused['height']>=1078, focused
    spatial.set_viewport_size({'width':2560,'height':1440})
    large=canvas_bounds()
    assert large['fills'] and large['fits'] and large['height']>=1438, large
    assert 0<=large['gap']<=2, large
    spatial.set_viewport_size({'width':1920,'height':1080})
    spatial.get_by_role('button',name='Exit focus',exact=True).click()
    assert canvas_bounds()['height']==normal['height']
    spatial.evaluate('window.originalCanvas=explainCanvas')
    spatial.get_by_role('button',name='Zoom in').click()
    spatial.set_viewport_size({'width':390,'height':844})
    spatial.wait_for_timeout(350)
    assert spatial.evaluate('explainCanvas===originalCanvas&&JSON.stringify(explainCanvas.getPlan())===originalPlan&&JSON.stringify(explainRecord.document)===originalDocument')
    assert spatial.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
    sheet_button=spatial.get_by_role('button',name='Sheet',exact=True)
    canvas_button=spatial.get_by_role('button',name='Canvas',exact=True)
    read_button=spatial.get_by_role('button',name='Read this cloud as a sheet')
    back_button=spatial.locator('[data-ex-return]')
    assert canvas_button.get_attribute('aria-pressed')=='true'
    spatial.evaluate("""()=>{
      explainCanvas.pan(42,-23);
      window.freeView=explainCanvas.getView();
      window.liveTiles=Array.from(document.querySelector('.ex-grid').children);
      window.displayBefore=JSON.stringify(explainDisplay);
    }""")
    read_button.click()
    spatial.wait_for_selector('.ex-grid.ex-sheet-active')
    assert back_button.is_visible() and not spatial.locator('.ex-spatial-shell').count()
    assert not spatial.locator('.ex-canvas-host').count()
    assert spatial.evaluate("!localStorage.getItem(explainViewKey)&&explainFollow&&JSON.stringify(explainDisplay)===displayBefore")
    assert spatial.evaluate("liveTiles.every((tile,i)=>document.querySelector('.ex-grid').children[i]===tile)")
    back_button.click()
    spatial.wait_for_function('explainCanvas!==null')
    assert spatial.evaluate("JSON.stringify(explainCanvas.getView())===JSON.stringify(freeView)")
    spatial.evaluate('explainCanvas.focusTile(6)')
    read_button.click()
    assert spatial.locator('.ex-tile').nth(6).evaluate('t=>t.getBoundingClientRect().top<innerHeight&&t.getBoundingClientRect().bottom>0')
    back_button.click()
    assert spatial.evaluate("explainCanvas.getView().index===6&&explainCanvas.getView().mode==='tile'")
    sheet_button.click()
    assert sheet_button.get_attribute('aria-pressed')=='true' and not back_button.is_visible()
    assert spatial.evaluate("localStorage.getItem(explainViewKey)==='sheet'&&explainCanvas===null&&explainFollow")
    assert spatial.evaluate("JSON.stringify(explainRecord.document)===originalDocument")
    canvas_button.click()
    assert spatial.evaluate("localStorage.getItem(explainViewKey)==='canvas'&&explainCanvas.getView().index===6")
    assert spatial.locator('.ex-spatial-shell').count()==1
    assert spatial.evaluate("liveTiles.every((tile,i)=>document.querySelector('.ex-grid').children[i]===tile)")
    spatial.reload()
    spatial.wait_for_function('explainCanvas!==null')
    assert spatial.evaluate("explainCanvas.getView().mode==='overview'")
    spatial.evaluate("window.originalCanvas=explainCanvas")
    spatial.get_by_role('button',name='Catalog ↗').click()
    assert spatial.evaluate('explainCanvas===null&&explainLayoutStop===null')
    spatial.get_by_role('button',name='Follow agent display').click()
    spatial.wait_for_function('explainCanvas!==null&&explainCanvas!==originalCanvas')
    spatial.evaluate("window.dispatchEvent(new Event('beforeprint'))")
    assert spatial.locator('.ex-spatial-world,.ex-layout-active,.ex-spatial-shell').count()==0
    spatial.evaluate("window.dispatchEvent(new Event('afterprint'))")
    spatial.wait_for_function('explainCanvas!==null')
    # A revision change exits temporary reading and discards the old camera.
    spatial.evaluate('explainCanvas.focusTile(3)')
    read_button.click()
    assert back_button.is_visible()
    spatial.evaluate("""()=>{state.explanation={...state.explanation,revision:2};state.display={...state.display,revision:2,display_revision:29};return pollExplain()}""")
    spatial.wait_for_function("explainCanvas?.getView().mode==='overview'")
    assert not back_button.is_visible()
    # A subsequent agent update must replace the old canvas, not its source data.
    spatial.evaluate("window.oldGrid=document.querySelector('.ex-grid');window.originalCanvas=explainCanvas")
    spatial.evaluate("""doc=>{state.explanation={document:doc,revision:1};state.display={id:doc.id,revision:1,display_revision:30};return pollExplain()}""",sre)
    spatial.wait_for_function('explainCanvas!==null&&explainCanvas!==originalCanvas')
    assert spatial.evaluate("!oldGrid.isConnected&&!oldGrid.classList.contains('ex-spatial-world')")
    assert spatial.locator('.ex-tile>header>h2').all_text_contents()==[t['title'] for t in sre['tiles']]
    spatial.evaluate("document.querySelector('#view').replaceChildren()")
    spatial.wait_for_function('explainCanvas===null&&explainLayoutStop===null')
    spatial.close()
    # Both ways of opening a sheet must give the same typography and layout.
    wide=b.new_page(viewport={'width':2560,'height':1440})
    wide.on('pageerror',lambda e:errors.append(str(e)))
    wide.route('http://127.0.0.1:9999/**',lambda route:route.fulfill(status=200,content_type='text/html',body=spatial_html))
    wide.goto('http://127.0.0.1:9999/?spatial=0')
    def sheet_geometry():
        return wide.locator('.ex-grid.ex-sheet-active').evaluate("""async grid=>{
          await document.fonts.ready;
          await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
          const origin=grid.getBoundingClientRect();
          return {scale:getComputedStyle(grid).getPropertyValue('--ex-scale'),
            tiles:Array.from(grid.children,t=>{
              const b=t.getBoundingClientRect();
              return [b.left-origin.left,b.top-origin.top,b.width,b.height];
            })};
        }""")
    direct=sheet_geometry()
    wide.get_by_role('button',name='Canvas',exact=True).click()
    wide.get_by_role('button',name='Read this cloud as a sheet').click()
    assert sheet_geometry()==direct
    assert wide.locator('[data-ex-return]').is_visible()
    wide.close()
    mobile=b.new_page(viewport={'width':320,'height':640})
    mobile.on('pageerror',lambda e:errors.append(str(e)))
    mobile.route('http://127.0.0.1:9999/**',lambda route:route.fulfill(status=200,content_type='text/html',body=spatial_html))
    mobile.goto('http://127.0.0.1:9999/')
    mobile.wait_for_selector('.ex-grid.ex-sheet-active')
    assert mobile.get_by_role('button',name='Sheet',exact=True).get_attribute('aria-pressed')=='true'
    assert mobile.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
    mobile.set_viewport_size({'width':1440,'height':900})
    mobile.wait_for_timeout(350)
    assert mobile.evaluate('explainCanvas===null')
    mobile.goto('http://127.0.0.1:9999/?spatial=1')
    mobile.wait_for_function('explainCanvas!==null')
    mobile.get_by_role('button',name='Sheet',exact=True).click()
    mobile.goto('http://127.0.0.1:9999/')
    mobile.wait_for_selector('.ex-grid.ex-sheet-active')
    assert mobile.evaluate('explainCanvas===null')
    mobile.close()
    # If spatial assets are absent, the ordinary adaptive sheet remains usable.
    fallback=b.new_page(viewport={'width':1280,'height':800})
    fallback.on('pageerror',lambda e:errors.append(str(e)))
    fallback.route('http://127.0.0.1:9999/**',lambda route:route.fulfill(status=200,content_type='text/html',body=adaptive_html))
    fallback.goto('http://127.0.0.1:9999/?spatial=1')
    fallback.wait_for_selector('.ex-grid.ex-sheet-active')
    assert fallback.evaluate('explainCanvas===null')
    fallback.close()
    # A broken planner and unavailable browser storage must leave a readable
    # document, a working sheet preference and an explicit retry path.
    broken=b.new_page(viewport={'width':1280,'height':800})
    broken.on('pageerror',lambda e:errors.append(str(e)))
    broken.add_init_script("Object.defineProperty(window,'localStorage',{get(){throw new Error('storage disabled')}})")
    broken_html=spatial_html.replace('const NEONFormationLayout =', 'const MissingFormationLayout =',1)
    broken.route('http://127.0.0.1:9999/**',lambda route:route.fulfill(status=200,content_type='text/html',body=broken_html))
    broken.goto('http://127.0.0.1:9999/')
    broken.wait_for_selector('.ex-grid.ex-sheet-active')
    assert broken.locator('.ex-view-error').is_visible()
    assert broken.locator('.ex-spatial-shell').count()==0
    broken.get_by_role('button',name='Sheet',exact=True).click()
    assert not broken.locator('.ex-view-error').is_visible()
    broken.get_by_role('button',name='Canvas',exact=True).click()
    assert broken.locator('.ex-view-error').is_visible()
    assert broken.evaluate("explainCanvas===null&&preferredExplainView()==='sheet'")
    broken.close()
    assert not errors, errors
    print('Spatial Visual integration: camera, document replacement, resize, fallback and print passed')
    b.close()
