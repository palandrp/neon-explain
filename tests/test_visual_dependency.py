"""Visual gitlink initialization and pin enforcement, using a local upstream."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which('git'), 'Git required')
class VisualDependencyTests(unittest.TestCase):
    def test_pin_and_checkout(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            env = dict(os.environ, GIT_ALLOW_PROTOCOL='file', GIT_AUTHOR_NAME='Test',
                       GIT_AUTHOR_EMAIL='test@example.invalid', GIT_COMMITTER_NAME='Test',
                       GIT_COMMITTER_EMAIL='test@example.invalid')

            def git(path, *args):
                return subprocess.check_output(['git','-C',str(path),*args], env=env,
                                               text=True, stderr=subprocess.PIPE).strip()

            upstream = root/'upstream'
            upstream.mkdir()
            git(upstream,'init','-q')
            (upstream/'runtime').write_text('visual')
            git(upstream,'add','.')
            git(upstream,'commit','-qm','Visual')
            pin = git(upstream,'rev-parse','HEAD')
            product = root/'product'
            product.mkdir()
            git(product,'init','-q')
            (product/'scripts').mkdir()
            shutil.copy2(ROOT/'scripts/fetch-visual.sh',product/'scripts/fetch-visual.sh')
            (product/'VISUAL_COMMIT').write_text(pin+'\n')
            (product/'.gitmodules').write_text('[submodule "visual"]\n\tpath = visual\n\turl = '+str(upstream)+'\n')
            git(product,'add','.')
            git(product,'commit','-qm','Prepare product')

            def fetch(path):
                return subprocess.run(['bash',str(path/'scripts/fetch-visual.sh')],env=env,
                                      capture_output=True,text=True,timeout=30)

            self.assertIn('Visual gitlink missing',fetch(product).stderr)
            git(product,'update-index','--add','--cacheinfo',f'160000,{pin},visual')
            result = fetch(product)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(git(product/'visual','rev-parse','HEAD'),pin)
            git(product,'commit','-qm','Pin Visual')
            clone=root/'clone'
            git(root,'clone','-q',str(product),str(clone))
            result=fetch(clone)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(fetch(clone).returncode,0)
            (clone/'visual/runtime').write_text('local changes')
            self.assertIn('local changes',fetch(clone).stderr)
            git(clone/'visual','restore','runtime')
            (clone/'VISUAL_COMMIT').write_text('0'*40+'\n')
            self.assertIn('gitlink does not match',fetch(clone).stderr)

    def test_static_routes_point_to_pinned_sources(self):
        from neon_explain.product import STATIC_ASSETS
        for name in ('tiles.css','renderer.js','charts.js','charts.css','diagrams.js',
                     'diagrams.css','visual-assets.js','visual-assets.css',
                     'tile-layout.js','sheet-layout.js','semantic-layout.js','joint-layout.js',
                     'tile-layout.css','sheet-layout.css','formation-layout.js','camera.js',
                     'spatial-canvas.js','spatial-canvas.css'):
            actual=(ROOT/'static'/STATIC_ASSETS['/'+name]).resolve()
            self.assertEqual(actual,ROOT/'visual/static'/name)
            self.assertTrue(actual.is_file())

    def test_runtime_build_includes_visual_and_retains_core_recipe(self):
        recipe=(ROOT/'Dockerfile').read_text()
        self.assertIn('COPY visual/neon_visual /app/visual/neon_visual',recipe)
        self.assertIn('PYTHONPATH=/app/core:/app:/app/visual',recipe)
        for name in ('tile-layout.js','sheet-layout.js','semantic-layout.js','joint-layout.js',
                     'tile-layout.css','sheet-layout.css','formation-layout.js','camera.js',
                     'spatial-canvas.js','spatial-canvas.css'):
            self.assertIn('visual/static/'+name,recipe)
        core=ROOT/'core/deploy/Dockerfile'
        if core.is_file():
            for line in core.read_text().splitlines():
                if line.startswith('CMD '):
                    # Explain migrates the database before delegating to pinned Core.
                    self.assertIn('CMD ["python","-m","neon_explain.runtime"]',recipe)
                    runtime=(ROOT/'neon_explain/runtime.py').read_text()
                    self.assertIn('from neon_core.web import main as serve',runtime)
                    self.assertLess(runtime.index('    migrate()'),runtime.index('    serve()'))
                elif line and not line.startswith('#') and not line.startswith('ENV PYTHONPATH='):
                    self.assertIn(line,recipe, f'Core runtime recipe changed: {line}')
