"""Regression tests for the disposable acceptance harness."""
from http.client import HTTPException
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import MagicMock, patch


spec = importlib.util.spec_from_file_location(
    'product_acceptance', Path(__file__).with_name('product_acceptance.py'))
acceptance = importlib.util.module_from_spec(spec)
spec.loader.exec_module(acceptance)


class ProductAcceptanceHarnessTests(unittest.TestCase):
    def test_http_request(self):
        with patch.object(acceptance, 'HTTPConnection') as connect:
            connection = connect.return_value
            response = connection.getresponse.return_value
            response.status = 200
            response.read.return_value = b'{"ok":true}'
            response.getheaders.return_value = [('Content-Type', 'application/json')]
            data, headers = acceptance.http('/healthz')
            self.assertEqual(data, {'ok': True})
            self.assertEqual(headers['Content-Type'], 'application/json')
            connect.assert_called_once_with('127.0.0.1', acceptance.HTTP_PORT, timeout=5)
            connection.request.assert_called_once_with(
                'GET', '/healthz', body=None, headers={'Origin': acceptance.ORIGIN})
            connection.close.assert_called_once()

    def test_readiness_retries_protocol_errors(self):
        proc = MagicMock()
        proc.poll.return_value = None
        probe = MagicMock(side_effect=[HTTPException('not ready'), None])
        with patch.object(acceptance.subprocess, 'Popen', return_value=proc), \
                patch.object(acceptance.time, 'sleep'):
            with acceptance.service('test-service', {}, probe):
                self.assertEqual(probe.call_count, 2)
        proc.terminate.assert_called_once()
        proc.wait.assert_called_once_with(timeout=5)
