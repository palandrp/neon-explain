"""Executable module boundaries and substitution checks."""
import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from neon_explain.json_contract import ValidationError, obj
from neon_explain.tile_contract import BASE, ASSET_ID, TileModule, TileRegistry
from neon_explain.schema import validate
from neon_explain.mcp_server import Tools

ROOT = Path(__file__).resolve().parents[1]


class ArchitectureTests(unittest.TestCase):
    def test_provider_dispatch_and_asset_discovery(self):
        calls = []
        def variant(kind):
            return obj({**BASE, 'type': {'const':kind},
                        'custom': obj({'art': ASSET_ID})}, ['id','title','span','tone','type','custom'])
        def module(kind):
            return TileModule(kind, (variant(kind),), lambda t: calls.append(kind), ValueError)
        registry = TileRegistry((module('one'), module('two')))
        tile = {'id':'a','title':'a','span':2,'tone':'cyan','type':'two','custom':{'art':'test:asset'}}
        registry.validate(tile)
        self.assertEqual(calls, ['two'])
        self.assertEqual(list(registry.asset_references(tile)), ['test:asset'])
        with self.assertRaises(ValueError):
            TileRegistry((module('one'), module('one')))
        with self.assertRaises(ValueError):
            TileRegistry((module('one'), TileModule('other', (variant('one'),), lambda _:None, ValueError)))
        with self.assertRaises(ValidationError):
            registry.validate({'type':'absent'})

    def test_asset_provider_substitution(self):
        document = json.loads((ROOT/'catalog/devops.json').read_text())
        document = copy.deepcopy(document)
        document['tiles'][0]['icon'] = 'test:custom'
        class Provider:
            def contains(self, ident):
                return True
        self.assertEqual(validate(document, assets=Provider()), document)
        with self.assertRaises(ValidationError):
            validate(document)

    def test_mcp_catalog_port_without_sqlite(self):
        class Stub:
            def search(self, query, limit, offset, include_archived):
                return [{'query':query,'limit':limit,'offset':offset,'include_archived':include_archived}]
            def show(self, ident, expected_revision):
                return {'id':ident,'revision':expected_revision}
        tools = Tools(Stub())
        self.assertEqual(tools.call('search_explanations',{'query':'hello'})[0]['query'],'hello')
        self.assertEqual(tools.call('show_explanation',{'id':'test','expected_revision':3}),{'id':'test','revision':3})

    def test_mcp_and_import_are_not_dependencies_of_each_other(self):
        for first, absent in [('data_cli','mcp_server'),('mcp_server','catalog'),('tile_contract','visual_assets.local')]:
            code = f'import neon_explain.{first}; import sys; assert "neon_explain.{absent}" not in sys.modules'
            subprocess.run([sys.executable,'-c',code], cwd=ROOT, check=True, timeout=10)

    def test_engines_in_minimal_source_trees(self):
        shared = ['neon_explain/__init__.py','neon_explain/json_contract.py',
                  'neon_explain/tile_contract.py','neon_explain/visual_assets/__init__.py',
                  'neon_explain/visual_assets/contract.py']
        for engine in ('diagrams','charts'):
            with self.subTest(engine=engine), tempfile.TemporaryDirectory() as tmp:
                target = Path(tmp)
                files = shared + [f'neon_explain/{engine}/__init__.py',f'neon_explain/{engine}/contract.py',
                                  f'tests/test_{engine}_unit.py',f'tests/{engine[:-1]}_fixture.json']
                for name in files:
                    dst = target/name; dst.parent.mkdir(parents=True,exist_ok=True)
                    shutil.copy2(ROOT/name,dst)
                result = subprocess.run([sys.executable,'-m','unittest','discover','-s','tests','-v'],
                                        cwd=target,capture_output=True,text=True,timeout=20)
                self.assertEqual(result.returncode,0,result.stderr)

    def test_registry_in_minimal_source_tree(self):
        files = ['neon_explain/__init__.py','static/visual-assets.js','tests/test_visual_assets.py']
        files += [str(p.relative_to(ROOT)) for p in (ROOT/'neon_explain/visual_assets').iterdir() if p.is_file()]
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)
            for name in files:
                dst=target/name;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(ROOT/name,dst)
            result = subprocess.run([sys.executable,'-m','unittest','discover','-s','tests','-v'],cwd=target,capture_output=True,text=True,timeout=20)
            self.assertEqual(result.returncode,0,result.stderr)
