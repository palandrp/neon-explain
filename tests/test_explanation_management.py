"""Product schema migration and browser catalog management authorization."""
import importlib.util
import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from neon_explain import catalog, migrations


@unittest.skipUnless(importlib.util.find_spec('neon_core'), 'Core checkout required')
class ManagementTests(unittest.TestCase):
    def setUp(self):
        os.environ['NEON_PRODUCT']='neon_explain.product'
        from neon_core import db
        from neon_core.errors import Error
        from neon_explain import domain
        self.db,self.Error,self.domain=db,Error,domain
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup)
        old=db.DATA,db.DB
        self.addCleanup(lambda:(setattr(db,'DATA',old[0]),setattr(db,'DB',old[1])))
        db.DATA=Path(folder.name);db.DB=db.DATA/'test.sqlite3'
        self.doc={'schema_version':1,'id':'topic','title':'Topic','subtitle':'','language':'en',
                  'tags':[],'sources':[],'tiles':[{'id':'facts','title':'Facts','type':'list',
                  'span':12,'tone':'cyan','items':[{'label':'Queue','body':'Ordered data','tone':'neutral'}]}]}
        self.ru=self.doc|{'id':'topic--l10n--ru','language':'ru','translation':{
            'source_id':'topic','source_digest':catalog.digest(self.doc)}}

    def seed(self):
        self.db.init()
        with self.db.transaction(True) as c:
            for role in ('admin','manager','viewer'):
                c.execute('INSERT INTO users(id,email,role) VALUES(?,?,?)',(role,role+'@example.test',role))
            audit=lambda *a:self.db.audit(c,'seed',*a)
            catalog.save(c,self.doc,None,audit);catalog.save(c,self.ru,None,audit)
            catalog.show(c,self.ru['id'],1,audit)

    def request(self,role,body,csrf=True):
        error=self.Error
        class Handler:
            def require(self,c,csrf=False):
                if role is None: raise error(401,'Sign in required.')
                if not csrf: raise AssertionError('Missing CSRF check')
                if not self.csrf: raise error(403,'Invalid CSRF token.')
                return {'role':role,'id':role}
            def payload(self,limit): return body
            def send(self,status,result): self.result=(status,result)
        h=Handler();h.csrf=csrf
        self.domain.handle(h,'/api/explain/delete','POST')
        return h.result

    def test_migration_preserves_database_and_backup(self):
        db=self.db
        with closing(sqlite3.connect(db.DB)) as c, c:
            c.executescript(migrations.schema_sql(db,2))
            c.execute('PRAGMA user_version=2')
            c.execute("INSERT INTO users(id,email,role,password) VALUES('a','a@example.test','admin','digest')")
            c.execute("INSERT INTO user_names VALUES('a','First','Last')")
            c.execute("INSERT INTO sessions VALUES('session','a','csrf',123,'local')")
            doc=catalog.encode(self.doc)
            c.execute("INSERT INTO explanations VALUES(1,'topic','Topic','','en','[]',1,1,0,'then','topic','','')")
            c.execute("INSERT INTO explanation_revisions VALUES('topic',1,?,0,'then')",(doc,))
            c.execute("INSERT INTO explanation_fts(rowid,body) VALUES(1,'topic')")
            c.execute("INSERT INTO explain_display VALUES('active','topic',1)")
            db.audit(c,'a','explanations','topic','create',None,{'revision':1})
        migrations.migrate();migrations.migrate();db.init()
        with db.transaction(True) as c:
            db.check_snapshot(c)
            self.assertEqual(c.execute("SELECT display_name FROM user_directory WHERE id='a'").fetchone()[0],'First Last')
            self.assertEqual(c.execute("SELECT password FROM users WHERE id='a'").fetchone()[0],'digest')
            self.assertEqual(c.execute("SELECT user_id FROM sessions").fetchone()[0],'a')
            self.assertEqual(catalog.active(c)['explanation']['document'],self.doc)
            c.execute("INSERT INTO users(id,email,role) VALUES('m','m@example.test','manager')")
        backups=list((db.DATA/'backups').glob('pre-v3-*.sqlite3'))
        self.assertEqual(len(backups),1)
        with closing(sqlite3.connect(backups[0])) as backup:
            migrations.check_version(db,backup,2)

    def test_delete_permissions_conflict_and_atomic_family(self):
        self.seed()
        payload={'id':self.ru['id'],'expected_revision':1}
        for role,csrf,status in ((None,True,401),('viewer',True,403),('manager',False,403)):
            with self.assertRaises(self.Error) as cm: self.request(role,payload,csrf)
            self.assertEqual(cm.exception.status,status)
        with self.assertRaises(self.Error) as cm: self.request('admin',payload|{'expected_revision':2})
        self.assertEqual(cm.exception.status,409)
        self.assertEqual(self.request('manager',payload)[0],200)
        with self.db.transaction() as c:
            self.assertEqual(catalog.search(c),[])
            self.assertIsNone(catalog.active(c)['explanation'])
            self.assertTrue(catalog.get(c,'topic')['archived'])
            self.assertTrue(catalog.get(c,self.ru['id'])['archived'])
            self.assertEqual(catalog.get(c,'topic',1)['document'],self.doc)
            self.assertEqual(c.execute("SELECT count(*) FROM audit WHERE actor='manager' AND action='archive'").fetchone()[0],2)

    def test_ownership_attribution_claim_and_delete(self):
        from neon_explain import ownership,agent_outcome
        from neon_explain.catalog_service import LocalCatalog
        self.seed()
        db=self.db
        with db.transaction(True) as c:
            audit=lambda *a:db.audit(c,'cli:ownership',*a)
            c.execute("INSERT INTO user_names VALUES('viewer','Test','Author')")
            self.assertEqual(ownership.claim_existing(c,'viewer@example.test',audit),1)
            self.assertIsNone(catalog.owner(c,'topic'))
            self.assertEqual(ownership.claim_existing(c,'viewer@example.test',audit,apply=True),1)
            self.assertEqual(ownership.claim_existing(c,'viewer@example.test',audit,apply=True),0)
            self.assertEqual(catalog.owner(c,self.ru['id']),'viewer')
            self.assertEqual(ownership.annotate(c,catalog.get(c,'topic'))['author_name'],'Test Author')
            self.assertEqual(catalog.get(c,'topic')['document'],self.doc)
            with self.assertRaises(ValueError):
                ownership.claim_existing(c,'admin@example.test',audit,apply=True)
        service=LocalCatalog(db.transaction,lambda c,*a:db.audit(c,agent_outcome.MCP_ACTOR,*a))
        external=self.doc|{'id':'service-owned'}
        self.assertEqual(service.save(external,None)['owner_id'],'viewer')
        journal=agent_outcome.TurnJournal(db.transaction,db.audit,'admin',None)
        journal.open()
        token=agent_outcome.TURN_ID.set(journal.id)
        try:
            authored=self.doc|{'id':'chat-owned'}
            self.assertEqual(service.save(authored,None)['owner_id'],'admin')
            service.save(external|{'title':'New title'},1)
        finally:
            agent_outcome.TURN_ID.reset(token);journal.finish()
        with db.transaction() as c:
            self.assertEqual(catalog.owner(c,'service-owned'),'viewer')
            self.assertEqual(catalog.owner(c,'chat-owned'),'admin')
        self.assertEqual(self.request('viewer',{'id':'topic','expected_revision':1})[0],200)
        with self.assertRaises(self.Error) as cm:
            self.request('viewer',{'id':'chat-owned','expected_revision':1})
        self.assertEqual(cm.exception.status,403)

    def test_permanent_deletion_requires_admin_and_releases_family_ids(self):
        from neon_explain.data_cli import import_document
        self.seed()
        db=self.db
        with db.transaction(True) as c:
            audit=lambda *a:db.audit(c,'seed',*a)
            c.execute("INSERT INTO explanation_owners VALUES('topic','viewer')")
            catalog.save(c,self.doc|{'title':'Obsolete unique marker'},1,audit)
            catalog.save(c,self.doc|{'id':'unrelated'},None,audit)
        payload={'id':self.ru['id'],'expected_revision':1,'permanent':True}
        for role,status in (('manager',403),('viewer',403),(None,401)):
            with self.assertRaises(self.Error) as cm: self.request(role,payload)
            self.assertEqual(cm.exception.status,status)
        for body,status in ((payload|{'permanent':'true'},400),(payload|{'expected_revision':2},409)):
            with self.assertRaises(self.Error) as cm: self.request('admin',body)
            self.assertEqual(cm.exception.status,status)
        with self.assertRaises(self.Error) as cm: self.request('admin',payload,csrf=False)
        self.assertEqual(cm.exception.status,403)
        self.assertEqual(self.request('admin',payload)[1],{'id':'topic','deleted':True,'permanent':True})
        with db.transaction(True) as c:
            self.assertEqual(catalog.display(c)['id'],None)
            self.assertEqual([r['id'] for r in catalog.search(c)],['unrelated'])
            self.assertEqual(catalog.search(c,'Obsolete unique marker',archived_only=True),[])
            for ident in ('topic',self.ru['id']):
                with self.assertRaises(catalog.NotFound): catalog.get(c,ident)
                with self.assertRaises(catalog.NotFound): catalog.revisions(c,ident)
            self.assertEqual(c.execute("SELECT count(*) FROM explanation_revisions").fetchone()[0],1)
            self.assertEqual(c.execute("SELECT count(*) FROM explanation_fts").fetchone()[0],1)
            self.assertEqual(c.execute("SELECT count(*) FROM explanation_owners").fetchone()[0],0)
            self.assertEqual(c.execute("SELECT count(*) FROM audit WHERE actor='admin' AND action='purge'").fetchone()[0],2)
            self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(),[])
            db.check_snapshot(c)
            audit=lambda *a:db.audit(c,'import',*a)
            self.assertEqual(import_document(c,self.doc,audit)['revision'],1)
            self.assertEqual(import_document(c,self.ru,audit)['revision'],1)
            self.assertEqual(len(catalog.revisions(c,'topic')),1)
            self.assertEqual(catalog.search(c,'Obsolete unique marker'),[])

    def test_archived_family_catalog_and_permanent_delete(self):
        self.seed()
        db=self.db
        self.request('manager',{'id':'topic','expected_revision':1})
        with db.transaction(True) as c:
            catalog.save(c,self.doc|{'id':'live-topic'},None,lambda *a:db.audit(c,'seed',*a))
        def request(role,query):
            class Handler:
                path='/api/explain/catalog?'+query
                def require(self,c): return {'id':role,'role':role}
                def send(self,status,data): self.result=data
            h=Handler()
            self.domain.handle(h,'/api/explain/catalog','GET')
            return h.result
        for role in ('manager','viewer'):
            with self.assertRaises(self.Error) as cm: request(role,'archived=1')
            self.assertEqual(cm.exception.status,403)
        self.assertEqual([r['id'] for r in request('admin','query=topic')],['live-topic'])
        archived=request('admin','query=topic&archived=1')
        self.assertEqual([r['id'] for r in archived],['topic'])
        self.assertEqual(sorted(archived[0]['languages']),['en','ru'])
        with self.assertRaises(self.Error) as cm:
            self.request('admin',{'id':'topic','expected_revision':2})
        self.assertEqual(cm.exception.status,409)
        self.request('admin',{'id':'topic','expected_revision':2,'permanent':True})
        self.assertEqual(request('admin','archived=1'),[])

    def test_archive_discovery_requires_current_privileged_chat_turn(self):
        from neon_explain import agent_outcome
        from neon_explain.catalog_service import LocalCatalog
        from neon_explain.mcp_server import Tools, rpc, tool_list
        self.seed()
        self.request('manager',{'id':'topic','expected_revision':1})
        db=self.db
        with db.transaction(True) as c:
            catalog.save(c,self.doc|{'id':'live-topic'},None,lambda *a:db.audit(c,'seed',*a))
        tools=Tools(LocalCatalog(db.transaction,lambda c,*a:db.audit(c,agent_outcome.MCP_ACTOR,*a)))
        specs={tool['name']:tool['inputSchema'] for tool in tool_list()}
        self.assertNotIn('include_archived',specs['search_explanations']['properties'])
        self.assertIn('chat_turn',specs['search_archived_explanations']['required'])
        def call(name,args):
            status,result=rpc({'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':name,'arguments':args}},tools)
            self.assertEqual(status,200)
            return result['result']
        name='search_archived_explanations'
        self.assertTrue(call(name,{})['isError'])
        self.assertTrue(call(name,{'chat_turn':'f'*32,'query':'topic'})['isError'])
        self.assertTrue(call('search_explanations',{'include_archived':True})['isError'])
        for role in ('admin','manager','viewer'):
            journal=agent_outcome.TurnJournal(db.transaction,db.audit,role,None)
            journal.open()
            try:
                for query in ('','topic','to'):
                    reply=call(name,{'chat_turn':journal.id,'query':query})
                    self.assertEqual(reply['isError'],role=='viewer')
                    if role!='viewer':
                        items=json.loads(reply['content'][0]['text'])
                        self.assertEqual({r['id'] for r in items},{'topic',self.ru['id']})
                        self.assertTrue(all(r['archived'] for r in items))
                self.assertEqual([r['id'] for r in tools.search_explanations('topic')],['live-topic'])
                self.assertTrue(call(name,{'chat_turn':journal.id,'role':'admin'})['isError'])
                if role=='manager':
                    with db.transaction(True) as c:
                        c.execute("UPDATE users SET enabled=0 WHERE id='manager'")
                    self.assertTrue(call(name,{'chat_turn':journal.id})['isError'])
            finally:
                journal.finish()
            self.assertTrue(call(name,{'chat_turn':journal.id})['isError'])

    def test_permanent_deletion_rolls_back_if_audit_fails(self):
        self.seed()
        db=self.db
        def fail_audit(entity,ident,action,before,after):
            if action=='purge' and ident==self.ru['id']:
                raise RuntimeError('Injected failure')
        with self.assertRaises(RuntimeError):
            with db.transaction(True) as c:
                catalog.delete_family(c,'topic',1,fail_audit,permanent=True)
        with db.transaction() as c:
            self.assertEqual(catalog.display(c)['id'],self.ru['id'])
            self.assertEqual(len(catalog.search(c)),2)
            self.assertEqual(len(catalog.revisions(c,'topic')),1)
            db.check_snapshot(c)
