"""Core gitlink initialization and pin enforcement using local Git repositories."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


@unittest.skipUnless(shutil.which('git'), 'Git required')
class CoreDependencyTests(unittest.TestCase):
    def test_submodule_init_and_pin_enforcement(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            env = dict(os.environ, GIT_ALLOW_PROTOCOL='file', GIT_AUTHOR_NAME='Test',
                       GIT_AUTHOR_EMAIL='test@example.invalid', GIT_COMMITTER_NAME='Test',
                       GIT_COMMITTER_EMAIL='test@example.invalid')

            def git(path, *args):
                return subprocess.check_output(['git', '-C', str(path), *args],
                                               env=env, text=True, stderr=subprocess.PIPE).strip()

            upstream = root / 'upstream'
            upstream.mkdir()
            git(upstream, 'init', '-q')
            (upstream / 'runtime').write_text('core')
            git(upstream, 'add', '.')
            git(upstream, 'commit', '-qm', 'Core')
            pin = git(upstream, 'rev-parse', 'HEAD')
            product = root / 'product'
            product.mkdir()
            git(product, 'init', '-q')
            (product / 'scripts').mkdir()
            shutil.copy2(Path(__file__).resolve().parents[1] / 'scripts/fetch-core.sh',
                         product / 'scripts/fetch-core.sh')
            (product / 'CORE_COMMIT').write_text(pin + '\n')
            git(product, 'submodule', 'add', str(upstream), 'core')
            git(product, 'add', '.')
            git(product, 'commit', '-qm', 'Product')
            clone = root / 'clone'
            git(root, 'clone', '-q', str(product), str(clone))
            self.assertFalse((clone / 'core/.git').exists())

            def fetch():
                return subprocess.run(['bash', str(clone / 'scripts/fetch-core.sh')],
                                      env=env, capture_output=True, text=True)

            result = fetch()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(git(clone / 'core', 'rev-parse', 'HEAD'), pin)
            self.assertEqual(fetch().returncode, 0)
            (clone / 'core/runtime').write_text('dirty')
            self.assertNotEqual(fetch().returncode, 0)
            git(clone / 'core', 'restore', 'runtime')
            (clone / 'CORE_COMMIT').write_text('0' * 40 + '\n')
            result = fetch()
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('gitlink does not match', result.stderr)
