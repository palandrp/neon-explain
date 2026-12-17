import shutil
import subprocess
from pathlib import Path
import unittest


class ScrollDiagnosticsTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node.js is required')
    def test_scroll_trace_contract(self):
        root = Path(__file__).resolve().parents[1]
        subprocess.run(['node', 'tests/scroll_diagnostics.js'], cwd=root, check=True, timeout=15)

    @unittest.skipUnless(shutil.which('node'), 'Node.js is required')
    def test_explain_viewport_resize(self):
        root = Path(__file__).resolve().parents[1]
        subprocess.run(['node', 'tests/explain_resize.js'], cwd=root, check=True, timeout=15)
