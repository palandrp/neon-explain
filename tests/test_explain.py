import copy
import json
import sqlite3
import tempfile
import threading
import unittest
from contextlib import contextmanager, closing
from http.client import HTTPConnection
from pathlib import Path
from neon_explain import catalog, product
from neon_explain.catalog_service import LocalCatalog
from neon_explain.schema import ValidationError, validate
from neon_explain.mcp_server import Server, Tools, TOOL_SPECS
from neon_explain.data_cli import import_document
FIXTURES={d["id"]:d for d in (json.loads(p.read_text()) for p in (Path(__file__).resolve().parents[1]/"catalog").glob("*.json") if not p.name.endswith(".ru.json"))}
SEED=FIXTURES["devops-approach"]
DEFAULT_ID=SEED["id"]


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory();self.addCleanup(self.folder.cleanup)
        self.db=Path(self.folder.name)/'test.sqlite3'
        with closing(sqlite3.connect(self.db)) as c:
            c.executescript(product.DOMAIN_SCHEMA+'CREATE TABLE audit(entity TEXT, id TEXT, action TEXT, before TEXT, after TEXT);')
        self.tools=Tools(LocalCatalog(self.transaction,self.audit))
        with self.transaction(write=True) as c:
            self.assertIsNone(catalog.active(c)['explanation'])
            for d in FIXTURES.values():import_document(c,d,lambda *args:self.audit(c,*args),d['id']==DEFAULT_ID)
            c.execute('DELETE FROM audit')
    @contextmanager
    def transaction(self,write=False):
        c=sqlite3.connect(self.db,timeout=5)
        try:
            c.execute('BEGIN IMMEDIATE' if write else 'BEGIN');yield c;c.commit()
        except BaseException:c.rollback();raise
        finally:c.close()
    def audit(self,c,entity,ident,action,before,after):
        c.execute('INSERT INTO audit VALUES(?,?,?,?,?)',(entity,ident,action,json.dumps(before),json.dumps(after)))
    def draft(self):
        d=copy.deepcopy(SEED);d['id']='test-sheet';d['title']='Test sheet';return d
    def test_seed(self):
        self.assertEqual(self.tools.get_display()['id'],'devops-approach')
        self.assertEqual(len(self.tools.get_explanation('devops-approach')['document']['tiles']),14)
        self.assertEqual(self.tools.search_explanations('devops gitops')[0]['id'],'devops-approach')
        self.assertEqual(self.tools.search_explanations('unrelated'),[])
    def test_create_replace_display_and_revision(self):
        d=self.draft();self.assertEqual(self.tools.save_explanation(d,None)['revision'],1)
        self.assertEqual(self.tools.save_explanation(d,1)['revision'],1)
        self.assertEqual(self.tools.show_explanation(d['id'],1)['display_revision'],2)
        tile=copy.deepcopy(d['tiles'][0]);tile['title']='Updated'
        self.assertEqual(self.tools.replace_tile(d['id'],tile,1)['revision'],2)
        self.assertEqual(self.tools.get_display()['revision'],2)
        with self.assertRaises(catalog.Conflict):self.tools.replace_tile(d['id'],tile,1)
        with self.transaction() as c:self.assertEqual(c.execute('SELECT count(*) FROM audit').fetchone()[0],3)
        self.assertEqual(self.tools.show_explanation(d['id'],2)['display_revision'],2)
    def test_import_is_data_and_invalid_write(self):
        d=copy.deepcopy(SEED);d['title']='New title'
        self.assertEqual(self.tools.save_explanation(d,1)['revision'],2)
        self.assertEqual(len(self.tools.search_explanations()),2)
        d['tiles'][0]['raw_html']='<script>alert(1)</script>'
        with self.assertRaises(ValidationError):self.tools.save_explanation(d,2)
        self.assertEqual(self.tools.get_display()['revision'],2)
        with self.transaction(write=True) as c:
            with self.assertRaises(catalog.Conflict):import_document(c,SEED,lambda *args:None)
            self.assertEqual(catalog.get(c,DEFAULT_ID)['document']['title'],'New title')
    def test_catalog_pagination_and_indexed_content(self):
        with self.transaction(write=True) as c:
            d=self.draft();d['tiles']=d['tiles'][:1]
            for i in range(510):
                d['id']=f'sheet-{i:03d}'
                d['tiles'][0]['items'][0]['body']=f'unique-signal-{i:03d}'
                catalog.save(c,d,None,lambda *args:None)
        pages=[self.tools.search_explanations(limit=100,offset=i) for i in range(0,600,100)]
        self.assertEqual(sum(map(len,pages)),512)
        self.assertEqual(len({r['id'] for p in pages for r in p}),512)
        self.assertEqual(self.tools.search_explanations('unique-signal-509')[0]['id'],'sheet-509')
        with self.assertRaises(ValidationError):self.tools.search_explanations(limit=101)
        with self.transaction() as c:
            statements=[];c.set_trace_callback(statements.append)
            catalog.search(c,'unique-signal-509');self.assertFalse(any('explanation_revisions' in x for x in statements))
    def test_history_archive_restore_and_empty_display(self):
        d=self.draft();self.tools.save_explanation(d,None);self.tools.show_explanation(d['id'],1)
        original=copy.deepcopy(d);d['title']='Edited';self.tools.save_explanation(d,1)
        self.assertEqual(self.tools.get_explanation(d['id'],1)['document'],original)
        self.assertEqual(self.tools.archive_explanation(d['id'],2)['revision'],3)
        self.assertIsNone(self.tools.get_display()['id'])
        self.assertEqual(self.tools.search_explanations(d['id']),[])
        with self.transaction() as c:
            self.assertTrue(catalog.search(c,d['id'],archived_only=True)[0]['archived'])
        with self.assertRaises(ValidationError):
            self.tools.call('search_explanations',{'include_archived':True})
        with self.assertRaises(catalog.Conflict):self.tools.show_explanation(d['id'],3)
        with self.assertRaises(catalog.Conflict):self.tools.save_explanation(d,3)
        with self.assertRaises(catalog.Conflict):self.tools.restore_revision(d['id'],1,2)
        self.assertEqual(self.tools.restore_revision(d['id'],1,3)['revision'],4)
        self.assertEqual(self.tools.get_explanation(d['id'])['document'],original)
        self.assertEqual([x['revision'] for x in self.tools.list_revisions(d['id'])],[4,3,2,1])
        self.tools.show_explanation(d['id'],4);self.tools.clear_display()
        self.assertIsNone(self.tools.get_display()['id'])
        self.assertEqual(self.tools.get_explanation(d['id'])['revision'],4)
    def test_database_backup_and_reopen_preserve_history_and_index(self):
        d=self.draft();self.tools.save_explanation(d,None)
        d['title']='Recovered unique marker';self.tools.save_explanation(d,1)
        self.tools.show_explanation(d['id'],2)
        backup=Path(self.folder.name)/'backup.sqlite3'
        with closing(sqlite3.connect(self.db)) as source, closing(sqlite3.connect(backup)) as dest:
            source.backup(dest)
            self.assertEqual(dest.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            dest.execute('VACUUM')
        with closing(sqlite3.connect(backup)) as c:
            self.assertEqual(catalog.search(c,'Recovered unique marker')[0]['id'],d['id'])
            self.assertEqual(catalog.get(c,d['id'],1)['document']['title'],'Test sheet')
            self.assertEqual(catalog.active(c)['explanation']['revision'],2)
            self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(),[])
    def test_import_idempotent_and_archived_not_resurrected(self):
        with self.transaction(write=True) as c:
            record=import_document(c,SEED,lambda *args:None)
            self.assertEqual(record['revision'],1)
        self.tools.archive_explanation(DEFAULT_ID,1)
        with self.transaction(write=True) as c:
            with self.assertRaises(catalog.Conflict):import_document(c,SEED,lambda *args:None)
            self.assertTrue(catalog.get(c,DEFAULT_ID)['archived'])
            self.assertIsNone(catalog.active(c)['explanation'])
    def test_rank_read_and_switch_imported_sheets(self):
        for query, expected in [('SRE','sre-approach'),('DEVOPS','devops-approach'),
                                ('site reliability engineering','sre-approach'),('reliability','sre-approach'),
                                ('error budget','sre-approach')]:
            with self.subTest(query=query):
                self.assertEqual(self.tools.search_explanations(query,1)[0]['id'],expected)
        candidates=self.tools.search_explanations('sre')
        self.assertEqual([m['id'] for m in candidates],['sre-approach','devops-approach'])
        docs=[self.tools.get_explanation(m['id']) for m in candidates]
        self.assertEqual(len(docs[0]['document']['tiles']),16)
        self.assertEqual(len(docs[1]['document']['tiles']),14)
        self.assertEqual(docs[0]['revision'],1)
        for record in docs:
            validate(record['document'])
            marker=self.tools.show_explanation(record['document']['id'],record['revision'])
            with self.transaction() as c:
                self.assertEqual(catalog.active(c),{'display':marker,'explanation':record})
                self.assertEqual(c.execute('SELECT count(*) FROM explanations').fetchone()[0],2)
        self.assertEqual(self.tools.get_display()['display_revision'],3)
        override=copy.deepcopy(docs[0]['document']);override['subtitle']='Edited SRE'
        self.tools.save_explanation(override,1)
        self.assertEqual(self.tools.get_explanation('sre-approach')['document'],override)
        self.assertEqual(len(self.tools.search_explanations()),2)
        with self.assertRaises(catalog.Conflict):self.tools.show_explanation('sre-approach',1)
        self.tools.show_explanation('sre-approach',2)
        self.assertEqual(self.tools.get_display()['revision'],2)
    def test_active_snapshot(self):
        d=self.draft(); self.tools.save_explanation(d,None); self.tools.show_explanation(d['id'],1)
        d['title']='Revision two';self.tools.save_explanation(d,1)
        with self.transaction() as c:
            active=catalog.active(c)
            self.assertEqual(active['display']['id'],active['explanation']['document']['id'])
            self.assertEqual(active['display']['revision'],active['explanation']['revision'])
            self.assertEqual(active['explanation']['document']['title'],'Revision two')
    def test_display_marker_does_not_read_document(self):
        d=self.draft();self.tools.save_explanation(d,None);self.tools.show_explanation(d['id'],1)
        with self.transaction() as c:
            statements=[];c.set_trace_callback(statements.append)
            self.assertEqual(catalog.display(c)['revision'],1)
            self.assertFalse(any('SELECT r.document' in sql for sql in statements))
            statements.clear();catalog.active(c)
            self.assertEqual(sum('SELECT r.document' in sql for sql in statements),1)

    def test_validation(self):
        cases=[]
        d=self.draft();d['tiles'][1]['id']=d['tiles'][0]['id'];cases.append(d)
        d=self.draft();d['tiles'][2]['nodes'][1]['id']=d['tiles'][2]['nodes'][0]['id'];cases.append(d)
        d=self.draft();d['tiles'][2]['split']=999;cases.append(d)
        d=self.draft();d['tiles'][2]['split']=1;cases.append(d)
        d=self.draft();d['tiles'][3]['rows'][0].append('extra');cases.append(d)
        d=self.draft();d['tiles'][0]['span']=True;cases.append(d)
        d=self.draft();d['id']='../../etc/passwd';cases.append(d)
        d=self.draft();d['title']='a\x00b';cases.append(d)
        for d in cases:
            with self.subTest(d=d['id']),self.assertRaises(ValidationError):validate(d)
    def test_concurrent_writes(self):
        d=self.draft();self.tools.save_explanation(d,None)
        barrier=threading.Barrier(2);out=[]
        def run(i):
            x=copy.deepcopy(d);x['title']=f'Edit {i}';barrier.wait()
            try:self.tools.save_explanation(x,1);out.append('ok')
            except catalog.Conflict:out.append('conflict')
        threads=[threading.Thread(target=run,args=(i,)) for i in range(2)]
        for t in threads:t.start()
        for t in threads:t.join(10);self.assertFalse(t.is_alive())
        self.assertCountEqual(out,['ok','conflict'])
        self.assertEqual(self.tools.get_explanation(d['id'])['revision'],2)
    def test_mcp_wire(self):
        token='x'*48
        server=Server(('127.0.0.1',0),self.tools,token,[])
        port=server.server_address[1];server.allowed_hosts={f'127.0.0.1:{port}'}
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        def request(method='POST',message=None,headers=None,raw=None):
            conn=HTTPConnection('127.0.0.1',port,timeout=3)
            h={'Authorization':'Bearer '+token,'Content-Type':'application/json','Accept':'application/json, text/event-stream','MCP-Protocol-Version':'2025-11-25'}
            h.update(headers or {})
            body=raw if raw is not None else json.dumps(message).encode() if message is not None else None
            try:
                conn.request(method,'/mcp',body=body,headers=h);r=conn.getresponse();data=r.read();return r.status,json.loads(data) if data else None
            finally:conn.close()
        def rpc(method,params=None,id=1):return dict(jsonrpc='2.0',id=id,method=method,params=params or {})
        self.assertEqual(request(message=rpc('ping'),headers={'Authorization':'Bearer wrong'})[0],401)
        self.assertEqual(request(message=rpc('ping'),headers={'Origin':'https://bad.example'})[0],403)
        self.assertEqual(request(message=rpc('ping'),headers={'Host':'bad.example'})[0],403)
        self.assertEqual(request('GET')[0],405)
        self.assertEqual(request(message=rpc('ping'),headers={'MCP-Protocol-Version':'invalid'})[0],400)
        self.assertEqual(request(raw=b'{"x":1,"x":2}')[0],400)
        self.assertEqual(request(raw=json.dumps(rpc('ping')).encode('utf-16'))[0],400)
        self.assertEqual(request(message=rpc('ping'),headers={'Content-Length':'+12'})[0],400)
        self.assertEqual(request(message={'jsonrpc':'2.0','method':'notifications/initialized','params':[]})[0],400)
        status,data=request(message=rpc('initialize',{'protocolVersion':'2025-11-25'}))
        self.assertEqual(status,200);self.assertEqual(data['error']['code'],-32602)
        # Send duplicate security-sensitive headers without HTTPConnection normalization.
        for name,value,expected in [('Host',f'127.0.0.1:{port}',403),('MCP-Protocol-Version','2025-11-25',400)]:
            conn=HTTPConnection('127.0.0.1',port,timeout=3)
            try:
                body=json.dumps(rpc('ping')).encode()
                conn.putrequest('POST','/mcp')
                if name!='Host':conn.putheader(name,value)
                conn.putheader(name,value)
                conn.putheader('Authorization','Bearer '+token)
                conn.putheader('Content-Type','application/json')
                conn.putheader('Content-Length',str(len(body)))
                conn.endheaders(body)
                response=conn.getresponse();self.assertEqual(response.status,expected);response.read()
            finally:conn.close()
        self.assertEqual(request(message=rpc('ping',id='\ud800'))[0],400)
        self.assertEqual(request(message=rpc('ping',id='x'*257))[0],400)
        self.assertEqual(request(message=rpc('ping',id='\ud800'),headers={'MCP-Protocol-Version':'invalid'})[0],400)
        status,data=request(message=rpc('ping',id='русский'));self.assertEqual(status,200);self.assertEqual(data['id'],'русский')
        status,data=request(message=rpc('initialize',{'protocolVersion':'2026-07-28','capabilities':{},'clientInfo':{'name':'test','version':'1'}}));self.assertEqual(status,200);self.assertEqual(data['result']['protocolVersion'],'2025-11-25')
        self.assertEqual(request(message={'jsonrpc':'2.0','method':'notifications/initialized'})[0],202)
        status,data=request(message=rpc('tools/list'));self.assertEqual(status,200);self.assertEqual({t['name'] for t in data['result']['tools']},set(TOOL_SPECS))
        def call(name,args):
            status,data=request(message=rpc('tools/call',{'name':name,'arguments':args}));self.assertEqual(status,200);return data['result']
        d=self.draft();self.assertFalse(call('validate_explanation',{'document':d})['isError']);self.assertFalse(call('save_explanation',{'document':d,'expected_revision':None})['isError'])
        self.assertFalse(call('show_explanation',{'id':d['id'],'expected_revision':1})['isError'])
        self.assertTrue(call('save_explanation',{'document':d,'expected_revision':None})['isError'])
        self.assertTrue(call('get_schema',{'illegal':True})['isError'])
        self.assertEqual(json.loads(call('search_assets',{'query':'rocket'})['content'][0]['text'])['items'][0]['id'],'lucide:rocket')
        self.assertEqual(json.loads(call('get_asset',{'id':'brand:docker'})['content'][0]['text'])['id'],'brand:docker')
        self.assertTrue(call('get_asset',{'id':'lucide:absent'})['isError'])
        self.assertIn('graph',json.loads(call('get_visual_capabilities',{})['content'][0]['text'])['tile_types'])
        self.assertEqual(json.loads(call('get_display',{})['content'][0]['text'])['id'],d['id'])
        # An agent edits the sheet structure, not renderer code, then swaps the shared display.
        edited=copy.deepcopy(d)
        extra=copy.deepcopy(edited['tiles'][0]);extra['id']='extra-tile';extra['span']=12
        edited['tiles']=[extra,*reversed(edited['tiles'][1:])]
        edited['tiles'][1]['span']=6
        self.assertFalse(call('save_explanation',{'document':edited,'expected_revision':1})['isError'])
        self.assertEqual(json.loads(call('get_display',{})['content'][0]['text'])['revision'],2)
        self.assertEqual(json.loads(call('get_explanation',{'id':d['id']})['content'][0]['text'])['document']['tiles'],edited['tiles'])
        self.assertFalse(call('show_explanation',{'id':DEFAULT_ID,'expected_revision':1})['isError'])
        self.assertEqual(json.loads(call('get_display',{})['content'][0]['text'])['id'],DEFAULT_ID)
        self.assertFalse(call('show_explanation',{'id':d['id'],'expected_revision':2})['isError'])
        hits=json.loads(call('search_explanations',{'query':'SRE'})['content'][0]['text'])
        self.assertEqual([h['id'] for h in hits[:2]],['sre-approach','devops-approach'])
        for ident in ('sre-approach','devops-approach'):
            candidate=json.loads(call('get_explanation',{'id':ident})['content'][0]['text'])
            self.assertEqual(candidate['document'],FIXTURES[ident])
            self.assertFalse(call('show_explanation',{'id':ident,'expected_revision':candidate['revision']})['isError'])
            with self.transaction() as c:self.assertEqual(catalog.active(c)['explanation'],candidate)
        # Exercise lifecycle tools over HTTP.
        self.assertFalse(call('show_explanation',{'id':d['id'],'expected_revision':2})['isError'])
        self.assertFalse(call('archive_explanation',{'id':d['id'],'expected_revision':2})['isError'])
        self.assertIsNone(json.loads(call('get_display',{})['content'][0]['text'])['id'])
        history=json.loads(call('list_revisions',{'id':d['id']})['content'][0]['text'])
        self.assertEqual([x['revision'] for x in history],[3,2,1])
        self.assertEqual(json.loads(call('get_explanation',{'id':d['id'],'revision':1})['content'][0]['text'])['document'],d)
        self.assertFalse(call('restore_revision',{'id':d['id'],'revision':1,'expected_revision':3})['isError'])
        self.assertFalse(call('show_explanation',{'id':d['id'],'expected_revision':4})['isError'])
        self.assertFalse(call('clear_display',{})['isError'])
        large=self.draft();large['id']='large-sheet'
        large['tiles']=[dict(id=f'tile-{i}',title='T',span=12,tone='cyan',type='list',items=[dict(label='L',body='Ж'*360,tone='cyan') for _ in range(10)]) for i in range(12)]
        validate(large)
        self.assertGreater(len(json.dumps(rpc('tools/call',{'name':'save_explanation','arguments':{'document':large,'expected_revision':None}})).encode()),256*1024)
        self.assertFalse(call('save_explanation',{'document':large,'expected_revision':None})['isError'])
        self.assertEqual(json.loads(call('get_explanation',{'id':'large-sheet'})['content'][0]['text'])['document'],large)

        diagram=json.loads((Path(__file__).resolve().parents[1]/'visual/tests/diagram_fixture.json').read_text())
        capabilities=json.loads(call('get_visual_capabilities',{})['content'][0]['text'])
        self.assertTrue({'cycle','loop','hierarchy','architecture'} <= set(capabilities['tile_types']))
        self.assertFalse(call('save_explanation',{'document':diagram,'expected_revision':None})['isError'])
        self.assertFalse(call('show_explanation',{'id':diagram['id'],'expected_revision':1})['isError'])
        self.assertEqual(json.loads(call('get_explanation',{'id':diagram['id']})['content'][0]['text'])['document'],diagram)
        with self.transaction() as c:self.assertEqual(catalog.active(c)['explanation']['document'],diagram)

        chart=json.loads((Path(__file__).resolve().parents[1]/'visual/tests/chart_fixture.json').read_text())
        self.assertEqual(set(capabilities['chart_types']),{'bar','line','donut','histogram','heatmap'})
        self.assertFalse(call('validate_explanation',{'document':chart})['isError'])
        self.assertFalse(call('save_explanation',{'document':chart,'expected_revision':None})['isError'])
        self.assertFalse(call('show_explanation',{'id':chart['id'],'expected_revision':1})['isError'])
        self.assertEqual(json.loads(call('get_explanation',{'id':chart['id']})['content'][0]['text'])['document'],chart)
        with self.transaction() as c:self.assertEqual(catalog.active(c)['explanation']['document'],chart)

        variant=json.loads((Path(__file__).resolve().parents[1]/'catalog/devops.ru.json').read_text())
        root=json.loads(call('get_explanation',{'id':DEFAULT_ID})['content'][0]['text'])
        variant['translation']['source_digest']=root['source_digest']
        self.assertFalse(call('save_explanation',{'document':variant,'expected_revision':None})['isError'])
        linked=json.loads(call('get_explanation',{'id':DEFAULT_ID})['content'][0]['text'])
        self.assertEqual([v['language'] for v in linked['localizations']],['en','ru'])
        self.assertFalse(call('show_explanation',{'id':variant['id'],'expected_revision':1})['isError'])
        self.assertEqual(json.loads(call('get_display',{})['content'][0]['text'])['id'],variant['id'])


if __name__=='__main__':unittest.main()
