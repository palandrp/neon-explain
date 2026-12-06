import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from neon_explain.visual_assets import registry, RegistryError
from neon_explain.visual_assets.local import LocalRegistry, BRAND_PACK, MANIFEST
from neon_explain.visual_assets.build import compile_bundle, sanitize, TARGET, contrast_ratio, contrast_plate
from neon_explain.visual_assets.import_lucide import merge


class RegistryTests(unittest.TestCase):
    def test_metadata_and_search(self):
        r=registry()
        for query,ident in [('rocket','lucide:rocket'),('database replication','lucide:database'),('Docker','brand:docker'),('kubernetes','brand:kubernetes')]:
            self.assertEqual(r.search(query)['items'][0]['id'],ident)
        all_assets=r.search(limit=100)
        self.assertGreaterEqual(all_assets['total'],35)
        self.assertEqual(r.search(limit=2,offset=2)['items'],all_assets['items'][2:4])
        self.assertTrue(all(x['category']=='technology' for x in r.search(category='technology')['items']))
        x=r.get('lucide:rocket');self.assertNotIn('body',x);x['tags'].clear()
        self.assertTrue(r.get('lucide:rocket')['tags'])
        self.assertEqual(r.search('unmatched nonexistent')['items'],[])
        self.assertEqual(r.search('!')['items'],[])

    def test_cross_domain_coverage(self):
        r=registry()
        for query, ident in [
            ('processor chip','lucide:cpu'), ('ram capacity','lucide:memory-stick'),
            ('authentication credentials','lucide:key-round'), ('physics particle','lucide:atom'),
            ('clinical diagnosis','lucide:stethoscope'), ('money budget','lucide:wallet'),
            ('transport shipping','lucide:truck'), ('GitHub Actions','brand:githubactions'),
            ('Grafana','brand:grafana'), ('OTel','brand:opentelemetry'), ('Trivy','brand:trivy'),
            ('PagerDuty','brand:pagerduty')]:
            self.assertIn(ident,[x['id'] for x in r.search(query,limit=20)['items']],query)
        self.assertGreaterEqual(r.search()['total'],72)
        self.assertGreaterEqual(r.search(category='technology',limit=100)['total'],13)

    def test_curated_brand_pack_and_contrast(self):
        r=registry()
        for label,ident in [('Jenkins','jenkins'),('Pulumi','pulumi'),('Argo CD','argocd'),
                            ('Flux','flux'),('Snyk','snyk'),('Fluent Bit','fluentbit'),
                            ('Jaeger','jaeger'),('Opsgenie','opsgenie'),('Open Policy Agent','opa')]:
            self.assertIn('brand:'+ident,[x['id'] for x in r.search(label,limit=100)['items']])
        self.assertEqual(r.get('brand:opa')['monochrome_color'],'#FFFFFF')
        for ident in ('brand:trivy','brand:bitbucket','brand:opsgenie','brand:pulumi','brand:snyk'):
            color=r.get(ident)['color']; plate=contrast_plate(color)
            self.assertLess(contrast_ratio(color,'#151E2C'),3)
            self.assertIsNotNone(plate)
            self.assertGreaterEqual(contrast_ratio(color,plate),3)
        self.assertIsNone(contrast_plate(r.get('brand:githubactions')['color']))
        # A local Lucide expansion must not erase or duplicate the separate brand pack.
        with TemporaryDirectory() as tmp:
            candidate=Path(tmp)/'manifest.json'
            rows=json.loads(MANIFEST.read_text());rows.append(dict(rows[0],id='lucide:local-extra'))
            candidate.write_text(json.dumps(rows))
            compiled=compile_bundle(candidate,extra_paths=(BRAND_PACK,))
            self.assertIn('brand:jenkins',compiled);self.assertIn('lucide:local-extra',compiled)
            rows.append(json.loads(BRAND_PACK.read_text())[0]);candidate.write_text(json.dumps(rows))
            with self.assertRaises(ValueError): LocalRegistry(candidate,extra_paths=(BRAND_PACK,))

    def test_literal_svg_paint(self):
        self.assertIn('fill="currentColor"',sanitize('<circle cx="16.5" cy="7.5" r=".5" fill="currentColor"/>'))
        self.assertIn('opacity=".64"',sanitize('<path d="M0 0L5 5" opacity=".64"/>'))
        for opacity in ('2','-1','url(#a)','1.01'):
            with self.assertRaises(ValueError): sanitize('<path d="M0 0L5 5" opacity="'+opacity+'"/>')
        for paint in ('red','url(#x)','url(https://example.org/x)'):
            with self.assertRaises(ValueError):
                sanitize('<path d="M0 0L5 5" fill="'+paint+'"/>')

    def test_invalid_requests(self):
        r=registry()
        for v in ('<svg>','https://example.org/x','../x',{},None,'lucide:absent'):
            self.assertFalse(r.contains(v))
            with self.assertRaises(RegistryError): r.get(v)
        for args in ({'limit':101},{'offset':-1},{'limit':True},{'query':[]},{'category':None}):
            with self.assertRaises(RegistryError): r.search(**args)

    def test_artwork_compiler(self):
        self.assertEqual(compile_bundle(),TARGET.read_text())
        for v in ('<script/>','<path d="M0 0" onload="alert(1)"/>','<use href="https://example.org/a"/>','<image href="x"/>','<path d="M0 0" style="fill:red"/>','<!ENTITY x "y"><path d="M0 0"/>','<g><path d="M0 0"/></g>','<path d="&x;"/>'):
            with self.assertRaises(ValueError,msg=v): sanitize(v)
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/'manifest.json';path.write_text('[{"id":"lucide:x"}]')
            with self.assertRaises(ValueError): LocalRegistry(path)

    def test_local_pack_merge(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp);(p/'icons').mkdir();(p/'LICENSE').write_text('test license')
            (p/'icons/demo.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="M0 0L5 5"/></svg>')
            (p/'icons/demo.json').write_text('{"tags":["test"],"categories":["science"]}')
            result=merge(p,'1.2.3',[])
            self.assertEqual(result[0]['id'],'lucide:demo')
            self.assertEqual(merge(p,'1.2.3',result),result)
            (p/'icons/unsafe.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><script/></svg>')
            (p/'icons/unsafe.json').write_text('{}')
            with self.assertRaises(ValueError): merge(p,'1.2.3',result)
            skipped=[]
            self.assertEqual(merge(p,'1.2.3',result,on_unsupported=lambda ident,reason: skipped.append(ident)),result)
            self.assertEqual(skipped,['lucide:unsafe'])
