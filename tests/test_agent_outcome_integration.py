"""Real catalog transactions and MCP RPC behind a controlled HTTP gateway."""
from contextlib import contextmanager, closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch

from neon_explain import agent_outcome, catalog, chat
from neon_explain.catalog_schema import DOMAIN_SCHEMA
from neon_explain.catalog_service import LocalCatalog
from neon_explain.chat_diagnostics import ChatTrace
from neon_explain.mcp_server import Tools, rpc, tool_list


class TurnIntegrationTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'catalog.sqlite3'
        with closing(sqlite3.connect(self.path)) as c:
            c.executescript(DOMAIN_SCHEMA + '''
                CREATE TABLE users(id TEXT PRIMARY KEY, role TEXT, enabled INTEGER);
                INSERT INTO users VALUES('admin','admin',1);
                CREATE TABLE audit(id INTEGER PRIMARY KEY, actor TEXT, entity TEXT,
                    entity_id TEXT, action TEXT, before_json TEXT, after_json TEXT);
                CREATE INDEX audit_entity ON audit(entity,entity_id,id);
            ''')
        self.tools = Tools(LocalCatalog(self.transaction, self.mcp_audit))
        self.document = json.loads((Path(__file__).resolve().parents[1] / 'catalog/devops.json').read_text())
        self.document['id'] = 'outcome-test'

    @contextmanager
    def transaction(self, write=False):
        with closing(sqlite3.connect(self.path, timeout=5)) as connection:
            connection.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            try:
                yield connection
                connection.commit()
            except BaseException:
                connection.rollback()
                raise

    @staticmethod
    def audit(connection, actor, entity, ident, action, before, after):
        connection.execute('INSERT INTO audit(actor,entity,entity_id,action,before_json,after_json) VALUES(?,?,?,?,?,?)',
                           (actor, entity, ident, action, json.dumps(before), json.dumps(after)))

    def mcp_audit(self, connection, *args):
        self.audit(connection, agent_outcome.MCP_ACTOR, *args)

    def call(self, name, arguments):
        status, reply = rpc({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                             'params': {'name': name, 'arguments': arguments}}, self.tools)
        self.assertEqual(status, 200)
        return reply['result']

    def journal(self):
        return agent_outcome.TurnJournal(self.transaction, self.audit, 'admin', None)

    def run_gateway(self, execute, *, stream=True, mode='commands'):
        journal = self.journal()
        trace = ChatTrace()
        errors = []
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_): pass
            def do_POST(self):
                try:
                    request = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                    turn = json.loads(request['messages'][-1]['content'])['chat_turn']
                    marker = execute(turn)
                    if stream:
                        def chunk(delta, finish=None):
                            return b'data: ' + json.dumps({'choices': [{'delta': delta, 'finish_reason': finish}]}).encode() + b'\n\n'
                        body = chunk({'content': marker[:4]}) + chunk({'content': marker[4:]}) + chunk({}, 'stop') + b'data: [DONE]\n\n'
                    else:
                        body = json.dumps({'choices': [{'message': {'content': marker}, 'finish_reason': 'stop'}]}).encode()
                    self.send_response(200)
                    self.send_header('Content-Type', 'text/event-stream' if stream else 'application/json')
                    self.send_header('Content-Length', str(len(body)))
                    self.end_headers(); self.wfile.write(body)
                except Exception as exc:
                    errors.append(exc)
                    self.send_response(500); self.end_headers()
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        env = {'NEON_EXPLAIN_AGENT_KEY': 'k'*48, 'NEON_EXPLAIN_AGENT_HOST': '127.0.0.1',
               'NEON_EXPLAIN_AGENT_PORT': str(server.server_port), 'NEON_EXPLAIN_AGENT_MODEL': 'agent',
               'NEON_EXPLAIN_AGENT_REPLY_MODE': mode}
        try:
            with patch.dict(os.environ, env, clear=True):
                result = chat.reply({'messages': [{'role': 'user', 'content': 'Test command'}]},
                                    owner='admin', request_id='a'*32 if stream else None,
                                    trace=trace, journal=journal)
        finally:
            server.shutdown(); server.server_close()
            if errors:
                raise errors[0]
        self.assertFalse(journal.active)
        return result, trace.summary().get('task_result'), journal.id

    def test_false_completion_and_unavailable_tools(self):
        for marker, expected in (('TURN_COMPLETE', 'unverified'), ('TOOLS_UNAVAILABLE', 'tools_unavailable')):
            for stream in (True, False):
                with self.subTest(marker=marker, stream=stream):
                    result, proof, _ = self.run_gateway(lambda _: marker, stream=stream)
                    self.assertEqual(result['outcome'], expected)
                    self.assertFalse(proof['probe']); self.assertEqual(proof['mutation_count'], 0)

    def test_failed_command_reports_probe_evidence_even_with_empty_display(self):
        def fail(turn):
            probe = self.call('get_display', {'chat_turn': turn})
            self.assertIsNone(json.loads(probe['content'][0]['text'])['id'])
            return 'TURN_FAILED'
        result, proof, _ = self.run_gateway(fail)
        self.assertTrue(proof['probe'])
        self.assertFalse(proof['first_probe_present'])
        self.assertNotIn('save_rejections', proof)
        self.assertEqual(result['outcome'], 'failed')
        self.assertIn('display was empty', result['reply'])
        result, proof, _ = self.run_gateway(lambda _: 'TURN_FAILED')
        self.assertFalse(proof['probe'])
        self.assertIn('not confirmed', result['reply'])

    def test_source_language_rejection_is_correlated_and_does_not_mutate(self):
        legacy = dict(self.document, language='ru')
        with self.transaction(write=True) as c:
            catalog.save(c, legacy, None, lambda *args: None)
            catalog.show(c, legacy['id'], 1, lambda *args: None)

        def fail(turn):
            self.assertFalse(self.call('get_display', {'chat_turn': turn})['isError'])
            for _ in range(2):
                rejected = self.call('save_explanation', {'document': self.document,
                                     'expected_revision': 1, 'chat_turn': turn})
                self.assertTrue(rejected['isError'])
                self.assertIn('cannot change canonical', rejected['content'][0]['text'])
            return 'TURN_FAILED'

        result, proof, closed = self.run_gateway(fail)
        self.assertTrue(proof['first_probe_present'])
        self.assertEqual(proof['save_rejections'], ['canonical_language_change_blocked'])
        self.assertEqual(proof['mutation_count'], 0)
        self.assertIn('English canonical version', result['reply'])
        self.assertNotIn(legacy['id'], json.dumps(proof))
        self.assertNotIn(legacy['title'], json.dumps(proof))
        self.assertEqual(self.tools.get_explanation(legacy['id'])['document'], legacy)
        self.assertEqual(self.tools.get_display()['revision'], 1)
        self.assertTrue(self.call('save_explanation', {'document': self.document,
                        'expected_revision': 1, 'chat_turn': closed})['isError'])
        with self.transaction() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM audit WHERE entity_id=? "
                                       "AND action='canonical_language_change_blocked'", (closed,)).fetchone()[0], 1)
            self.assertEqual(agent_outcome.evidence(c, closed)['save_rejections'], proof['save_rejections'])

    def test_other_rejections_do_not_imply_language_migration(self):
        def fail(turn):
            for doc, rev in (({}, None), (self.document, 1)):
                self.assertTrue(self.call('save_explanation', {'document': doc,
                                'expected_revision': rev, 'chat_turn': turn})['isError'])
            return 'TURN_FAILED'
        result, proof, _ = self.run_gateway(fail)
        self.assertCountEqual(proof['save_rejections'], ['save_conflict', 'save_validation_failed'])
        self.assertNotIn('English canonical version', result['reply'])
        self.assertNotIn('first_probe_present', proof)

    def test_rejected_attempt_does_not_override_a_successful_retry(self):
        def retry(turn):
            self.call('get_display', {'chat_turn': turn})
            for revision, rejected in ((1, True), (None, False)):
                result = self.call('save_explanation', {'document': self.document,
                                   'expected_revision': revision, 'chat_turn': turn})
                self.assertEqual(result['isError'], rejected)
            return 'TURN_COMPLETE'
        result, proof, _ = self.run_gateway(retry)
        self.assertEqual(result['outcome'], 'changes_recorded')
        self.assertEqual(proof['mutation_count'], 1)
        self.assertEqual(proof['save_rejections'], ['save_conflict'])

    def test_committed_changes_and_noop(self):
        specs = {tool['name']: tool['inputSchema'] for tool in tool_list()}
        self.assertIn('chat_turn', specs['get_display']['properties'])
        self.assertNotIn('chat_turn', specs['save_explanation']['required'])
        self.assertNotIn('chat_turn', specs['get_schema']['properties'])
        def create(turn):
            self.assertFalse(self.call('get_display', {'chat_turn': turn})['isError'])
            self.assertFalse(self.call('save_explanation', {'chat_turn': turn, 'document': self.document, 'expected_revision': None})['isError'])
            self.assertFalse(self.call('show_explanation', {'chat_turn': turn, 'id': 'outcome-test', 'expected_revision': 1})['isError'])
            self.assertFalse(self.call('get_display', {'chat_turn': turn})['isError'])
            return 'TURN_COMPLETE'
        result, proof, closed = self.run_gateway(create)
        self.assertEqual(result['outcome'], 'changes_recorded')
        self.assertFalse(proof['first_probe_present'])  # Later selection must not replace it.
        self.assertTrue(proof['probe']); self.assertEqual(proof['mutation_count'], 2)
        self.assertEqual(self.tools.get_display()['id'], 'outcome-test')
        self.assertTrue(self.call('clear_display', {'chat_turn': closed})['isError'])
        self.assertIsNone(agent_outcome.TURN_ID.get())
        def noop(turn):
            self.assertFalse(self.call('get_display', {'chat_turn': turn})['isError'])
            self.assertFalse(self.call('show_explanation', {'chat_turn': turn, 'id': 'outcome-test', 'expected_revision': 1})['isError'])
            return 'NO_CHANGES'
        result, proof, _ = self.run_gateway(noop, stream=False)
        self.assertEqual(result['outcome'], 'no_changes')
        self.assertEqual(proof['mutation_count'], 0)

    def test_untagged_mutations_are_excluded(self):
        def unrelated(turn):
            self.assertFalse(self.call('get_display', {'chat_turn': turn})['isError'])
            self.assertFalse(self.call('save_explanation', {'document': self.document, 'expected_revision': None})['isError'])
            return 'TURN_COMPLETE'
        result, proof, _ = self.run_gateway(unrelated)
        self.assertEqual(result['outcome'], 'unverified')
        self.assertTrue(proof['probe']); self.assertEqual(proof['mutation_count'], 0)
        self.assertEqual(self.tools.get_explanation('outcome-test')['revision'], 1)

    def test_dialogue_archive_search_has_authenticated_turn_and_closes_cleanly(self):
        self.tools.save_explanation(self.document,None)
        self.tools.archive_explanation('outcome-test',1)
        def discover(turn):
            result=self.call('search_archived_explanations',{'chat_turn':turn})
            self.assertFalse(result['isError'])
            self.assertEqual(json.loads(result['content'][0]['text'])[0]['id'],'outcome-test')
            return 'Archived explanation found.'
        for stream in (True,False):
            result,proof,closed=self.run_gateway(discover,stream=stream,mode='dialogue')
            self.assertEqual(result['reply'],'Archived explanation found.')
            self.assertIsNone(proof)
            self.assertTrue(self.call('search_archived_explanations',{'chat_turn':closed})['isError'])
