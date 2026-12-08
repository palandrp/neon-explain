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
        from neon_explain.authoring import publish
        from neon_explain.schema import SCHEMA
        publish(check=True)
        types = {v['properties']['type']['const'] for v in SCHEMA['properties']['tiles']['items']['oneOf']}
        self.assertTrue({'sequence', 'packet-header'} <= types)
