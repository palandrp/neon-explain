"""Runs against the pinned real Core checkout when available (make core-test)."""
import copy
import json
import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from neon_explain import catalog


@unittest.skipUnless(importlib.util.find_spec('neon_core'), 'Core checkout unavailable; run make core-test after fetching')
class CoreTests(unittest.TestCase):
    def test_schema_and_snapshot(self):
        os.environ['NEON_PRODUCT']='neon_explain.product'
        from neon_core import db, config
        from neon_explain import domain
        self.assertEqual(config.PRODUCT.SLUG,'neon-explain')
        with tempfile.TemporaryDirectory() as tmp:
            old=(db.DATA,db.DB)
            try:
                db.DATA=Path(tmp);db.DB=db.DATA/config.PRODUCT.DB_FILENAME;db.init()
                with db.transaction() as c:
                    self.assertIsNone(domain.snapshot(c,'viewer')['display']['id'])
                    db.check_schema(c)
                with db.transaction(write=True) as c:
                    d=json.loads((Path(__file__).resolve().parents[1]/'catalog/devops.json').read_text());d['id']='forked'
                    catalog.save(c,d,None,lambda *args:db.audit(c,'mcp:neon-explain',*args))
                    catalog.show(c,'forked',1,lambda *args:db.audit(c,'mcp:neon-explain',*args))
                with db.transaction() as c:
                    self.assertEqual(domain.snapshot(c,'admin')['explanation']['document']['id'],'forked')
                class Handler:
                    def __init__(self,path):self.path=path;self.result=None
                    def require(self,c):return {'role':'viewer'}
                    def send(self,status,result):self.result=(status,result)
                h=Handler('/api/explain/active');self.assertTrue(domain.handle(h,h.path,'GET'))
                self.assertEqual(h.result[0],200);self.assertEqual(h.result[1]['display']['id'],'forked')
                self.assertEqual(h.result[1]['display']['revision'],h.result[1]['explanation']['revision'])
                h=Handler('/api/explain/catalog?query=forked');self.assertTrue(domain.handle(h,'/api/explain/catalog','GET'))
                self.assertEqual([r['id'] for r in h.result[1]],['forked'])
                with db.transaction() as c:
                    self.assertEqual(c.execute('SELECT count(*) FROM audit').fetchone()[0],2)
                self.assertTrue(db.backup().is_file())
            finally:db.DATA,db.DB=old
