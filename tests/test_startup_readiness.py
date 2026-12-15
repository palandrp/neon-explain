"""Gateway readiness output and the authenticated model discovery request."""
import contextlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import os
import socket
import threading
import unittest
from unittest.mock import patch

from neon_explain import chat, chat_readiness


class ReadinessTests(unittest.TestCase):
    def probe(self, env):
        output = io.StringIO()
        with (patch.dict(os.environ, env, clear=True),
              contextlib.redirect_stdout(output), contextlib.redirect_stderr(output)):
            code = chat_readiness.main()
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
