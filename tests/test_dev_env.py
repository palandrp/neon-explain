import os
import sqlite3
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from scripts import dev_env


class DevEnvironmentTests(unittest.TestCase):
    def test_python_version(self):
        for version in ((3, 9), (3, 12), (3, 14)):
            with self.subTest(version=version), self.assertRaises(dev_env.PreflightError):
                dev_env.check_python(version)
        dev_env.check_python((3, 13))

    def test_sqlite_connection_closed(self):
        connection = sqlite3.connect(':memory:')
        self.addCleanup(connection.close)
        with patch.object(dev_env.sqlite3, 'connect', return_value=connection):
            dev_env.check_python((3, 13))
        with self.assertRaises(sqlite3.ProgrammingError):
            connection.execute('SELECT 1')

    def test_sqlite_connection_closed_on_failure(self):
        connection = sqlite3.connect(':memory:')
        self.addCleanup(connection.close)
        connection.set_authorizer(lambda *args: sqlite3.SQLITE_DENY)
        with patch.object(dev_env.sqlite3, 'connect', return_value=connection):
            with self.assertRaises(dev_env.PreflightError):
                dev_env.check_python((3, 13))
        with self.assertRaises(sqlite3.ProgrammingError):
            connection.execute('SELECT 1')

    def test_browser_precedence(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = [Path(tmp) / name for name in ('explicit', 'system', 'managed')]
            for path in paths:
                path.touch(mode=0o700)
            explicit, system, managed = map(str, paths)
            chromium = SimpleNamespace(executable_path=managed)
            with patch.object(dev_env.shutil, 'which', return_value=system):
                self.assertEqual(dev_env.select_browser(chromium, override=explicit), explicit)
                self.assertEqual(dev_env.select_browser(chromium), system)
                with self.assertRaises(dev_env.PreflightError):
                    dev_env.select_browser(chromium, override=explicit + '.missing')
            with patch.object(dev_env.shutil, 'which', return_value=None):
                self.assertEqual(dev_env.select_browser(chromium), managed)
                os.chmod(managed, 0o600)
                with self.assertRaises(dev_env.PreflightError):
                    dev_env.select_browser(chromium)
            with self.assertRaises(dev_env.PreflightError):
                dev_env.select_browser(chromium, override='')

    def test_missing_tools(self):
        with patch.object(dev_env.shutil, 'which', return_value=None):
            with self.assertRaisesRegex(dev_env.PreflightError, 'git not found'):
                dev_env.check_tools()


if __name__ == '__main__':
    unittest.main()
