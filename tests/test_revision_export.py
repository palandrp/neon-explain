"""Revision export authorization and immutable document downloads against Core."""
import copy
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from urllib.parse import urlsplit


@unittest.skipUnless(importlib.util.find_spec('neon_core'), 'Core checkout unavailable; run make core-test')
class RevisionExportTests(unittest.TestCase):
    def setUp(self):
        os.environ['NEON_PRODUCT'] = 'neon_explain.product'
        from neon_core import db, config
        from neon_explain import catalog, domain
        from neon_core.errors import Error
        self.db, self.domain, self.Error = db, domain, Error
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        old = db.DATA, db.DB
        def restore():
            db.DATA, db.DB = old
        self.addCleanup(restore)
        db.DATA = Path(self.folder.name)
        db.DB = db.DATA / config.PRODUCT.DB_FILENAME
        db.init()
        self.first = json.loads((Path(__file__).resolve().parents[1] / 'catalog/devops.json').read_text())
        self.first['id'] = 'export-sheet'
        self.second = copy.deepcopy(self.first)
        self.second['title'] = 'Updated explanation'
        with db.transaction(write=True) as c:
            audit = lambda *args: db.audit(c, 'mcp:neon-explain', *args)
            catalog.save(c, self.first, None, audit)
            catalog.show(c, self.first['id'], 1, audit)
            catalog.save(c, self.second, 1, audit)

    def request(self, path, role='admin', method='GET'):
        error = self.Error
        class Handler:
            def require(self, c):
                if role is None:
                    raise error(401, 'Sign in required.')
                return {'role': role}
            def send(self, status, body, headers=()):
                self.result = status, body, dict(headers)
        h = Handler()
        h.path = path
        if not self.domain.handle(h, urlsplit(path).path, method):
            return None
        return h.result

    def test_history_and_exact_document(self):
        status, rows, _ = self.request('/api/explain/revisions?id=export-sheet')
        self.assertEqual(status, 200)
        self.assertEqual([r['revision'] for r in rows], [2, 1])
        self.assertEqual([r['revision'] for r in self.request('/api/explain/revisions?id=export-sheet&offset=1')[1]], [1])
        with self.db.transaction() as c:
            before = self.domain.snapshot(c, 'admin')['display']
            audit_count = c.execute('SELECT count(*) FROM audit').fetchone()[0]
        for revision, expected in ((1, self.first), (2, self.second)):
            status, data, headers = self.request(f'/api/explain/export?id=export-sheet&revision={revision}')
            self.assertEqual(status, 200)
            self.assertIsInstance(data, bytes)
            self.assertEqual(json.loads(data), expected)
            self.assertEqual(headers['Content-Disposition'], f'attachment; filename="export-sheet-r{revision}.json"')
        with self.db.transaction() as c:
            self.assertEqual(self.domain.snapshot(c, 'admin')['display'], before)
            self.assertEqual(c.execute('SELECT count(*) FROM audit').fetchone()[0], audit_count)

    def test_permissions_and_validation(self):
        paths = ('/api/explain/revisions?id=export-sheet', '/api/explain/export?id=export-sheet&revision=1')
        for path in paths:
            for role, status in (('viewer', 403), (None, 401)):
                with self.subTest(path=path, role=role), self.assertRaises(self.Error) as caught:
                    self.request(path, role)
                self.assertEqual(caught.exception.status, status)
            self.assertIsNone(self.request(path, method='POST'))
        for path, status in (
            ('/api/explain/export?id=export-sheet', 400),
            ('/api/explain/export?id=export-sheet&revision=0', 400),
            ('/api/explain/export?id=export-sheet&revision=01', 400),
            ('/api/explain/export?id=export-sheet&revision=9007199254740992', 400),
            ('/api/explain/export?id=export-sheet&revision=1&revision=2', 400),
            ('/api/explain/export?id=export-sheet&revision=3', 404),
            ('/api/explain/revisions?id=missing', 404),
            ('/api/explain/revisions?id=export-sheet&offset=-1', 400),
            ('/api/explain/revisions?id=export-sheet&offset=2147483648', 400),
            ('/api/explain/revisions?id=export-sheet&unexpected=1', 400),
            ('/api/explain/export?id=bad%0Aname&revision=1', 400),
        ):
            with self.subTest(path=path), self.assertRaises(self.Error) as caught:
                self.request(path)
            self.assertEqual(caught.exception.status, status)

    def test_archived_revision_remains_downloadable(self):
        from neon_explain import catalog
        with self.db.transaction(write=True) as c:
            catalog.archive(c, 'export-sheet', 2, lambda *args: self.db.audit(c, 'mcp:neon-explain', *args))
        rows = self.request('/api/explain/revisions?id=export-sheet')[1]
        self.assertEqual([r['revision'] for r in rows], [3, 2, 1])
        self.assertTrue(rows[0]['archived'])
        self.assertEqual(json.loads(self.request('/api/explain/export?id=export-sheet&revision=3')[1]), self.second)
        self.assertEqual(json.loads(self.request('/api/explain/export?id=export-sheet&revision=1')[1]), self.first)
