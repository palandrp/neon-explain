"""The product publishes versions from the loaded Visual provider."""
import unittest
from neon_visual import version_info
from neon_explain.product import COMPONENT_VERSIONS


class VisualVersionMetadataTests(unittest.TestCase):
    def test_product_component_matches_loaded_provider(self):
        info = version_info()
        self.assertEqual(COMPONENT_VERSIONS, ({
            'name': 'Visual', 'version': info['visual_version'],
            'api': info['visual_api'], 'schema_version': info['visual_schema_version']},))

    def test_generated_contract_includes_new_visual_variants(self):
        from neon_explain.authoring import exports, publish
        from neon_explain.mcp_server import Tools, rpc
        from neon_explain.schema import SCHEMA
        publish(check=True)
        variants = {v['properties']['type']['const']: v for v in SCHEMA['properties']['tiles']['items']['oneOf']}
        self.assertTrue({'sequence', 'packet-header', 'segmented-range'} <= variants.keys())
        self.assertTrue({'regions', 'events', 'x_axis', 'y_axis'} <= variants['chart']['properties'].keys())
        info = version_info()
        manifest = exports()['authoring.json']['visual']
        self.assertEqual((manifest['version'], manifest['api'], manifest['schema_version']),
                         (info['visual_version'], info['visual_api'], info['visual_schema_version']))
        import json
        from neon_visual.schema import TILE

        def call(name):
            status, response = rpc({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                                    'params': {'name': name, 'arguments': {}}}, Tools(None))
            self.assertEqual(status, 200)
            self.assertFalse(response['result']['isError'])
            return json.loads(response['result']['content'][0]['text'])

        caps = call('get_visual_capabilities')
        self.assertEqual({key: caps[key] for key in info}, info)
        self.assertEqual(set(caps['tile_types']), set(variants))
        schema = call('get_schema')['schema']
        self.assertEqual(schema, SCHEMA)
        self.assertEqual(schema['properties']['tiles']['items'], TILE)
