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
            audit=lambda *a:db.audit(c,'a',*a)
            catalog.save(c,self.doc,None,audit);catalog.show(c,'topic',1,audit)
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
