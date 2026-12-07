import copy
import json
import unittest
from pathlib import Path

from neon_visual import diagrams
from neon_explain.schema import SCHEMA, ValidationError, validate
from neon_explain.mcp_server import Tools

FIXTURE = Path(__file__).resolve().parents[1]/'visual/tests/diagram_fixture.json'


class DiagramTests(unittest.TestCase):
    def setUp(self):
        self.document = json.loads(FIXTURE.read_text())
        self.tiles = {t['type']: t for t in self.document['tiles']}

    def test_contract_and_discovery(self):
        self.assertEqual(validate(self.document), self.document)
        for tile in self.document['tiles']:
            diagrams.validate(tile)
        result = Tools(None).get_visual_capabilities()
        self.assertEqual(result['diagrams'], diagrams.capabilities())
        self.assertTrue(set(diagrams.KINDS) <= set(result['tile_types']))
        try:
            import jsonschema
        except ImportError:
            return
        jsonschema.Draft202012Validator.check_schema(SCHEMA)
        jsonschema.validate(self.document, SCHEMA)

    def reject(self, tile, changes):
        modified = copy.deepcopy(self.document)
        changes(next(t for t in modified['tiles'] if t['type'] == tile))
        with self.assertRaises(ValidationError):
            validate(modified)

    def test_closed_schema_and_assets(self):
        self.reject('cycle', lambda t: t['nodes'][0].update(svg='<svg/>'))
        self.reject('cycle', lambda t: t['nodes'][0].update(icon='lucide:unknown'))
        self.reject('cycle', lambda t: t['nodes'][0].update(id=t['nodes'][1]['id']))
        self.reject('loop', lambda t: t.update(split=2))
        self.reject('cycle', lambda t: t['nodes'].append(copy.deepcopy(t['nodes'][0])))
        self.reject('architecture', lambda t: t['edges'][0].update(to='missing'))
        self.reject('architecture', lambda t: t['edges'].append(t['edges'][0]))

    def test_tree_constraints(self):
        self.reject('hierarchy', lambda t: t['edges'].append({'from':t['nodes'][-1]['id'],'to':t['nodes'][0]['id']}))
        self.reject('hierarchy', lambda t: t['edges'].pop())
        self.reject('hierarchy', lambda t: t['edges'].append({'from':t['nodes'][1]['id'],'to':t['nodes'][2]['id']}))
        # Rooted component plus a disconnected cycle: one root is not enough.
        self.reject('hierarchy', lambda t: t.update(edges=[{'from':'root','to':'left'},{'from':'right','to':'leaf'},{'from':'leaf','to':'right'}]))

    def test_architecture_constraints(self):
        self.reject('architecture', lambda t: t['nodes'][0].update(layer=4))
        self.reject('architecture', lambda t: t['nodes'][1]['object'].pop('count'))
        self.reject('architecture', lambda t: t['nodes'][1]['object'].update(state='open'))
        self.reject('architecture', lambda t: t['nodes'][1].update(icon='lucide:server'))
        self.reject('architecture', lambda t: t['nodes'][1]['object'].update(count=7))
        self.reject('architecture', lambda t: t['nodes'][1]['object'].update(kind='script'))

    def test_mcp_accepts_automatic_diagrams(self):
        result = Tools(None).call('validate_explanation',{'document': self.document})
        self.assertTrue(result['valid'])
