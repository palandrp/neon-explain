"""Diagram module contract tests; no application composition or asset implementation."""
import copy
import json
from pathlib import Path
import unittest
from neon_explain import diagrams
from neon_explain.json_contract import check, ValidationError
from neon_explain.tile_contract import BASE, SLUG, TONE, ASSET_ID, TileRegistry, TileModule

FIXTURE = Path(__file__).with_name('diagram_fixture.json')


class DiagramUnitTests(unittest.TestCase):
    def setUp(self):
        variants = diagrams.variants(BASE, SLUG, TONE, ASSET_ID)
        self.registry = TileRegistry((TileModule('diagrams', tuple(variants), diagrams.validate,
                                                diagrams.DiagramError, diagrams.capabilities),))
        self.schema = {'oneOf': variants}
        self.tiles = {t['type']: t for t in json.loads(FIXTURE.read_text())['tiles']}

    def validate(self, tile):
        check(tile, self.schema)
        self.registry.validate(tile)

    def reject(self, kind, modify):
        tile = copy.deepcopy(self.tiles[kind])
        modify(tile)
        with self.assertRaises(ValidationError):
            self.validate(tile)

    def test_fixture(self):
        for tile in self.tiles.values():
            self.validate(tile)
        self.assertEqual(set(self.registry.kinds), set(diagrams.KINDS))
        self.assertEqual(self.registry.capabilities()['diagrams'], diagrams.capabilities())

    def test_invalid_structure_and_graph(self):
        self.reject('cycle', lambda t: t['nodes'][0].update(svg='<svg/>'))
        self.reject('cycle', lambda t: t['nodes'][0].update(id=t['nodes'][1]['id']))
        self.reject('loop', lambda t: t.update(split=2))
        self.reject('architecture', lambda t: t['edges'][0].update(to='missing'))
        self.reject('architecture', lambda t: t['edges'].append(t['edges'][0]))
        self.reject('hierarchy', lambda t: t['edges'].pop())
        self.reject('hierarchy', lambda t: t['edges'].append({'from':t['nodes'][-1]['id'],'to':t['nodes'][0]['id']}))
        self.reject('architecture', lambda t: t['nodes'][0].update(layer=4))
        self.reject('architecture', lambda t: t['nodes'][1]['object'].pop('count'))
        self.reject('architecture', lambda t: t['nodes'][1].update(icon='lucide:server'))

    def test_asset_reference_is_opaque(self):
        tile = copy.deepcopy(self.tiles['cycle'])
        tile['nodes'][0]['icon'] = 'test:opaque'
        self.validate(tile)
        self.assertIn('test:opaque', list(self.registry.asset_references(tile)))
