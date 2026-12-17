import shutil
import subprocess
from pathlib import Path
import unittest


class CatalogKeyboardTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node.js is required')
    def test_keyboard_contract(self):
        root = Path(__file__).resolve().parents[1]
        subprocess.run(['node', 'tests/catalog_keyboard.js'], cwd=root, check=True, timeout=15)
