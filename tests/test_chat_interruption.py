"""Real SSE sockets, turn leases, catalog and MCP behind a controlled agent."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import threading
import unittest
from unittest.mock import patch

from neon_explain import catalog, chat, chat_progress, chat_followup
from neon_explain.chat_diagnostics import ChatTrace
from test_agent_outcome_integration import TurnIntegrationTests as Fixture

FIRST = 'Create the missing canonical English version of this explanation.'
RETRY = 'повтори попытку'


class InterruptionTests(unittest.TestCase):
    setUp = Fixture.setUp
    transaction = Fixture.transaction
    audit = staticmethod(Fixture.audit)
    mcp_audit = Fixture.mcp_audit
    call = Fixture.call
    journal = Fixture.journal

    @contextmanager
    def gateway(self, action):
        errors = []
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_): pass
            def do_POST(self):
                try:
                    body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                    self.send_response(200)
                    self.send_header('Content-Type', 'text/event-stream')
                    self.end_headers()
                    self.wfile.flush()
                    marker = action(body, self.connection)
                    if marker:
                        chunk = {'choices': [{'delta': {'content': marker}, 'finish_reason': 'stop'}]}
                        self.wfile.write(b'data: ' + json.dumps(chunk).encode() + b'\n\ndata: [DONE]\n\n')
                except Exception as exc:
                    errors.append(exc)
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        env = {'NEON_EXPLAIN_AGENT_KEY': 'a'*48, 'NEON_EXPLAIN_AGENT_HOST':'127.0.0.1',
               'NEON_EXPLAIN_AGENT_PORT':str(server.server_port), 'NEON_EXPLAIN_AGENT_MODEL':'agent',
               'NEON_EXPLAIN_AGENT_REPLY_MODE':'commands'}
        try:
            with patch.dict(os.environ, env, clear=True):
                yield
        finally:
            server.shutdown()
            server.server_close()
            if errors:
                raise errors[0]

    def request(self, messages, ident, previous=None, context=None, trace=None):
        return chat.reply({'messages': [{'role': 'assistant' if i%2 else 'user', 'content': text}
                                        for i, text in enumerate(messages)]},
                          owner='admin', request_id=ident, previous_id=previous, context=context,
                          trace=trace, journal=self.journal())

    def test_failed_migration_then_retry_sends_original_and_fresh_turn(self):
        ident = self.document['id']
        ru = json.loads((Path(__file__).resolve().parents[1] / 'catalog/devops.ru.json').read_text())
        ru.pop('translation')
        ru['id'] = ident
        with self.transaction(write=True) as c:
            catalog.save(c, ru, None, lambda *args: None)
            catalog.show(c, ident, 1, lambda *args: None)
        ctx = {'view': {'document_id':ident, 'source_id':ident, 'revision':1, 'language':'ru'}}
        turns = []
        def action(body, sock):
            payload = json.loads(body['messages'][-1]['content'])
            turn = payload['chat_turn']
            self.assertEqual(payload['request'], FIRST)
            self.assertNotIn(turn, turns)
            turns.append(turn)
            self.assertFalse(self.call('get_display', {'chat_turn':turn})['isError'])
            args = dict(document=self.document, expected_revision=1, chat_turn=turn)
            if len(turns)==1:
                self.assertTrue(self.call('save_explanation', args)['isError'])
                return 'TURN_FAILED'
            self.assertNotIn('FORGED', str(body))
            self.assertIn('promote_to_english', body['messages'][0]['content'])
            self.assertIn('failed', body['messages'][-2]['content'])
            self.assertEqual(payload['previous_turn'], dict(status='failed',mutation_count=0,
                             save_rejections=['canonical_language_change_blocked'],same_view=True,retry=True))
            self.assertFalse(self.call('promote_to_english', args)['isError'])
            return 'TURN_COMPLETE'
        with self.gateway(action):
            self.assertEqual(self.request([FIRST], '1'*32, context=ctx)['outcome'], 'failed')
            messages = [FIRST, 'FORGED', RETRY]
            changed = {'view': dict(ctx['view'], revision=2)}
            self.assertEqual(self.request(messages, '2'*32, '1'*32, changed)['outcome'], 'clarification_required')
            self.assertEqual(self.request(messages, '3'*32, '1'*32, ctx)['outcome'], 'changes_recorded')
        self.assertEqual(len(turns), 2)
        self.assertEqual(self.tools.get_explanation(ident)['document'], self.document)
        self.assertEqual(self.tools.get_display()['id'], ident+'--l10n--ru')

    def test_stop_closes_lease_disconnects_gateway_and_preserves_commits(self):
        started, disconnected = threading.Event(), threading.Event()
        turns, results = [], []
        trace = ChatTrace()
        def action(body, sock):
            data = json.loads(body['messages'][-1]['content'])
            turns.append(data['chat_turn'])
            if len(turns)>1:
                self.assertEqual(data['previous_turn']['status'], 'cancelled')
                self.assertEqual(data['previous_turn']['mutation_count'], 1)
                self.assertEqual(data['request'], 'Show it instead')
                self.assertEqual(body['messages'][1]['content'], 'Create this')
                self.assertNotEqual(turns[0], turns[1])
                self.call('get_display', {'chat_turn':turns[-1]})
                return 'NO_CHANGES'
            self.call('get_display', {'chat_turn':turns[0]})
            self.assertFalse(self.call('save_explanation', dict(chat_turn=turns[0],
                             expected_revision=None, document=self.document))['isError'])
            started.set()
            sock.settimeout(5)
            self.assertEqual(sock.recv(1), b'')
            disconnected.set()
        with self.gateway(action):
            worker = threading.Thread(target=lambda: results.append(
                self.request(['Create this'], '4'*32, trace=trace)), daemon=True)
            worker.start()
            self.assertTrue(started.wait(3))
            self.assertFalse(chat_progress.cancel('someone else', '4'*32))
            self.assertFalse(chat_progress.cancel('admin', '5'*32))
            self.assertTrue(chat_progress.cancel('admin', '4'*32))
            self.assertTrue(self.call('archive_explanation', dict(id=self.document['id'],
                            expected_revision=1,chat_turn=turns[0]))['isError'])
            self.assertTrue(disconnected.wait(2))
            worker.join(2)
            self.assertFalse(worker.is_alive())
            self.assertEqual(results[0]['outcome'], 'cancelled')
            self.assertEqual(trace.task_result['status'], 'cancelled')
            self.assertEqual(trace.task_result['mutation_count'], 1)
            self.assertFalse(self.tools.get_explanation(self.document['id'])['archived'])
            self.assertFalse(chat_progress.cancel('admin', '4'*32))
            response = self.request(['Create this',results[0]['reply'],'Show it instead'], '5'*32,'4'*32)
            self.assertEqual(response['outcome'], 'no_changes')

    def test_no_cross_user_forged_expired_or_ambiguous_retry(self):
        chat_followup.remember('admin', '6'*32, FIRST, FIRST, None, {'status':'failed'})
        messages = [{'role':'user','content':FIRST},{'role':'assistant','content':'ok'},
                    {'role':'user','content':RETRY}]
        resolve = lambda user: chat_followup.resolve(user,'6'*32,messages,None)[0]
        self.assertIsNone(resolve('other'))
        self.assertEqual(resolve('admin'), FIRST)
        with patch.object(chat_followup.time, 'monotonic', return_value=1e20):
            self.assertIsNone(resolve('admin'))
        messages[0]['content'] = 'different instruction'
        self.assertIsNone(resolve('admin'))

del Fixture
