"""Gateway readiness output and the authenticated model discovery request."""
import contextlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from neon_explain import chat, chat_readiness


class ReadinessTests(unittest.TestCase):
    def probe(self, env):
        output = io.StringIO()
        with (patch.dict(os.environ, env, clear=True),
              contextlib.redirect_stdout(output), contextlib.redirect_stderr(output)):
            code = chat_readiness.probe()
        return code, output.getvalue()

    def environment(self, port):
        return {'NEON_EXPLAIN_AGENT_KEY': 'x'*48, 'NEON_EXPLAIN_AGENT_MODEL': 'agent',
                'NEON_EXPLAIN_AGENT_HOST': '127.0.0.1', 'NEON_EXPLAIN_AGENT_PORT': str(port)}

    def test_public_and_unconfigured(self):
        with patch.object(chat, 'check_gateway') as check:
            self.assertEqual(self.probe({'PUBLIC_URL': 'https://example.test'})[0], 0)
            self.assertEqual(self.probe({})[0], 1)
            check.assert_not_called()

    def test_model_discovery_and_http_failure(self):
        requests = []
        secret = 'private-provider-error'
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                requests.append((self.path, self.headers.get('Authorization')))
                status, body = self.server.result
                self.send_response(status)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            env = self.environment(server.server_port)
            for status, body, code, message in (
                (200, b'{"data":[{"id":"agent"}]}', 0, 'Chat Gateway: ready'),
                (401, secret.encode(), 1, 'HTTP 401'),
                (200, b'{"data":[{"id":"other"}]}', 1, 'model is unavailable'),
                (200, secret.encode(), 1, 'unavailable'),
            ):
                with self.subTest(status=status, code=code, message=message):
                    server.result = (status, body)
                    actual, output = self.probe(env)
                    self.assertEqual(actual, code)
                    self.assertIn(message, output)
                    self.assertNotIn(secret, output)
                    self.assertNotIn(env['NEON_EXPLAIN_AGENT_KEY'], output)
            self.assertEqual(requests, [('/v1/models', 'Bearer ' + 'x'*48)]*4)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_tcp_refusal(self):
        # Hold a bound socket without listening so the port cannot be taken.
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(('127.0.0.1', 0))
            code, output = self.probe(self.environment(sock.getsockname()[1]))
        self.assertEqual(code, 1)
        self.assertIn('connection_refused', output)

    def test_dns_failure_excludes_exception_text(self):
        with patch('socket.getaddrinfo', side_effect=socket.gaierror(-2, 'private-host')):
            code, output = self.probe(self.environment(8642))
        self.assertEqual(code, 1)
        self.assertIn('dns_failure', output)
        self.assertNotIn('private-host', output)

    def test_worker_deadline_covers_dns_stall(self):
        # A separate Python process blocks before a TCP socket exists.
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / 'dns-pid'
            source = f"""import os, socket, time, sys
from pathlib import Path
sys.path[:] = {sys.path!r}
from neon_explain import chat_readiness
def stall(*args, **kwargs):
    Path({str(marker)!r}).write_text(str(os.getpid()))
    time.sleep(60)
socket.getaddrinfo = stall
sys.exit(chat_readiness.probe())
"""
            started = time.monotonic()
            output = io.StringIO()
            with (patch.dict(os.environ, self.environment(8642), clear=True),
                  patch.object(chat_readiness, 'PROBE_TIMEOUT', 4),
                  contextlib.redirect_stderr(output)):
                self.assertEqual(chat_readiness.run_worker([sys.executable, '-S', '-u', '-c', source]), 1)
            self.assertIn('probe deadline exceeded', output.getvalue())
            self.assertLess(time.monotonic() - started, 10)
            pid = int(marker.read_text())
            with self.assertRaises(ProcessLookupError):
                os.kill(pid, 0)

    def test_worker_deadline_covers_http_stall(self):
        received, release = threading.Event(), threading.Event()
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                received.set()
                release.wait(15)

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        source = f"import sys; sys.path[:] = {sys.path!r}; from neon_explain import chat_readiness; sys.exit(chat_readiness.probe())"
        try:
            output = io.StringIO()
            with (patch.dict(os.environ, self.environment(server.server_port), clear=True),
                  patch.object(chat_readiness, 'PROBE_TIMEOUT', 4),
                  contextlib.redirect_stderr(output)):
                self.assertEqual(chat_readiness.run_worker([sys.executable, '-S', '-u', '-c', source]), 1)
            self.assertTrue(received.is_set())
            self.assertIn('probe deadline exceeded', output.getvalue())
        finally:
            release.set()
            server.shutdown()
            server.server_close()
            thread.join()

    def test_supervised_cli(self):
        with patch.dict(os.environ, {'PUBLIC_URL': 'https://example.test'}, clear=True):
            result = subprocess.run([sys.executable, '-m', 'neon_explain.chat_readiness'],
                                    capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('disabled (public access mode)', result.stdout)
