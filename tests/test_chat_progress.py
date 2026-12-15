"""SSE progress is request-scoped and never exposes gateway payloads."""
import io
import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
from neon_explain import chat, chat_progress as progress

ID = 'a' * 32
SECRET = 'private reasoning or tool argument'


def event(name, value):
    return b'event: ' + name.encode() + b'\ndata: ' + json.dumps(value).encode() + b'\n\n'


def chunk(delta=None, finish=None):
    return event('message', {'choices': [{'delta': delta or {}, 'finish_reason': finish}]})


DONE = b'data: [DONE]\n\n'


class Deadline:
    def check(self): pass


class ProgressTests(unittest.TestCase):
    def test_lifecycle_and_scope(self):
        progress.begin(1, ID)
        self.addCleanup(progress.end, 1, ID)
        self.assertEqual(progress.get(1, ID), 'waiting')
        progress.update(1, ID, 'tools')
        self.assertEqual(progress.get(1, ID), 'tools')
        self.assertEqual(progress.get(2, ID), 'waiting')
        self.assertEqual(progress.get(1, 'b' * 32), 'waiting')
        progress.update(2, ID, 'thinking')
        self.assertEqual(progress.get(1, ID), 'tools')
        progress.end(1, ID)
        self.assertEqual(progress.get(1, ID), 'waiting')
        self.assertFalse(progress.valid_id(SECRET))

    def test_stream_modes_and_parallel_tools(self):
        frames = (b': keepalive\n\n' + chunk({'reasoning_content': SECRET}) +
            event('hermes.tool.progress', {'status': 'running', 'toolCallId': '1', 'label': SECRET}) +
            event('hermes.tool.progress', {'status': 'running', 'toolCallId': '2', 'tool': SECRET}) +
            event('hermes.tool.progress', {'status': 'completed', 'toolCallId': '1'}) +
            event('hermes.tool.progress', {'status': 'completed', 'toolCallId': '2'}) +
            event('hermes.status', {'text': SECRET}) + chunk({'content': 'Hello'}) + chunk(finish='stop') + DONE)
        for mode, expected in [('commands', None), ('dialogue', 'Hello')]:
            phases = []
            self.assertEqual(progress.completion(io.BytesIO(frames), Deadline(), mode, phases.append), expected)
            self.assertEqual(phases, ['thinking', 'tools', 'tools', 'tools', 'working', 'working', 'working'])
            self.assertNotIn(SECRET, str(phases))

    def test_incomplete_and_bounded_stream(self):
        for frames in [DONE, chunk({'content': SECRET}), chunk(finish='length') + DONE,
                       chunk(finish='error') + DONE, b'data: ' + b'x' * progress.MAX_FRAME + b'\n\n']:
            with self.subTest(size=len(frames)), self.assertRaises(ValueError):
                progress.completion(io.BytesIO(frames), Deadline(), 'commands', lambda phase: None)

    def test_http_stream_progress_and_completion(self):
        started, release = threading.Event(), threading.Event()
        seen = []
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def do_POST(self):
                seen.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
                self.send_response(200); self.send_header('Content-Type', 'text/event-stream'); self.end_headers()
                self.wfile.write(event('hermes.tool.progress', {'status': 'running', 'toolCallId': '1', 'label': SECRET}))
                self.wfile.flush(); started.set(); release.wait(3)
                self.wfile.write(chunk({'content': SECRET}) + chunk(finish='stop') + DONE)
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close); self.addCleanup(server.shutdown); self.addCleanup(release.set)
        env = {'NEON_EXPLAIN_AGENT_KEY': 'x'*48, 'NEON_EXPLAIN_AGENT_HOST': '127.0.0.1',
               'NEON_EXPLAIN_AGENT_PORT': str(server.server_port), 'NEON_EXPLAIN_AGENT_MODEL': 'hermes-agent',
               'NEON_EXPLAIN_AGENT_REPLY_MODE': 'commands'}
        payload = {'messages': [{'role': 'user', 'content': 'Show SRE'}]}
        result = []
        def run():
            try: result.append(chat.reply(payload, owner=1, request_id=ID))
            except Exception as exc: result.append(exc)
        with patch.dict(os.environ, env, clear=True):
            worker = threading.Thread(target=run, daemon=True); worker.start()
            try:
                self.assertTrue(started.wait(2))
                import time
                end = time.monotonic() + 2
                while progress.get(1, ID) != 'tools' and time.monotonic() < end: time.sleep(.01)
                self.assertEqual(progress.get(1, ID), 'tools')
                self.assertEqual(progress.get(2, ID), 'waiting')
                with self.assertRaises(chat.ChatError) as caught: chat.reply(payload, owner=2, request_id='b'*32)
                self.assertEqual(caught.exception.status, 429)
            finally:
                release.set(); worker.join(5)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]['outcome'], 'invalid_outcome')
        self.assertNotIn(SECRET, str(result))
        self.assertTrue(seen[0]['stream'])
        self.assertEqual(progress.get(1, ID), 'waiting')
        self.assertTrue(chat.BUSY.acquire(False)); chat.BUSY.release()
