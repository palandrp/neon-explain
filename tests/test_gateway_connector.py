"""Hermes connector tests against real loopback HTTP and simulated Docker boundaries."""
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

PATH = Path(__file__).resolve().parents[1] / 'scripts/agent_adapters/hermes.py'
spec = importlib.util.spec_from_file_location('hermes_gateway_connector', PATH)
hermes = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hermes)
KEY = 'k'*48
SECRET = 'provider-private-response'


class GatewayConnectorTests(unittest.TestCase):
    def setUp(self):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                self.server.requests.append((self.path, self.headers.get('Authorization')))
                status, payload = self.server.result
                self.send_response(status)
                self.send_header('Content-Length', str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        server.requests = []
        server.result = (200, b'{"data":[{"id":"hermes-agent","parent":null}]}')
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.server = server
        self.port = str(server.server_port)
        self.expected = dict(HOST='127.0.0.1', PORT=self.port, MODEL='hermes-agent',
                             KEY=KEY, REPLY_MODE='commands')
        self.env = {'NEON_EXPLAIN_AGENT_' + k: v for k, v in self.expected.items()}

    def test_probe_uses_auth_and_adopts_primary_profile_alias(self):
        self.server.result = (200, b'{"data":[{"id":"my-profile","parent":null},{"id":"route","parent":"my-profile"}]}')
        result = hermes.probe_gateway('127.0.0.1', self.port, KEY, 'hermes-agent')
        self.assertEqual(result['code'], 'PASS')
        self.assertEqual(result['model'], 'my-profile')
        self.assertEqual(self.server.requests, [('/v1/models', 'Bearer ' + KEY)])
        result = hermes.probe_gateway('127.0.0.1', self.port, KEY, 'hermes-agent', strict=True)
        self.assertEqual(result['code'], 'MODEL_UNAVAILABLE')

    def test_probe_ambiguous_or_malformed_models(self):
        for body, code in [
            (b'{"data":[{"id":"a"},{"id":"b"}]}', 'MODEL_AMBIGUOUS'),
            (b'{"data":[{"id":42}]}', 'INVALID_RESPONSE_SHAPE'),
            (b'{"data":[]}', 'MODEL_UNAVAILABLE'),
            (SECRET.encode(), 'INVALID_JSON'),
        ]:
            with self.subTest(code=code):
                self.server.result = (200, body)
                result = hermes.probe_gateway('127.0.0.1', self.port, KEY, 'hermes-agent')
                self.assertEqual(result['code'], code)
                self.assertNotIn(SECRET, hermes.gateway_probe_text(result))

    def test_running_gateway_keeps_state_and_reuses_container_credential(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            'API_SERVER_KEY': KEY, 'API_SERVER_PORT': self.port}, clear=True):
            path = Path(directory) / '.env'
            path.write_text('API_SERVER_KEY='+'z'*48+'\nAPI_SERVER_HOST=127.0.0.1\n')
            old = path.read_bytes()
            info = hermes.remote_config(path.parent, 'chat', host='127.0.0.1')
            self.assertEqual(info['network']['code'], 'PASS')
            self.assertFalse(info['configured'])
            self.assertEqual(info['key'], KEY)
            self.assertEqual(path.read_bytes(), old)
            self.assertEqual(self.server.requests, [('/v1/models', 'Bearer ' + KEY)])

    def test_loopback_only_listener_reports_both_probes_and_persists_bind(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True):
            state = Path(directory)
            path = state / '.env'
            path.write_text(f'API_SERVER_KEY={KEY}\nAPI_SERVER_PORT={self.port}\nAPI_SERVER_HOST=127.0.0.1\n')
            info = hermes.remote_config(state, 'chat', host='127.0.0.2')
            self.assertEqual(info['network']['code'], 'CONNECTION_REFUSED')
            self.assertEqual(info['loopback']['code'], 'PASS')
            self.assertTrue(info['configured'])
            self.assertEqual(hermes.literal(path.read_text(), 'API_SERVER_HOST'), '0.0.0.0')

    def test_actual_app_reports_http_failures_with_no_body(self):
        for status, body, code in (
            (401, SECRET.encode(), 'HTTP_401'),
            (403, SECRET.encode(), 'HTTP_403'),
            (404, SECRET.encode(), 'HTTP_404'),
            (500, SECRET.encode(), 'HTTP_500'),
            (200, b'{"data":[{"id":"other"}]}', 'MODEL_UNAVAILABLE'),
            (200, SECRET.encode(), 'INVALID_JSON'),
        ):
            with self.subTest(code=code), patch.dict(os.environ, self.env, clear=True):
                self.server.result = status, body
                result = hermes.remote_check_chat(self.expected)
                self.assertEqual(result['status'], 'PROBE')
                self.assertEqual(result['code'], code)
                self.assertNotIn(KEY, json.dumps(result))
                self.assertNotIn(SECRET, json.dumps(result))

    def test_actual_app_reports_refusal_and_dns_failure(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(('127.0.0.1', 0))
            expected = dict(self.expected, PORT=str(sock.getsockname()[1]))
            env = dict(self.env, NEON_EXPLAIN_AGENT_PORT=expected['PORT'])
            with patch.dict(os.environ, env, clear=True):
                result = hermes.remote_check_chat(expected)
                self.assertEqual(result['code'], 'CONNECTION_REFUSED')
                self.assertEqual(result['stage'], 'DNS/TCP connection')
            with patch.dict(os.environ, self.env, clear=True), patch('socket.getaddrinfo',
                    side_effect=socket.gaierror(-2, SECRET)):
                result = hermes.remote_check_chat(self.expected)
                self.assertEqual(result['code'], 'DNS_FAILURE')
                self.assertNotIn(SECRET, json.dumps(result))

    def test_config_mismatch_reports_field_names_and_saved_endpoint_preflight(self):
        env = dict(self.env, NEON_EXPLAIN_AGENT_KEY='x'*48, NEON_EXPLAIN_AGENT_REPLY_MODE='dialogue')
        with patch.dict(os.environ, env, clear=True):
            result = hermes.remote_check_chat(self.expected)
        self.assertEqual(result['status'], 'CONFIGURATION_MISMATCH')
        self.assertEqual(result['fields'], ['KEY', 'REPLY_MODE'])
        self.assertEqual(result['preflight']['code'], 'PASS')
        self.assertNotIn(KEY, json.dumps(result))
        self.assertNotIn('x'*48, json.dumps(result))
        self.assertEqual(self.server.requests, [('/v1/models', 'Bearer ' + KEY)])

    def test_remote_app_entrypoint_is_callable_without_new_image(self):
        # Docker executes the host connector as source in the existing app.
        env = dict(os.environ, **self.env)
        env.pop('PUBLIC_URL', None)
        self.server.result = (401, SECRET.encode())
        process = subprocess.run([sys.executable, '-c', PATH.read_text(), '--check-chat-in-container'],
                                 input=json.dumps(self.expected), text=True, capture_output=True,
                                 env=env, timeout=15)
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(json.loads(process.stdout)['code'], 'HTTP_401')
        self.assertNotIn(SECRET, process.stdout + process.stderr)
        self.assertNotIn(KEY, process.stdout + process.stderr)

    def test_conflicting_container_bind_does_not_rewrite_env(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
                'API_SERVER_HOST': '127.0.0.1'}, clear=True):
            state = Path(directory)
            path = state / '.env'
            path.write_text(f'API_SERVER_KEY={KEY}\nAPI_SERVER_PORT={self.port}\n')
            old = path.read_bytes()
            result = hermes.remote_config(state, 'chat', host='127.0.0.2')
            self.assertEqual(result['network']['code'], 'CONNECTION_REFUSED')
            self.assertEqual(result['loopback']['code'], 'PASS')
            self.assertEqual(result['configuration_error'], 'GATEWAY_BIND_OVERRIDE')
            self.assertEqual(path.read_bytes(), old)

    def test_publication_disables_check(self):
        with patch.dict(os.environ, dict(self.env, PUBLIC_URL='https://example.test'), clear=True):
            self.assertEqual(hermes.remote_check_chat(self.expected), {'status': 'PUBLIC_MODE'})
        self.assertFalse(self.server.requests)

    def test_host_output_sanitization_and_failure_status(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'private').mkdir()
            (root / 'private/settings.env').write_text(''.join(f'{k}={v}\n' for k, v in self.env.items()))
            for result, message in (
                ({'status': 'PROBE', 'stage': 'waiting for response headers', 'code': 'HTTP_401'}, 'HTTP_401'),
                ({'status': 'PROBE', 'stage': 'DNS/TCP connection', 'code': SECRET}, 'Invalid gateway probe'),
                ({'status': 'CONFIGURATION_MISMATCH', 'fields': ['KEY'],
                  'preflight': {'stage': 'reading model discovery response', 'code': 'PASS'}}, 'configuration differs'),
                ({'status': 'CONFIGURATION_MISMATCH', 'fields': [SECRET]}, 'Invalid Chat Gateway'),
                ({'status': 'PUBLIC_MODE'}, 'disabled'),
            ):
                with self.subTest(message=message), patch.object(hermes, 'find_container', return_value='app'), \
                     patch.object(hermes, 'docker', return_value=json.dumps(result)), redirect_stdout(io.StringIO()) as output:
                    with self.assertRaisesRegex(ValueError, message) as caught:
                        hermes.check_chat(root)
                    self.assertNotIn(SECRET, str(caught.exception) + output.getvalue())
                    self.assertNotIn(KEY, str(caught.exception) + output.getvalue())

    def test_apply_prepare_local_only_probes_when_settings_differ(self):
        with patch.dict(os.environ, self.env, clear=True):
            self.assertEqual(hermes.remote_prepare_chat(self.expected),
                             {'status': 'MATCH', 'fields': [], 'public': False})
        self.assertFalse(self.server.requests)
        with patch.dict(os.environ, dict(self.env, NEON_EXPLAIN_AGENT_KEY='x'*48), clear=True):
            result = hermes.remote_prepare_chat(self.expected)
        self.assertEqual(result['status'], 'MISMATCH')
        self.assertEqual(result['fields'], ['KEY'])
        self.assertEqual(result['preflight']['code'], 'PASS')
        self.assertEqual(self.server.requests, [('/v1/models', 'Bearer ' + KEY)])
        self.assertNotIn(KEY, json.dumps(result))

    def test_apply_prepare_public_mode_never_probes_gateway(self):
        with patch.dict(os.environ, dict(self.env, PUBLIC_URL='https://example.test',
                                        NEON_EXPLAIN_AGENT_KEY='x'*48), clear=True):
            result = hermes.remote_prepare_chat(self.expected)
        self.assertEqual(result, {'status': 'MISMATCH', 'fields': ['KEY'], 'public': True})
        self.assertFalse(self.server.requests)

    def apply_fixture(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        (root / 'private').mkdir()
        settings = root / 'private/settings.env'
        settings.write_text(''.join(f'{key}={value}\n' for key, value in self.env.items()))
        return root

    def test_apply_local_mismatch_applies_and_checks_then_noops(self):
        root = self.apply_fixture()
        mismatch = {'status': 'MISMATCH', 'fields': ['KEY'], 'public': False,
                    'preflight': {'code': 'PASS', 'stage': 'reading model discovery response'}}
        match = {'status': 'MATCH', 'fields': [], 'public': False}
        with patch.object(hermes, 'prepare_chat', side_effect=[mismatch, match, match]), \
             patch.object(hermes.subprocess, 'run', return_value=Mock(returncode=0)) as run, \
             patch.object(hermes, 'check_chat') as check, redirect_stdout(io.StringIO()) as out:
            hermes.apply_chat(root)
            hermes.apply_chat(root)
        run.assert_called_once_with(['bash', str(root / 'scripts/update.sh'), '--settings-only'], cwd=root)
        self.assertEqual(check.call_count, 2)
        self.assertIn('settings already applied', out.getvalue())
        self.assertNotIn(KEY, out.getvalue())

    def test_apply_public_keeps_chat_disabled(self):
        root = self.apply_fixture()
        mismatch = {'status': 'MISMATCH', 'fields': ['KEY'], 'public': True}
        match = {'status': 'MATCH', 'fields': [], 'public': True}
        with patch.object(hermes, 'prepare_chat', side_effect=[mismatch, match, match]), \
             patch.object(hermes.subprocess, 'run', return_value=Mock(returncode=0)) as run, \
             patch.object(hermes, 'check_chat') as check, redirect_stdout(io.StringIO()) as out:
            hermes.apply_chat(root)
            hermes.apply_chat(root)
        run.assert_called_once()
        check.assert_not_called()
        self.assertIn('public access mode preserved', out.getvalue())
        self.assertNotIn('Chat Gateway: PASS', out.getvalue())

    def test_apply_refuses_unavailable_saved_endpoint_before_recreation(self):
        root = self.apply_fixture()
        mismatch = {'status': 'MISMATCH', 'fields': ['KEY'], 'public': False,
                    'preflight': {'code': 'HTTP_401', 'stage': 'waiting for response headers'}}
        with patch.object(hermes, 'prepare_chat', return_value=mismatch), \
             patch.object(hermes.subprocess, 'run') as run, \
             patch.object(hermes, 'check_chat') as check, redirect_stdout(io.StringIO()) as out:
            with self.assertRaisesRegex(ValueError, 'Application was not recreated'):
                hermes.apply_chat(root)
        run.assert_not_called()
        check.assert_not_called()
        self.assertIn('HTTP_401', out.getvalue())

    def test_apply_verifies_result_and_does_not_claim_success_on_failure(self):
        root = self.apply_fixture()
        mismatch = {'status': 'MISMATCH', 'fields': ['KEY'], 'public': True}
        for code, after in ((1, mismatch), (0, mismatch),
                            (0, {'status': 'MATCH', 'fields': [], 'public': False})):
            with self.subTest(code=code, after=after), \
                 patch.object(hermes, 'prepare_chat', side_effect=[mismatch, after]), \
                 patch.object(hermes.subprocess, 'run', return_value=Mock(returncode=code)), \
                 patch.object(hermes, 'check_chat') as check, redirect_stdout(io.StringIO()) as out:
                with self.assertRaises(ValueError):
                    hermes.apply_chat(root)
                self.assertNotIn('Chat Gateway settings applied.', out.getvalue())
                check.assert_not_called()
