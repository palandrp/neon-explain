"""Exercise role-specific deletion consent and archive navigation."""
from pathlib import Path
import shutil
import subprocess
import unittest


class DeletionUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node.js is required')
    def test_deletion_consent_and_archive_navigation(self):
        root=Path(__file__).resolve().parents[1]
        subprocess.run(['node','tests/deletion_ui.js'],cwd=root,check=True,timeout=15)
