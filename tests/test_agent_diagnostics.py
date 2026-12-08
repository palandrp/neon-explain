"""Diagnostic failures must identify the failing stage without leaking credentials."""
import importlib.util
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock
import urllib.error

PATH = Path(__file__).resolve().parents[1] / 'scripts/agent_adapters/hermes.py'
spec = importlib.util.spec_from_file_location('hermes_connector', PATH)
hermes = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hermes)
SECRET = 'secret-do-not-print-' * 3


class DiagnosticTests(unittest.TestCase):
    def test_wire_failures_are_scoped_and_sanitized(self):
        for exc, code in [
            (urllib.error.HTTPError('http://example.invalid/' + SECRET, 401, SECRET, {}, None), 'HTTP_401'),
            (urllib.error.URLError(socket.gaierror(-2, SECRET)), 'DNS_FAILURE'),
            (urllib.error.URLError(ConnectionRefusedError(111, SECRET)), 'CONNECTION_REFUSED'),
            (TimeoutError(SECRET), 'TIMEOUT'),
        ]:
            with self.subTest(code=code):
                opener = Mock()
                opener.open.side_effect = exc
                with patch.object(hermes.urllib.request, 'build_opener', return_value=opener):
                    with self.assertRaises(hermes.ProbeFailure) as caught:
                        hermes.probe_mcp('a' * 48)
                self.assertEqual(hermes.remote_failure(caught.exception), 'initialize:' + code)
                self.assertNotIn(SECRET, hermes.remote_failure(caught.exception))

    def test_remote_process_reports_missing_config(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run([sys.executable, str(PATH), '--configure-in-container', 'mcp', directory],
                                    input=json.dumps({'token': 'a'*48}), text=True, capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, '')
            self.assertEqual(result.stderr.strip(), 'NEON_CONNECT_FAILURE=configuration:CONFIG_MISSING_OR_SYMLINK')

    def test_docker_only_exposes_allowlisted_codes(self):
        for stderr, expected in [
            (SECRET + '\nNEON_CONNECT_FAILURE=initialize:HTTP_403\n', 'initialize: HTTP_403'),
            ('NEON_CONNECT_FAILURE=configuration:' + SECRET, 'Docker exec exit 1'),
        ]:
            with patch.object(hermes.subprocess, 'run', return_value=Mock(returncode=1, stderr=stderr, stdout=SECRET)):
                with self.assertRaises(ValueError) as caught:
                    hermes.docker('exec', '--configure-in-container')
            self.assertIn(expected, str(caught.exception))
            self.assertNotIn(SECRET, str(caught.exception))

    def test_permission_and_yaml_are_sanitized(self):
        self.assertEqual(hermes.failure_code(PermissionError(SECRET)), 'PERMISSION_DENIED')
        self.assertEqual(hermes.failure_code(ValueError(SECRET)), 'UNEXPECTED_FAILURE')
        try:
            from ruamel.yaml.error import YAMLError
        except ImportError:
            self.skipTest('ruamel.yaml is provided by Hermes, not required on the Explain host')
        self.assertEqual(hermes.failure_code(YAMLError(SECRET)), 'INVALID_YAML')


if __name__ == '__main__':
    unittest.main()
