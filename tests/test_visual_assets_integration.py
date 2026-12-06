"""Visual registry integration with document validation."""
import copy
import json
from pathlib import Path
import unittest


class AssetDSLTests(unittest.TestCase):
    def test_optional_placements(self):
        from neon_explain.schema import validate, ValidationError
        source=Path(__file__).resolve().parents[1]/'catalog'/'devops.json'
        doc=json.loads(source.read_text());validate(doc)
        lst=next(t for t in doc['tiles'] if t['type']=='list')
        lst['icon']='lucide:target';lst['items'][0]['icon']='lucide:users'
        table=next(t for t in doc['tiles'] if t['type']=='table')
        table['cell_icons']=[{'row':0,'column':0,'icons':['brand:docker']}]
        validate(doc)
        bad=copy.deepcopy(doc);next(t for t in bad['tiles'] if t['type']=='list')['icon']='lucide:absent'
        with self.assertRaises(ValidationError): validate(bad)
        table['cell_icons'][0]['row']=9
        with self.assertRaises(ValidationError): validate(doc)
        table['cell_icons'][0]['row']=0;table['cell_icons'].append(table['cell_icons'][0])
        with self.assertRaises(ValidationError): validate(doc)
