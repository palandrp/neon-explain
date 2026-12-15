"""Agent liveness: meaningful events extend only the inactivity budget."""
import io
import json
import os
import socket
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
from neon_explain import chat, chat_progress as progress
from neon_explain.chat_deadline import ActivityDeadline

ID = 'a' * 32
PAYLOAD = {'messages': [{'role': 'user', 'content': 'Improve the sheet'}]}


def event(name, value):
    return b'event: ' + name.encode() + b'\ndata: ' + json.dumps(value).encode() + b'\n\n'


def tool(ident, status):
    return event('hermes.tool.progress', {'toolCallId': ident, 'status': status, 'label': 'private'})


def chunk(delta=None, finish=None):
    return event('message', {'choices': [{'delta': delta or {}, 'finish_reason': finish}]})


DONE = chunk(finish='stop') + b'data: [DONE]\n\n'


class DeadlineTests(unittest.TestCase):
    def test_blocking_io_and_no_resurrection(self):
        sock, peer = socket.socketpair()
        with sock, peer:
            sock.settimeout(2)
            deadline = ActivityDeadline(sock, .15, 1)
            try:
                self.assertEqual(sock.recv(1), b'')
                self.assertEqual(deadline.reason(), 'idle')
                with self.assertRaises(TimeoutError): deadline.touch()
                with self.assertRaises(TimeoutError): deadline.check()
            finally:
                deadline.cancel()

    def test_cancel_does_not_shutdown_socket(self):
        sock, peer = socket.socketpair()
        with sock, peer:
            deadline = ActivityDeadline(sock, .08, .1)
            deadline.cancel()
            time.sleep(.12)
            peer.sendall(b'x')
            sock.settimeout(1)
            self.assertEqual(sock.recv(1), b'x')
            with self.assertRaises(TimeoutError): deadline.touch()

    def test_only_meaningful_activity_renews(self):
        frames = (b': keepalive\n\n' + event('hermes.status', {'text': 'still working'}) +
                  tool('1', 'running') + tool('1', 'running') + tool('1', 'completed') +
                  tool('1', 'completed') + tool('1', 'running') + tool('2', 'completed') +
                  chunk({'reasoning_content': ' '}) + chunk({'content': ' '}) +
                  chunk({'reasoning_content': 'thinking'}) + chunk({'content': 'done'}) + DONE)
        class Deadline:
            def check(self): pass
        observed = []
        result = progress.completion(io.BytesIO(frames), Deadline(), 'commands', lambda _: None, observed.append)
        self.assertIsNone(result)
        self.assertEqual(observed, ['tool_started', 'tool_completed', 'tool_completed', 'model_delta', 'model_delta'])

    def test_progress_snapshot_is_scoped_and_poll_does_not_renew(self):
        with patch.object(progress.time, 'monotonic', return_value=10) as clock:
            progress.begin(1, ID)
            self.addCleanup(progress.end, 1, ID)
            clock.return_value = 12
            progress.activity(1, ID, 'tool_completed')
            clock.return_value = 19
            progress.update(1, ID, 'working')  # Generic status is not renewal.
            progress.activity(2, ID, 'tool_completed')
            self.assertEqual(progress.snapshot(1, ID), {'phase': 'working', 'active': True,
                'elapsed_seconds': 9, 'idle_seconds': 7, 'completed_tools': 1})
            self.assertEqual(progress.snapshot(2, ID), {'phase': 'waiting', 'active': False})
            self.assertEqual(progress.snapshot(1, 'b'*32), {'phase': 'waiting', 'active': False})
            clock.return_value = 20
            self.assertEqual(progress.snapshot(1, ID)['idle_seconds'], 8)

    def run_gateway(self, frames, *, idle=.35, total=2):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def do_POST(self):
                self.rfile.read(int(self.headers['Content-Length']))
                self.send_response(200)
                self.send_header('Content-Type', 'text/event-stream')
                self.end_headers()
                try:
                    for delay, data in frames:
                        time.sleep(delay)
                        self.wfile.write(data); self.wfile.flush()
                except OSError:
                    pass  # Expected on watchdog expiry.
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            env = {'NEON_EXPLAIN_AGENT_KEY': 'x'*48, 'NEON_EXPLAIN_AGENT_HOST': '127.0.0.1',
                   'NEON_EXPLAIN_AGENT_PORT': str(server.server_port), 'NEON_EXPLAIN_AGENT_MODEL': 'test-agent',
                   'NEON_EXPLAIN_AGENT_REPLY_MODE': 'commands'}
            with patch.dict(os.environ, env, clear=True), patch.object(chat, 'IDLE_TIMEOUT', idle), patch.object(chat, 'TOTAL_TIMEOUT', total):
                return chat.reply(PAYLOAD, owner=1, request_id=ID)
        finally:
            server.shutdown(); server.server_close()
            self.assertFalse(progress.snapshot(1, ID)['active'])
            self.assertTrue(chat.BUSY.acquire(False)); chat.BUSY.release()

    def test_real_http_progress_outlives_initial_deadline(self):
        frames = [(0, tool('1', 'running')), (.12, tool('1', 'completed')),
                  (.12, tool('2', 'running')), (.12, tool('2', 'completed')),
                  (.12, chunk({'reasoning_content': 'working'})), (.12, chunk({'content': 'TURN_COMPLETE'}) + DONE)]
        self.assertEqual(self.run_gateway(frames)['outcome'], 'unverified')

    def test_real_http_heartbeat_and_duplicate_do_not_renew(self):
        frames = [(0, tool('1', 'completed'))] + [(.08, b': heartbeat\n\n' + tool('1', 'completed') +
                   event('hermes.status', {'text': 'working'})) for _ in range(10)] + [(0, DONE)]
        with self.assertLogs(chat.LOG, level='WARNING') as logs, self.assertRaises(chat.ChatError) as caught:
            self.run_gateway(frames)
        self.assertEqual(caught.exception.status, 504)
        self.assertIn('stopped reporting progress', str(caught.exception))
        self.assertIn('idle', logs.output[0])

    def test_real_http_continuous_progress_hits_total_budget(self):
        frames = [(.08, tool(str(i), 'completed')) for i in range(12)] + [(0, DONE)]
        with self.assertLogs(chat.LOG, level='WARNING') as logs, self.assertRaises(chat.ChatError) as caught:
            self.run_gateway(frames, total=.60)
        self.assertEqual(caught.exception.status, 504)
        self.assertIn('maximum request duration', str(caught.exception))
        self.assertIn('total', logs.output[0])

    def test_real_http_silent_gateway(self):
        with self.assertRaises(chat.ChatError) as caught:
            self.run_gateway([(.7, DONE)])
        self.assertEqual(caught.exception.status, 504)
        self.assertIn('stopped reporting progress', str(caught.exception))
