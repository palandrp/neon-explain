import copy
import json
import sqlite3
import unittest
from pathlib import Path
from contextlib import contextmanager
from neon_explain import catalog, product
from neon_explain.catalog_service import LocalCatalog
from neon_explain.data_cli import import_document, import_localized_bundle
from neon_explain.mcp_server import Tools
from neon_explain.schema import validate, ValidationError

ROOT=Path(__file__).resolve().parents[1]/'catalog'
DOCS=[json.loads(p.read_text()) for p in sorted(ROOT.glob('*.json'))]
EN=next(d for d in DOCS if d['id']=='devops-approach')
RU=next(d for d in DOCS if d['id']=='devops-approach--l10n--ru')


class LocalizationTests(unittest.TestCase):
    def setUp(self):
        self.c=sqlite3.connect(':memory:');self.addCleanup(self.c.close)
        self.c.execute('PRAGMA foreign_keys=ON')
        self.c.executescript(product.DOMAIN_SCHEMA)
        self.tools=Tools(LocalCatalog(self.transaction,lambda *args:None))

    @contextmanager
    def transaction(self,write=False):
        with self.c: yield self.c

    def seed(self):
        with self.c: import_localized_bundle(self.c,DOCS,lambda *args:None,True)

    def test_portable_documents(self):
        self.seed()
        self.assertEqual(len(catalog.search(self.c)),4)
        grouped=catalog.search(self.c,grouped=True)
        self.assertEqual([x['id'] for x in grouped],['devops-approach','sre-approach'])
        self.assertEqual(grouped[0]['languages'],['en','ru'])
        self.assertEqual(catalog.search(self.c,'девопс',grouped=True)[0]['id'],EN['id'])
        self.assertEqual(len(catalog.search(self.c,'SRE',limit=1,grouped=True)),1)
        self.assertNotEqual(catalog.search(self.c,'SRE',limit=1,grouped=True)[0]['id'],catalog.search(self.c,'SRE',limit=1,offset=1,grouped=True)[0]['id'])
        self.assertEqual(catalog.display(self.c)['id'],EN['id'])
        self.assertEqual(catalog.search(self.c,'девопс')[0]['source_id'],EN['id'])
        for doc in DOCS: validate(doc)
        for source in (d for d in DOCS if d['language']=='en'):
            self.assertNotRegex(json.dumps(source,ensure_ascii=False),r'[А-Яа-яЁё]')
            variant=next(d for d in DOCS if d.get('translation',{}).get('source_id')==source['id'])
            self.assertEqual(variant['translation']['source_digest'],catalog.digest(source))
            self.assertEqual([(t['id'],t['type'],t['span'],t['tone']) for t in variant['tiles']],[(t['id'],t['type'],t['span'],t['tone']) for t in source['tiles']])
            locales=self.tools.get_explanation(source['id'])['localizations']
            self.assertEqual([(l['language'],l['stale']) for l in locales],[('en',False),('ru',False)])
            self.assertEqual(self.tools.get_explanation(variant['id'])['source_id'],source['id'])
        self.assertEqual(import_localized_bundle(self.c,DOCS,lambda *args:None),4)
        self.assertEqual(self.c.execute('SELECT count(*) FROM explanation_revisions').fetchone()[0],4)

    def test_translate_refresh_and_reuse(self):
        self.seed()
        source=self.tools.get_explanation(EN['id'])
        de=copy.deepcopy(EN);de.update(id=EN['id']+'--l10n--de',language='de',title='DevOps – Grundlagen',translation={'source_id':source['source_id'],'source_digest':source['source_digest']})
        before=self.tools.get_display()
        self.tools.save_explanation(de,None)
        self.assertNotEqual(self.tools.get_display()['localization_revision'],before['localization_revision'])
        self.tools.show_explanation(de['id'],1)
        self.assertEqual(catalog.active(self.c)['explanation']['document'],de)
        edited=copy.deepcopy(EN);edited['subtitle']='Updated source'
        self.tools.save_explanation(edited,1)
        result=self.tools.get_explanation(de['id'])
        self.assertTrue(next(l for l in result['localizations'] if l['id']==de['id'])['stale'])
        de['title']='Neue Übersetzung'
        with self.assertRaises(catalog.Conflict): self.tools.save_explanation(de,1)
        de['translation']['source_digest']=self.tools.get_explanation(EN['id'])['source_digest']
        self.tools.save_explanation(de,1)
        self.assertFalse(next(l for l in self.tools.get_explanation(de['id'])['localizations'] if l['id']==de['id'])['stale'])
        self.assertEqual(self.tools.save_explanation(de,2)['revision'],2)
        self.assertEqual(self.tools.get_explanation(de['id'],1)['document']['title'],'DevOps – Grundlagen')

    def test_legacy_promotion_keeps_history_and_selection(self):
        legacy=copy.deepcopy(RU);legacy.pop('translation');legacy['id']=EN['id']
        import_document(self.c,legacy,lambda *args:None,True)
        self.seed()
        self.assertEqual(self.tools.get_explanation(EN['id'])['revision'],2)
        self.assertEqual(self.tools.get_explanation(EN['id'],1)['document'],legacy)
        self.assertEqual(self.tools.get_explanation(RU['id'])['document'],RU)
        self.assertEqual(self.tools.get_display()['id'],EN['id'])
        self.seed()
        self.assertEqual(self.tools.get_explanation(EN['id'])['revision'],2)

    def test_promotion_rejects_local_edits_atomically(self):
        legacy=copy.deepcopy(RU);legacy.pop('translation');legacy['id']=EN['id'];legacy['title']='Local changes'
        with self.c: import_document(self.c,legacy,lambda *args:None,True)
        with self.assertRaises(catalog.Conflict),self.c:
            import_localized_bundle(self.c,DOCS,lambda *args:None)
        self.assertEqual(catalog.get(self.c,EN['id'])['document'],legacy)
        self.assertEqual(len(catalog.search(self.c)),1)

    def test_archive_and_import_stale_variant(self):
        self.seed()
        with self.assertRaises(catalog.Conflict): self.tools.archive_explanation(EN['id'],1)
        edited=copy.deepcopy(EN);edited['subtitle']='Different source';self.tools.save_explanation(edited,1)
        stale=copy.deepcopy(RU);stale['id']=EN['id']+'--l10n--fr';stale['language']='fr'
        with self.c: import_document(self.c,stale,lambda *args:None)
        self.assertTrue(next(l for l in self.tools.get_explanation(stale['id'])['localizations'] if l['id']==stale['id'])['stale'])
        self.tools.archive_explanation(RU['id'],1);self.tools.archive_explanation(stale['id'],1)
        self.tools.archive_explanation(EN['id'],2)
        with self.assertRaises(catalog.Conflict):self.tools.restore_revision(RU['id'],1,2)

    def test_agent_authoring_invariants(self):
        self.seed()
        legacy=copy.deepcopy(RU);legacy.pop('translation');legacy['id']='legacy-ru'
        with self.assertRaises(ValidationError): self.tools.save_explanation(legacy,None)
        # Operator import and edits of existing legacy sources still work.
        with self.c: import_document(self.c,legacy,lambda *args:None)
        legacy['title']='Updated legacy';self.tools.save_explanation(legacy,1)
        changed=copy.deepcopy(legacy);changed['language']='en'
        with self.assertRaises(catalog.Conflict): self.tools.save_explanation(changed,2)
        source=self.tools.get_explanation(EN['id'])
        variant=copy.deepcopy(EN);variant.update(id=EN['id']+'--l10n--de',language='de',
            translation={'source_id':EN['id'],'source_digest':source['source_digest']})
        drift=copy.deepcopy(variant);drift['tiles'].reverse()
        with self.assertRaises(ValidationError): self.tools.save_explanation(drift,None)
        self.tools.save_explanation(variant,None)
        tile=copy.deepcopy(variant['tiles'][0]);tile['span']=2 if tile['span']!=2 else 3
        with self.assertRaises(ValidationError): self.tools.replace_tile(variant['id'],tile,1)
        self.assertEqual(self.tools.get_explanation(variant['id'])['revision'],1)
        edited=copy.deepcopy(EN);edited['subtitle']='New source revision';self.tools.save_explanation(edited,1)
        with self.assertRaises(catalog.Conflict): self.tools.show_explanation(variant['id'],1)
        with self.assertRaises(catalog.Conflict): self.tools.save_explanation(variant,1)
        variant['translation']['source_digest']=self.tools.get_explanation(EN['id'])['source_digest']
        self.tools.save_explanation(variant,1)
        self.tools.show_explanation(variant['id'],2)

    def test_invalid_translation_identity(self):
        self.seed()
        bad=copy.deepcopy(RU);bad['id']='other--l10n--ru'
        with self.assertRaises(ValidationError):validate(bad)
        bad=copy.deepcopy(EN);bad['id']='devops--l10n--en'
        with self.assertRaises(ValidationError):validate(bad)
        bad=copy.deepcopy(RU);bad.update(id=EN['id']+'--l10n--en',language='en')
        with self.assertRaises(ValidationError):self.tools.save_explanation(bad,None)
