"""Chart module contract tests; no application composition or other engine."""
import copy
import json
from pathlib import Path
import unittest
from neon_explain import charts
from neon_explain.json_contract import check, ValidationError
from neon_explain.tile_contract import BASE, TONE, TileRegistry, TileModule

FIXTURE = Path(__file__).with_name('chart_fixture.json')


class ChartUnitTests(unittest.TestCase):
    def setUp(self):
        variants = charts.variants(BASE, TONE)
        self.registry = TileRegistry((TileModule('charts', tuple(variants), charts.validate,
                                                charts.ChartError, charts.capabilities),))
        self.schema = {'oneOf': variants}
        self.tiles = json.loads(FIXTURE.read_text())['tiles']

    def validate(self, tile):
        check(tile, self.schema)
        self.registry.validate(tile)

    def reject(self, index, **changes):
        tile = copy.deepcopy(self.tiles[index])
        tile.update(changes)
        with self.assertRaises(ValidationError):
            self.validate(tile)

    def test_fixture(self):
        for tile in self.tiles:
            self.validate(tile)
        self.assertEqual(set(self.registry.kinds), set(charts.KINDS))
        self.assertEqual(self.registry.capabilities()['charts'], charts.capabilities())

    def test_invalid_data(self):
        for value in (True, float('nan'), float('inf'), 10**1000, 1e-20):
            self.reject(5, value=value)
        self.reject(5, source=' ')
        self.reject(6, min=100)
        self.reject(6, value=101)
        self.reject(0, labels=['x','x','x','x','x'])
        self.reject(2, series=[{'label':'a','tone':'blue','values':[0,0,0]}])
        self.reject(3, bin_edges=[0,1,2,3,3,4])
        self.reject(7, html='<script>')

    def test_formula_contract(self):
        self.reject(7, variables=[{'symbol':'x','meaning':'a'},{'symbol':'x','meaning':'b'}])
