"""Diagnostics must identify failures without persisting chat or gateway payloads."""
import importlib.util
import io
import json
import os
import socket
import shutil
import subprocess
from pathlib import Path
import threading
import unittest
from email.message import Message
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from neon_explain import chat
from neon_explain.chat_diagnostics import ChatTrace

SECRET = 'secret-prompt-or-gateway-payload-TEST'
KEY = 'secret-auth-token-TEST-' * 3
PAYLOAD = {'messages': [{'role': 'user', 'content': SECRET}]}
ID = 'a' * 32


def environment(port):
    return {'NEON_EXPLAIN_AGENT_KEY': KEY, 'NEON_EXPLAIN_AGENT_HOST': '127.0.0.1',
            'NEON_EXPLAIN_AGENT_PORT': str(port), 'NEON_EXPLAIN_AGENT_MODEL': 'hermes-agent',
            'NEON_EXPLAIN_AGENT_REPLY_MODE': 'commands'}


def chunk(value):
    return b'data: ' + json.dumps(value).encode() + b'\n\n'


class ChatDiagnosticsTests(unittest.TestCase):
    def assert_private(self, trace):
        serialized = json.dumps(trace.summary())
        self.assertNotIn(SECRET, serialized)
        self.assertNotIn(KEY, serialized)

    def test_dns_and_tcp_failures(self):
        for exc, code in ((socket.gaierror(-2, SECRET), 'dns_failure'),
                          (ConnectionRefusedError(111, SECRET), 'connection_refused'),
                          (TimeoutError(SECRET), 'socket_timeout')):
            with self.subTest(code=code), patch.dict(os.environ, environment(8642), clear=True), \
                    patch('http.client.HTTPConnection.connect', side_effect=exc):
                trace = ChatTrace()
                with self.assertRaises(chat.ChatError) as caught:
                    chat.reply(PAYLOAD, request_id=ID, trace=trace)
                self.assertEqual(caught.exception.status, 502)
                self.assertEqual(trace.failure['code'], code)
                self.assertEqual(trace.failure['stage'], 'connect')
                self.assert_private(trace)
                self.assertTrue(chat.BUSY.acquire(False)); chat.BUSY.release()

    def test_real_refused_socket_and_report_network(self):
        with socket.socket() as reserved:
            reserved.bind(('127.0.0.1', 0))
            port = reserved.getsockname()[1]
            trace = ChatTrace()
            with patch.dict(os.environ, environment(port), clear=True):
                with self.assertRaises(chat.ChatError):
                    chat.reply(PAYLOAD, request_id=ID, trace=trace)
            network = trace.summary()['network']
            self.assertEqual((network['host'], network['port']), ('127.0.0.1', port))
            self.assertEqual(network['resolved_ips'], ['127.0.0.1'])
            self.assertEqual(network['attempts'][0]['outcome'], 'connection_refused')
            self.assertIsNone(network['peer_ip'])
            self.assertNotIn('network', trace.summary(include_network=False))
            self.assert_private(trace)

    def test_http_and_stream_failures_and_success(self):
        frames = (b'event: hermes.tool.progress\ndata: ' + json.dumps({'toolCallId': SECRET, 'status': 'completed'}).encode() + b'\n\n' +
                  chunk({'choices': [{'delta': {'reasoning_content': SECRET}, 'finish_reason': None}]}))
        done = chunk({'choices': [{'delta': {'content': SECRET}, 'finish_reason': 'stop'}]}) + b'data: [DONE]\n\n'
        cases = [(401, 'application/json', SECRET.encode(), 'gateway_unauthorized'),
                 (429, 'application/json', SECRET.encode(), 'gateway_rate_limited'),
                 (200, 'application/json', SECRET.encode(), 'invalid_json'),
                 (200, 'text/event-stream', frames, 'incomplete_stream'),
                 (200, 'text/event-stream', chunk({'error': {'message': SECRET}}), 'gateway_stream_error'),
                 (200, 'text/event-stream', frames + done, None)]
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_): pass
            def do_POST(self):
                self.rfile.read(int(self.headers['Content-Length']))
                status, mime, body = self.server.case[:3]
                self.send_response(status); self.send_header('Content-Type', mime)
                self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with patch.dict(os.environ, environment(server.server_port), clear=True):
                for case in cases:
                    with self.subTest(code=case[3]):
                        server.case = case
                        trace = ChatTrace()
                        if case[3]:
                            with self.assertRaises(chat.ChatError): chat.reply(PAYLOAD, request_id=ID, trace=trace)
                            self.assertEqual(trace.failure['code'], case[3])
                        else:
                            result = chat.reply(PAYLOAD, request_id=ID, trace=trace)
                            self.assertEqual(result['outcome'], 'invalid_outcome')
                            self.assertNotIn(SECRET, result['reply'])
                            self.assertIsNone(trace.failure)
                            self.assertEqual(trace.activity['tool_completed'], 1)
                            self.assertEqual(trace.activity['model_delta'], 2)
                        self.assertEqual(trace.gateway_status, case[0]); self.assert_private(trace)
                        self.assertEqual(trace.network['peer_ip'], '127.0.0.1')
                        self.assertEqual(trace.network['attempts'][0]['outcome'], 'connected')
        finally:
            server.shutdown(); server.server_close()

    @unittest.skipUnless(shutil.which('node'), 'Node required for chat browser-controller test')
    def test_browser_failure_markers(self):
        subprocess.run(['node', str(Path(__file__).with_name('chat_diagnostics.js'))], check=True, timeout=15)

    @unittest.skipUnless(importlib.util.find_spec('neon_core'), 'Pinned Core checkout required')
    def test_stop_requires_local_admin_csrf_and_exact_request_id(self):
        os.environ['NEON_PRODUCT'] = 'neon_explain.product'
        from contextlib import nullcontext
        from neon_core.errors import Error
        from neon_explain import domain
        route = '/api/explain/chat-stop'
        responses = []
        class Handler:
            def __init__(self, role='admin', data=None):
                self.role = role
                raw = json.dumps(data or {'request_id':ID}).encode()
                self.headers = Message()
                for k, v in [('Host','local'),('Origin','local'),('X-CSRF-Token','token'),
                             ('Content-Type','application/json'),('Content-Length',str(len(raw)))]:
                    self.headers[k] = v
                self.rfile = io.BytesIO(raw)
            def require(self, c, csrf=False):
                if not csrf:
                    raise AssertionError('Missing CSRF check')
                return {'role':self.role, 'id':'owner'}
            def send(self,status,body):
                responses.append((status,body))
        with patch.object(domain.db,'transaction',return_value=nullcontext(None)), \
                patch.dict(os.environ,environment(8642),clear=True), \
                patch.object(domain.chat_progress,'cancel',return_value=True) as stop:
            for handler in (Handler('viewer'), Handler(data={'request_id':'bad'}),
                            Handler(data={'request_id':ID,'owner':'someone'})):
                with self.assertRaises(Error):
                    domain.handle(handler,route,'POST')
            with patch.dict(os.environ,{'PUBLIC_URL':'https://example.test'}), self.assertRaises(Error):
                domain.handle(Handler(),route,'POST')
            stop.assert_not_called()
            domain.handle(Handler(),route,'POST')
            stop.assert_called_once_with('owner',ID)
            self.assertEqual(responses,[(200,{'stopped':True})])

    @unittest.skipUnless(importlib.util.find_spec('neon_core'), 'Pinned Core checkout required')
    def test_core_capture_metadata_and_allowlists(self):
        os.environ['NEON_PRODUCT'] = 'neon_explain.product'
        from neon_core import diagnostics as diag
        from neon_core.errors import Error
        from neon_explain import domain
        self.assertIn('/api/explain/chat', diag.CAPTURE_ROUTES)
        events = diag.browser_events([{'action': 'click', 'target': 'exChatSend'},
                    {'action': 'function', 'function': 'exChatRequestFailed', 'message': SECRET}])
        self.assertEqual(events, [{'action': 'click', 'target': 'exChatSend'},
                                  {'action': 'function', 'function': 'exChatRequestFailed'}])
        # Actual domain body parsing + bridge; Core recorder context, auth/DB stubbed.
        raw = json.dumps(PAYLOAD).encode()
        class Handler:
            request_id = ID
            headers = Message()
            for key, value in [('Host','local'), ('Origin','local'), ('X-CSRF-Token','secret'),
                               ('Content-Type','application/json'), ('Content-Length',str(len(raw)))]:
                headers[key] = value
            def require(self, c, csrf=False): return {'id': 'admin', 'role': 'admin'}
        handler = Handler(); handler.rfile = io.BytesIO(raw)
        left, right = socket.socketpair(); handler.connection = left
        item = {'route': '/api/explain/chat'}
        token = diag.CURRENT.set(item)
        try:
            from contextlib import nullcontext
            with left, right, patch.object(domain.db, 'transaction', return_value=nullcontext(None)), \
                    patch.dict(os.environ, environment(8642), clear=True), \
                    patch('http.client.HTTPConnection.connect', side_effect=socket.gaierror(-2, SECRET)), \
                    patch.object(domain, 'TurnJournal') as journal, \
                    patch.object(diag, 'event') as emitted:
                journal.return_value.active = False
                with self.assertRaises(Error) as caught: domain.handle(handler, '/api/explain/chat', 'POST')
                diag.response(caught.exception.status, {'error': caught.exception.message}, 100)
                self.assertEqual(item['response']['message'], 'Agent connection or response failed. Check the shared display before retrying.')
                self.assertEqual(item['agent_gateway']['failure']['code'], 'dns_failure')
                self.assertEqual(emitted.call_args.kwargs['request_id'], ID)
                self.assertEqual(item['diagnostic_error'], {'stage': 'connect', 'code': 'dns_failure'})
                self.assertNotIn('network', emitted.call_args.kwargs['agent_gateway'])
                self.assertNotIn(SECRET, json.dumps(item))
                self.assertNotIn(KEY, json.dumps(item))
                self.assertNotIn('request', item)
        finally:
            diag.CURRENT.reset(token)
