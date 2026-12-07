"""Offline authoring exports and localized bundle checks."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from neon_explain import authoring
from neon_explain.schema import SCHEMA

ROOT = Path(__file__).resolve().parents[1]


class AuthoringTests(unittest.TestCase):
    def test_exports_match_runtime(self):
        authoring.publish(check=True)
        exports = authoring.exports()
        self.assertEqual(exports['document.schema.json'], SCHEMA)
        manifest = exports['authoring.json']
        pin = (ROOT / 'VISUAL_COMMIT').read_text().strip()
        self.assertEqual(manifest['visual']['commit'], pin)
        for resource in manifest['visual']['resources'].values():
            self.assertIn('/' + pin + '/', resource['url'])
            self.assertTrue((ROOT / resource['path']).exists())

    def test_shipped_localizations(self):
        paths = sorted((ROOT / 'catalog').glob('*.json'))
        self.assertEqual(authoring.validate_bundle(paths), len(paths))

    def test_bundle_rejects_drift(self):
        source = json.loads((ROOT / 'catalog/sre.json').read_text())
        variant = json.loads((ROOT / 'catalog/sre.ru.json').read_text())
        with tempfile.TemporaryDirectory() as directory:
            a, b = (Path(directory) / name for name in ('source.json', 'ru.json'))
            a.write_text(json.dumps(source), encoding='utf-8')

            def check(change, message):
                value = copy.deepcopy(variant)
                change(value)
                b.write_text(json.dumps(value), encoding='utf-8')
                with self.assertRaisesRegex(ValueError, message):
                    authoring.validate_bundle([a, b])

            check(lambda d: d['translation'].update(source_digest='0' * 64), 'source digest mismatch')
            check(lambda d: d['tiles'].reverse(), 'visual structures differ')
            check(lambda d: d['tiles'][0].update(icon='lucide:rocket'), 'visual structures differ')
            check(lambda d: d['tiles'][0].update(icon='lucide:missing-asset'), 'Unknown visual asset')
            numeric = next(i for i, tile in enumerate(variant['tiles']) if tile['type'] == 'chart')
            check(lambda d: d['tiles'][numeric]['series'][0]['values'].__setitem__(0, 1), 'visual structures differ')
            b.write_text(json.dumps(variant), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'include the canonical source'):
                authoring.validate_bundle([b])
            with self.assertRaisesRegex(ValueError, 'Duplicate document ID'):
                authoring.validate_bundle([a, a])
            a.write_text('{"id":"a","id":"b"}', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'Duplicate JSON key'):
                authoring.validate_bundle([a])
            a.write_bytes(b' ' * (authoring.MAX_FILE_BYTES + 1))
            with self.assertRaisesRegex(ValueError, 'Input exceeds'):
                authoring.validate_bundle([a])

    def test_cli_missing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run([sys.executable, '-m', 'neon_explain.authoring', '--validate',
                                     str(Path(directory) / 'absent.json')], cwd=ROOT,
                                    capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 1)
            self.assertIn('absent.json', result.stderr)
            self.assertNotIn('Traceback', result.stderr)


if __name__ == '__main__':
    unittest.main()
