import json
import sqlite3
import unittest
from contextlib import contextmanager
from unittest.mock import patch

from neon_explain import agent_outcome as turn


class OutcomeTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.execute('CREATE TABLE audit(id INTEGER PRIMARY KEY, actor TEXT, entity TEXT, entity_id TEXT, action TEXT, after_json TEXT)')
        self.db.execute('CREATE TABLE changes(id INTEGER PRIMARY KEY)')
        self.journal = turn.TurnJournal(self.transaction, self.audit, 'admin', 'a'*32)

    @contextmanager
    def transaction(self, write=False):
        with self.db:
            yield self.db

    def audit(self, connection, actor, entity, ident, action, before, after):
        connection.execute('INSERT INTO audit(actor,entity,entity_id,action,after_json) VALUES(?,?,?,?,?)',
                           (actor, entity, ident, action, json.dumps(after) if after else None))

    def mcp_audit(self, connection, *args):
        self.audit(connection, turn.MCP_ACTOR, *args)

    def test_open_probe_commit_close_and_replay(self):
        self.journal.open()
        with self.transaction(write=True) as c:
            turn.record_probe(c, self.mcp_audit, self.journal.id)
            turn.record_probe(c, self.mcp_audit, self.journal.id)
            c.execute('INSERT INTO changes DEFAULT VALUES')
            turn.record_mutation(c, self.mcp_audit, self.journal.id, 'explanations', 'sheet', 'update', {'revision': 2, 'title': 'private'})
        proof = self.journal.finish()
        self.assertEqual(proof, {'probe': True, 'mutation_count': 1})
        self.assertEqual(turn.outcome('TURN_COMPLETE', proof)[0]['outcome'], 'changes_recorded')
        with self.assertRaises(turn.Conflict), self.transaction(write=True) as c:
            turn.record_probe(c, self.mcp_audit, self.journal.id)
        with self.assertRaises(turn.Conflict):
            self.journal.open()
        self.assertNotIn('private', str(self.db.execute('SELECT after_json FROM audit').fetchall()))

    def test_rollback_and_other_turn(self):
        self.journal.open()
        with self.assertRaises(RuntimeError), self.transaction(write=True) as c:
            c.execute('INSERT INTO changes DEFAULT VALUES')
            turn.record_mutation(c, self.mcp_audit, self.journal.id, 'explanations', 'sheet', 'update', {'revision': 2})
            raise RuntimeError('rollback')
        self.assertEqual(self.db.execute('SELECT count(*) FROM changes').fetchone()[0], 0)
        with self.transaction(write=True) as c:
            self.mcp_audit(c, 'agent_turn', 'b'*32, 'mutation', None, None)
            self.audit(c, 'another-actor', 'agent_turn', self.journal.id, 'mutation', None, None)
        self.assertEqual(self.journal.finish(), {'probe': False, 'mutation_count': 0})

    def test_expired_lease(self):
        with patch.object(turn.time, 'time', return_value=1000):
            self.journal.open()
        with patch.object(turn.time, 'time', return_value=1000+turn.LEASE_SECONDS), self.assertRaises(turn.Conflict):
            turn.require_active(self.db, self.journal.id)

    def test_outcome_matrix_and_privacy(self):
        for reported, probe, count, expected in (
            ('TURN_COMPLETE', False, 0, 'unverified'),
            ('TURN_COMPLETE', True, 0, 'unverified'),
            ('TURN_COMPLETE', True, 1, 'changes_recorded'),
            ('TURN_COMPLETE', False, 1, 'partial'),
            ('TURN_FAILED', True, 1, 'partial'),
            ('TURN_FAILED', False, 0, 'failed'),
            ('TOOLS_UNAVAILABLE', False, 0, 'tools_unavailable'),
            ('NO_CHANGES', True, 0, 'no_changes'),
            ('NO_CHANGES', False, 0, 'unverified'),
            ('CLARIFICATION_REQUIRED', False, 0, 'clarification_required'),
            (None, False, 0, 'invalid_outcome'),
            (None, True, 1, 'partial'),
        ):
            with self.subTest(reported=reported, probe=probe, count=count):
                reply, summary = turn.outcome(reported, {'probe': probe, 'mutation_count': count})
                self.assertEqual(reply['outcome'], expected)
                self.assertEqual(summary['status'], expected)
        self.assertIsNone(turn.marker('TURN_COMPLETE secret'))
        self.assertIsNone(turn.marker('secret'*100))
        self.assertEqual(turn.marker('  TURN_COMPLETE\n'), 'TURN_COMPLETE')
