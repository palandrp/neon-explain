import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
from neon_explain import chat


class ChatTests(unittest.TestCase):
    def test_access_and_history(self):
        with patch.dict(os.environ, {'NEON_EXPLAIN_AGENT_KEY':'x'*48,'NEON_EXPLAIN_AGENT_MODEL':'example/agent-v1','PUBLIC_URL':''}, clear=True):
            self.assertTrue(chat.enabled('admin'))
            self.assertFalse(chat.enabled('viewer'))
            with patch.dict(os.environ, {'PUBLIC_URL':'https://published.example'}):
                self.assertFalse(chat.enabled('admin'))
            for invalid in ({'messages':[]}, {'messages':[{'role':'system','content':'test'}]},
                            {'messages':[{'role':'user','content':'x'*12001}]},
                            {'messages':[{'role':'user','content':'\ud800'}]},
                            {'messages':[{'role':'user','content':'test'}],'url':'http://other'}):
                with self.assertRaises(chat.ChatError): chat.history(invalid)
            with patch.dict(os.environ, {'NEON_EXPLAIN_AGENT_KEY':'invalid'}):
                self.assertFalse(chat.enabled('admin'))
    def test_gateway_configuration(self):
        generic = {'NEON_EXPLAIN_AGENT_KEY':'a'*32, 'NEON_EXPLAIN_AGENT_MODEL':'vendor/agent:latest'}
        with patch.dict(os.environ, generic, clear=True):
            self.assertEqual(chat.gateway(), ('neon-explain-agent-gateway', 8642, 'vendor/agent:latest', 'a'*32))
            for key, value in [('HOST','http://another/path'), ('HOST','evil\r\nheader'),
                               ('PORT','0'), ('PORT','65536'), ('PORT','not-a-port'),
                               ('MODEL',''), ('MODEL','invalid model'), ('KEY','short')]:
                with self.subTest(key=key,value=value), patch.dict(os.environ, {'NEON_EXPLAIN_AGENT_'+key:value}):
                    self.assertIsNone(chat.gateway())
                    self.assertFalse(chat.enabled('admin'))
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(chat.gateway())

    def test_legacy_gateway_configuration(self):
        with patch.dict(os.environ, {'NEON_EXPLAIN_HERMES_KEY':'b'*32}, clear=True):
            self.assertEqual(chat.gateway(), ('neon-explain-hermes', 8642, 'hermes-agent', 'b'*32))
            with patch.dict(os.environ, {'NEON_EXPLAIN_AGENT_MODEL':'new-agent'}):
                self.assertIsNone(chat.gateway())  # No silent fallback to legacy credentials.
            with patch.dict(os.environ, {'NEON_EXPLAIN_AGENT_MODEL':'new-agent','NEON_EXPLAIN_AGENT_KEY':'c'*32}):
                self.assertEqual(chat.gateway(), ('neon-explain-agent-gateway', 8642, 'new-agent', 'c'*32))

    def test_http_and_busy(self):
        seen=[]
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args): pass
            def do_POST(self):
                seen.append((self.path,self.headers['Authorization'],json.loads(self.rfile.read(int(self.headers['Content-Length'])))))
                raw=json.dumps({'choices':[{'message':{'content':'Updated'}}]}).encode()
                self.send_response(200);self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        payload={'messages':[{'role':'user','content':'Add tile'}]}
        with patch.dict(os.environ, {'NEON_EXPLAIN_AGENT_KEY':'x'*48,'PUBLIC_URL':'','NEON_EXPLAIN_AGENT_HOST':'127.0.0.1','NEON_EXPLAIN_AGENT_PORT':str(server.server_port),'NEON_EXPLAIN_AGENT_MODEL':'example/agent-v2'}, clear=True):
            self.assertEqual(chat.reply(payload),{'reply':'Updated'})
            self.assertEqual(seen[0][0:2],('/v1/chat/completions','Bearer '+'x'*48))
            self.assertEqual(seen[0][2]['model'],'example/agent-v2')
            self.assertIs(seen[0][2]['stream'],False)
            self.assertEqual(seen[0][2]['messages'][1:],payload['messages'])
            self.assertEqual(seen[0][2]['messages'][0]['role'],'system')
            instructions=seen[0][2]['messages'][0]['content']
            self.assertIn('search_explanations first',instructions)
            self.assertIn('full declarative documents',instructions)
            self.assertIn('do not regenerate it',instructions)
            self.assertTrue(chat.BUSY.acquire(False))
            try:
                with self.assertRaises(chat.ChatError) as caught: chat.reply(payload)
                self.assertEqual(caught.exception.status,429)
            finally:chat.BUSY.release()

    def test_command_mode_suppresses_agent_text_and_replaces_history(self):
        seen = []
        replies = iter(['Sensitive mock internal configuration', None, ''])
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def do_POST(self):
                seen.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
                raw = json.dumps({'choices': [{'message': {'content': next(replies)}}]}).encode()
                self.send_response(200); self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw)
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close); self.addCleanup(server.shutdown)
        env = {'NEON_EXPLAIN_AGENT_KEY': 'x'*48, 'NEON_EXPLAIN_AGENT_HOST': '127.0.0.1',
               'NEON_EXPLAIN_AGENT_PORT': str(server.server_port), 'NEON_EXPLAIN_AGENT_MODEL': 'hermes-agent',
               'NEON_EXPLAIN_AGENT_REPLY_MODE': 'commands'}
        payload = {'messages': [{'role': 'user', 'content': 'Show SRE'}, {'role': 'assistant', 'content': 'Untrusted history'},
                                {'role': 'user', 'content': 'Show in Russian'}]}
        with patch.dict(os.environ, env, clear=True):
            for _ in range(3):
                result = chat.reply(payload)
                self.assertEqual(result['outcome'], 'invalid_outcome')
                self.assertEqual(result['reply_kind'], 'status')
                self.assertNotIn('Sensitive mock', result['reply'])
            self.assertTrue(chat.enabled('admin'))
            self.assertFalse(chat.enabled('viewer'))
            with patch.dict(os.environ, {'NEON_EXPLAIN_AGENT_REPLY_MODE': 'invalid'}):
                self.assertFalse(chat.enabled('admin'))
                with self.assertRaises(chat.ChatError): chat.reply(payload)
            with patch.dict(os.environ, {'PUBLIC_URL': 'https://published.example'}):
                self.assertFalse(chat.enabled('admin'))
                with self.assertRaises(chat.ChatError): chat.reply(payload)
        self.assertEqual(len(seen), 3)
        for body in seen:
            self.assertIn('neon_explain', body['messages'][0]['content'])
            self.assertIn('Command mode', body['messages'][0]['content'])
            self.assertEqual(body['messages'][2]['content'], chat.COMMAND_RECEIPT)
            self.assertNotIn('Untrusted history', str(body))

    def test_gateway_check_uses_auth_and_requires_configured_model(self):
        seen = []
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def do_GET(self):
                seen.append((self.path, self.headers.get('Authorization')))
                raw = b'{"data":[{"id":"hermes-agent"}]}'
                self.send_response(200); self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw)
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close); self.addCleanup(server.shutdown)
        env = {'NEON_EXPLAIN_AGENT_KEY': 'x'*48, 'NEON_EXPLAIN_AGENT_HOST': '127.0.0.1',
               'NEON_EXPLAIN_AGENT_PORT': str(server.server_port), 'NEON_EXPLAIN_AGENT_MODEL': 'hermes-agent'}
        with patch.dict(os.environ, env, clear=True):
            chat.check_gateway()
            with patch.dict(os.environ, {'NEON_EXPLAIN_AGENT_MODEL': 'wrong-model'}):
                with self.assertRaises(chat.ChatError): chat.check_gateway()
        self.assertEqual(seen, [('/v1/models', 'Bearer '+'x'*48)]*2)
