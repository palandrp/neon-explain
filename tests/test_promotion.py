"""Atomic promotion through the real RPC, catalog, audit and chat lease."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from neon_explain import catalog
from neon_explain.mcp_server import permitted_tools, tool_list
from test_agent_outcome_integration import TurnIntegrationTests as Fixture


class PromotionTests(unittest.TestCase):
    setUp = Fixture.setUp
    transaction = Fixture.transaction
    audit = staticmethod(Fixture.audit)
    mcp_audit = Fixture.mcp_audit
    call = Fixture.call
    journal = Fixture.journal

    def seed(self, *, selected=True):
        original = json.loads((Path(__file__).resolve().parents[1] / 'catalog/devops.ru.json').read_text())
        original.pop('translation')
        original['id'] = self.document['id']
        with self.transaction(write=True) as c:
            catalog.save(c, original, None, lambda *a: None, owner_id='admin')
            if selected:
                catalog.show(c, original['id'], 1, lambda *a: None)
        self.original = original
        self.turn = self.journal()
        self.turn.open({'view': {'document_id': original['id'], 'source_id': original['id'],
                                 'revision': 1, 'language': 'ru'}})
        self.args = dict(document=self.document, expected_revision=1, chat_turn=self.turn.id)
        self.assertFalse(self.call('get_display', {'chat_turn': self.turn.id})['isError'])

    def test_promotion_preserves_owner_revisions_display_and_original_text(self):
        self.seed()
        result = self.call('promote_to_english', self.args)
        self.assertFalse(result['isError'], result)
        data = json.loads(result['content'][0]['text'])
        ident, variant = self.original['id'], self.original['id'] + '--l10n--ru'
        self.assertEqual(data['source']['revision'], 2)
        self.assertEqual(data['localization']['id'], variant)
        self.assertEqual(self.tools.get_explanation(ident, 1)['document'], self.original)
        self.assertEqual(self.tools.get_explanation(ident)['document'], self.document)
        ru = self.tools.get_explanation(variant)
        self.assertEqual(ru['owner_id'], 'admin')
        self.assertFalse(any(i['stale'] for i in ru['localizations']))
        self.assertEqual(ru['document'], dict(self.original, id=variant,
                         translation={'source_id':ident,'source_digest':catalog.digest(self.document)}))
        self.assertEqual(self.tools.get_display()['id'], variant)
        self.assertTrue(self.call('promote_to_english', self.args)['isError'])
        self.assertEqual(self.turn.finish()['mutation_count'], 3)

    def test_second_write_failure_rolls_back_revision_index_selection_and_audit(self):
        self.seed()
        save = catalog.save
        def fail(c, doc, *args, **kwargs):
            if doc.get('translation'):
                raise catalog.Conflict('Simulated failure')
            return save(c, doc, *args, **kwargs)
        with patch.object(catalog, 'save', fail):
            self.assertTrue(self.call('promote_to_english', self.args)['isError'])
        self.assertEqual(self.tools.get_display()['revision'], 1)
        self.assertEqual(self.tools.get_explanation(self.original['id'])['document'], self.original)
        self.assertEqual(len(self.tools.list_revisions(self.original['id'])), 1)
        self.assertEqual(len(self.tools.search_explanations()), 1)
        self.assertEqual(self.turn.finish()['mutation_count'], 0)

    def test_guards_and_unrelated_display(self):
        self.seed(selected=False)
        spec = next(t for t in tool_list() if t['name']=='promote_to_english')
        self.assertIn('chat_turn', spec['inputSchema']['required'])
        self.assertNotIn('promote_to_english', permitted_tools('read-only'))
        for args in (dict(document=self.document, expected_revision=1),
                     dict(self.args, expected_revision=2),
                     dict(self.args, document=dict(self.document, id='other')),
                     dict(self.args, document=dict(self.document, tiles=self.document['tiles'][:-1])),
                     dict(self.args, document=dict(self.original, language='en'))):
            self.assertTrue(self.call('promote_to_english', args)['isError'])
        with self.transaction(write=True) as c:
            c.execute("UPDATE users SET role='manager'")
        self.assertTrue(self.call('promote_to_english', self.args)['isError'])
        with self.transaction(write=True) as c:
            c.execute("UPDATE users SET role='admin'")
        self.assertFalse(self.call('promote_to_english', self.args)['isError'])
        self.assertIsNone(self.tools.get_display()['id'])
        self.assertEqual(self.turn.finish()['mutation_count'], 2)

    def test_archived_variant_is_never_reused(self):
        self.seed()
        sibling = dict(self.document, id=self.original['id']+'--l10n--en',
                       translation={'source_id':self.original['id'],'source_digest':catalog.digest(self.original)})
        self.tools.save_explanation(sibling, None)
        self.tools.archive_explanation(sibling['id'], 1)
        self.assertTrue(self.call('promote_to_english', self.args)['isError'])
        self.assertEqual(self.turn.finish()['mutation_count'], 0)

del Fixture
