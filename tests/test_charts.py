"""Chart contracts and invalid numerical input."""
import copy
import json
import unittest
from pathlib import Path
from neon_visual import charts
from neon_explain.schema import validate, ValidationError, SCHEMA

FIXTURE = json.loads((Path(__file__).resolve().parents[1]/'visual/tests/chart_fixture.json').read_text())


class ChartTests(unittest.TestCase):
    def test_fixture_and_discovery(self):
        self.assertEqual(validate(copy.deepcopy(FIXTURE)), FIXTURE)
        self.assertEqual(set(charts.capabilities()['chart_types']), {t['chart_type'] for t in FIXTURE['tiles'] if t['type']=='chart'})
        self.assertEqual(set(charts.KINDS), {t['type'] for t in FIXTURE['tiles']})

    def rejected(self, index, **changes):
        d = copy.deepcopy(FIXTURE)
        d['tiles'][index].update(changes)
        with self.assertRaises(ValidationError):
            validate(d)

    def test_numbers_and_provenance(self):
        for value in (True, '1', float('nan'), float('inf'), -float('inf'), 10**1000, 1e-20):
            with self.subTest(value=str(value)[:20]):
                self.rejected(5,value=value)
        self.rejected(5,source=' ')
        self.rejected(6,min=100)
        self.rejected(6,value=101)
        self.rejected(6,value=-1)
        self.rejected(0,data_kind='observed',source='')

    def test_chart_semantics(self):
        self.rejected(0,labels=['x','x','x','x','x'])
        self.rejected(0,labels=['x'])
        self.rejected(0,bin_edges=[0,1])
        self.rejected(0,series=[{'label':'a','tone':'blue','values':[1]}])
        self.rejected(1,labels=['x'])
        self.rejected(2,series=[{'label':'a','tone':'blue','values':[0,0,0]}])
        self.rejected(2,series=[{'label':'a','tone':'blue','values':[-1,2,3]}])
        self.rejected(2,thresholds=[])
        self.rejected(3,bin_edges=[0,1,2,3,3,4])
        self.rejected(3,labels=['x'])
        self.rejected(3,series=[{'label':'a','tone':'blue','values':[1,2,3,4,0.5]}])
        self.rejected(4,series=[{'label':'a','tone':'blue','values':[1,2,3,4,5]}]*2)
        self.rejected(7,variables=[{'symbol':'x','meaning':'a'},{'symbol':'x','meaning':'b'}])
        self.rejected(7,html='<script>')

    def test_standalone_semantics(self):
        charts.validate(FIXTURE['tiles'][0])
        with self.assertRaises(charts.ChartError):
            charts.validate(dict(FIXTURE['tiles'][6],max=0))
        charts.validate({'type':'list'})

    def test_jsonschema(self):
        try:
            import jsonschema
        except ImportError:
            self.skipTest('optional jsonschema dependency not installed')
        jsonschema.Draft202012Validator.check_schema(SCHEMA)
        jsonschema.validate(FIXTURE,SCHEMA)
