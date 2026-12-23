"""Offline session fixtures and a real read-only MCP listing."""
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import threading
import unittest
from unittest.mock import patch

from neon_explain.mcp_server import Server, Tools

SPEC = importlib.util.spec_from_file_location('agent_turn_check',
    Path(__file__).resolve().parents[1] / 'scripts/agent-turn-check.py')
check = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check)


class TurnCheckTests(unittest.TestCase):
    def test_one_turn_and_no_private_fields(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.executescript('''
            CREATE TABLE sessions(id TEXT,tool_names TEXT);
            CREATE TABLE system_prompts(hash TEXT,prompt TEXT);
            CREATE TABLE messages(id INTEGER PRIMARY KEY, session_id TEXT, role TEXT, content TEXT,
                                  tool_name TEXT, tool_calls TEXT);
            INSERT INTO sessions VALUES('hidden','digest');
        ''')
        turn = 'a'*32
        fn = 'mcp__neon_explain__get_display'
        calls = json.dumps([{'function':{'name':fn,'arguments':'private'}}])
        db.execute('INSERT INTO system_prompts VALUES(?,?)', ('digest',calls))
        for role, content, name, raw in (
            ('user',json.dumps({'chat_turn':turn, 'request':'private'}),None,None),
            ('assistant','private',None,calls), ('tool','private',fn,None),
            ('tool','private','private-tool',None), ('user','another request',None,None),
            ('tool','private','promote_to_english',None)):
            db.execute('INSERT INTO messages(session_id,role,content,tool_name,tool_calls) VALUES(?,?,?,?,?)',
                       ('hidden',role,content,name,raw))
        result = check.stored_turn(db,turn)
        self.assertEqual(result['calls'], ['get_display'])
        self.assertEqual(result['tool_responses'], ['get_display','other'])
        self.assertIs(result['session_listing']['promote_to_english'],False)
        self.assertTrue(result['session_listing']['get_display'])
        for secret in ('private','hidden',turn):
            self.assertNotIn(secret,json.dumps(result))
        self.assertEqual(check.stored_turn(db,'b'*32),{'history':'not_found'})

    def test_live_listing_and_read_only(self):
        for mode in ('full','read-only'):
            with self.subTest(mode=mode), Server(('127.0.0.1',0),Tools(None),'a'*48,[],mode) as server:
                server.allowed_hosts = {f'127.0.0.1:{server.server_port}'}
                worker = threading.Thread(target=server.serve_forever, daemon=True)
                worker.start()
                try:
                    with patch.dict(os.environ,NEON_EXPLAIN_MCP_TOKEN='a'*48):
                        listing = check.live(server.server_port)
                    self.assertTrue(listing['required']['get_display'])
                    self.assertEqual(listing['required']['promote_to_english'], mode=='full')
                finally:
                    server.shutdown()
                    worker.join()
