import copy
import json
import sqlite3
import unittest
from pathlib import Path
from neon_explain import catalog, product
from neon_explain.data_cli import import_localized_bundle
from neon_explain.schema import ValidationError, validate

ROOT = Path(__file__).resolve().parents[1] / 'catalog'
DOCS = [json.loads(p.read_text()) for p in sorted(ROOT.glob('*.json'))]
EXPECTED = json.loads((ROOT / 'upgrade/visual-content.json').read_text())

class CatalogUpgradeTests(unittest.TestCase):
    def setUp(self):
        self.c = sqlite3.connect(':memory:')
        self.addCleanup(self.c.close)
        self.c.execute('PRAGMA foreign_keys=ON')
        self.c.executescript(product.DOMAIN_SCHEMA)
        self.old = copy.deepcopy(DOCS)
        for d in self.old:
            d['subtitle'] += ' (old)'
        sources = {d['id']:d for d in self.old if not d.get('translation')}
        for d in self.old:
            if d.get('translation'):
                d['translation']['source_digest'] = catalog.digest(sources[d['translation']['source_id']])
        self.digests = {d['id']:catalog.digest(d) for d in self.old}
        self.audit = lambda *args: None

    def test_upgrade_preserves_history_and_display(self):
        with self.c: import_localized_bundle(self.c,self.old,self.audit,True)
        selected = catalog.display(self.c)['id']
        with self.c: import_localized_bundle(self.c,DOCS,self.audit,expected_digests=self.digests)
        for before,after in zip(self.old,DOCS):
            ident=after['id']
            self.assertEqual(catalog.get(self.c,ident,1)['document'],before)
            self.assertEqual(catalog.get(self.c,ident)['document'],after)
            self.assertEqual(catalog.get(self.c,ident)['revision'],2)
            self.assertFalse(any(x['stale'] for x in catalog.describe(self.c,ident)['localizations']))
        self.assertEqual(catalog.display(self.c)['id'],selected)
        with self.c: import_localized_bundle(self.c,DOCS,self.audit,expected_digests=self.digests)
        self.assertEqual(self.c.execute('SELECT count(*) FROM explanation_revisions').fetchone()[0],8)

    def test_conflicting_local_edit_rejects_entire_bundle(self):
        with self.c: import_localized_bundle(self.c,self.old,self.audit)
        edited=copy.deepcopy(self.old[-1]);edited['title']+=' edited'
        with self.c: catalog.save(self.c,edited,1,self.audit)
        with self.assertRaises(catalog.Conflict),self.c:
            import_localized_bundle(self.c,DOCS,self.audit,expected_digests=self.digests)
        self.assertEqual(catalog.get(self.c,edited['id'])['document'],edited)
        for d in self.old[:-1]:self.assertEqual(catalog.get(self.c,d['id'])['revision'],1)

    def test_fresh_install_and_bad_digest_manifest(self):
        with self.assertRaises(ValidationError),self.c:
            import_localized_bundle(self.c,DOCS,self.audit,expected_digests={})
        self.assertEqual(catalog.search(self.c),[])
        with self.c: import_localized_bundle(self.c,DOCS,self.audit,expected_digests=EXPECTED)
        self.assertEqual(len(catalog.search(self.c)),4)
        self.assertEqual(len(catalog.search(self.c,grouped=True)),2)

    def test_catalog_visual_contract(self):
        for d in DOCS: validate(d)
        for src in (d for d in DOCS if not d.get('translation')):
            variant=next(d for d in DOCS if d.get('translation',{}).get('source_id')==src['id'])
            self.assertEqual(variant['translation']['source_digest'],catalog.digest(src))
            for en,ru in zip(src['tiles'],variant['tiles']):
                self.assertEqual(en['icon'],ru['icon'])
                for field in ('cell_icons','edges','split','value','unit','data_kind'):
                    self.assertEqual(en.get(field),ru.get(field))
                for a,b in zip(en.get('nodes',[]),ru.get('nodes',[])):
                    self.assertEqual({k:v for k,v in a.items() if k!='lines'},{k:v for k,v in b.items() if k!='lines'})
                self.assertEqual([x['values'] for x in en.get('series',[])],[x['values'] for x in ru.get('series',[])])
        sre=next(d for d in DOCS if d['id']=='sre-approach')
        bar=next(t for t in sre['tiles'] if t['id']=='budget-comparison')
        self.assertEqual(bar['data_kind'],'derived')
        for target,minutes in zip(bar['labels'],bar['series'][0]['values']):
            self.assertAlmostEqual(minutes,43200*(1-float(target.rstrip('%'))/100),places=8)

if __name__=='__main__': unittest.main()
