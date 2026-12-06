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

    def test_named_cell_icons(self):
        from neon_explain.schema import validate, ValidationError
        doc=json.loads((Path(__file__).resolve().parents[1]/'catalog/devops.json').read_text())
        table=next(t for t in doc['tiles'] if t['id']=='tools')
        table['cell_icons']=[{'row':1,'column':1,'icons':['brand:gitlab'],'labels':['GitLab CI']}]
        validate(doc)
        for entry in [
            {'icons':['brand:gitlab'],'labels':['Absent']},
            {'icons':['brand:gitlab'],'labels':['GitLab CI','Jenkins']},
            {'icons':['brand:gitlab','lucide:code'],'labels':['GitLab','GitLab CI']},
        ]:
            table['cell_icons'][0].update(entry)
            with self.assertRaises(ValidationError): validate(doc)
        table['rows'][1][1]='GitLab CI · GitLab CI'
        table['cell_icons'][0].update(icons=['brand:gitlab'],labels=['GitLab CI'])
        with self.assertRaises(ValidationError): validate(doc)

    def test_catalog_brand_placement(self):
        from neon_explain.visual_assets import registry
        from neon_explain.schema import validate
        root=Path(__file__).resolve().parents[1]/'catalog'
        for path in root.glob('*.json'):
            doc=json.loads(path.read_text());validate(doc)
            table=next(t for t in doc['tiles'] if t['id'] in ('tools','toolchain'))
            mapped={label:ident for c in table['cell_icons']
                    for label,ident in zip(c['labels'],c['icons'])}
            for label,ident in mapped.items():
                self.assertTrue(ident.startswith('brand:'))
                name=registry().get(ident)['name']
                self.assertEqual(label,'GitLab CI' if label=='GitLab CI' and name=='GitLab' else name)
            self.assertEqual(mapped['Grafana'],'brand:grafana')
            self.assertEqual(mapped['OpenTelemetry'],'brand:opentelemetry')
            if table['id']=='tools':
                self.assertEqual(mapped['GitHub Actions'],'brand:githubactions')
                for label in ('Jenkins','Pulumi','Argo CD','Flux','Snyk','OPA'):
                    self.assertIn(label,mapped)
            else:
                self.assertEqual(mapped['PagerDuty'],'brand:pagerduty')
                for label in ('Fluent Bit','Jaeger','Opsgenie','Argo CD'):
                    self.assertIn(label,mapped)
                self.assertNotIn('Loki',mapped)
