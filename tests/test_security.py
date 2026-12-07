import io
import json
import os
import socket
import threading
import time
import unittest
from email.message import Message
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from neon_explain import chat
from neon_explain.http_input import BodyError, SocketDeadline, read_json_body
from neon_explain.json_codec import decode, MAX_DEPTH, MAX_NODES
from neon_explain.mcp_server import Server, Tools, TOOL_SPECS, permitted_tools
from neon_explain.visual_assets.build import sanitize
from neon_explain.visual_assets.local import LocalRegistry, MANIFEST
from neon_explain.visual_assets.import_lucide import merge


class SecurityTests(unittest.TestCase):
    def test_json_limits(self):
        self.assertEqual(decode(b'{"v":-9223372036854775808,"f":1e100}'), {'v':-2**63,'f':1e100})
        for raw in (b'{"a":1,"a":2}', b'{"x":1e999}', b'NaN', b'9223372036854775808',
                    b'-9223372036854775809', b'"\\ud800"', b'{"\\udfff":1}', b'"\xff"',
                    b'['*(MAX_DEPTH+1)+b'0'+b']'*(MAX_DEPTH+1),
                    b'['+b'0,'*MAX_NODES+b'0]'):
            with self.subTest(raw=raw[:40]), self.assertRaises(ValueError): decode(raw)

    def test_body_framing(self):
        def headers(*pairs):
            result=Message()
            for name,value in pairs: result[name]=value
            return result
        valid=(('Content-Type','application/json'),('Content-Length','2'))
        self.assertEqual(read_json_body(headers(*valid),io.BytesIO(b'{}'),64),{})
        for extra,status in [(('Content-Length','2'),400),(('Transfer-Encoding',''),400),
                             (('Content-Encoding','gzip'),400),(('Content-Type','application/json'),415)]:
            with self.assertRaises(BodyError) as caught: read_json_body(headers(*valid,extra),io.BytesIO(b'{}'),64)
            self.assertEqual(caught.exception.status,status)
        with self.assertRaises(BodyError): read_json_body(headers(*valid),io.BytesIO(b'{'),64)
        with self.assertRaises(BodyError) as caught: read_json_body(headers(*valid),io.BytesIO(b'{}'),1)
        self.assertEqual(caught.exception.status,413)

    def test_socket_deadline(self):
        left,right=socket.socketpair()
        with left,right:
            left.settimeout(2)
            deadline=SocketDeadline(left,.06,socket.SHUT_RD)
            try:
                self.assertEqual(left.recv(1),b'')
                with self.assertRaises(TimeoutError): deadline.check()
            finally: deadline.cancel()

    def test_incomplete_mcp_body_deadline_never_dispatches(self):
        class RejectDispatch:
            def call(self,*args):
                raise AssertionError('Incomplete request reached tool dispatch.')
        token='x'*48
        server=Server(('127.0.0.1',0),RejectDispatch(),token,[])
        host=f'127.0.0.1:{server.server_port}';server.allowed_hosts={host}
        worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        with patch('neon_explain.mcp_server.REQUEST_DEADLINE',.15):
            with socket.create_connection(('127.0.0.1',server.server_port),timeout=2) as conn:
                conn.sendall((f'POST /mcp HTTP/1.1\r\nHost: {host}\r\nAuthorization: Bearer {token}\r\nContent-Type: application/json\r\nContent-Length: 100\r\n\r\n{{').encode())
                start=time.monotonic();data=b''
                while True:
                    chunk=conn.recv(4096)
                    if not chunk: break
                    data+=chunk
                self.assertLess(time.monotonic()-start,1.5)
                self.assertIn(b' 400 ',data.split(b'\r\n',1)[0])

    def test_read_only_mcp_wire(self):
        class Catalog:
            def display(self): return {'id':None}
            def __getattr__(self,name):
                raise AssertionError('Mutation dispatched: '+name)
        token='x'*48
        server=Server(('127.0.0.1',0),Tools(Catalog()),token,[],mode='read-only')
        host=f'127.0.0.1:{server.server_port}';server.allowed_hosts={host}
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        def call(method,params=None):
            conn=HTTPConnection('127.0.0.1',server.server_port,timeout=3)
            try:
                conn.request('POST','/mcp',json.dumps({'jsonrpc':'2.0','method':method,'id':1,'params':params or {}}),
                             {'Content-Type':'application/json','Authorization':'Bearer '+token})
                response=conn.getresponse();self.assertEqual(response.status,200);return json.load(response)['result']
            finally:conn.close()
        self.assertEqual({t['name'] for t in call('tools/list')['tools']},permitted_tools('read-only'))
        for name,spec in TOOL_SPECS.items():
            if not spec[-1]:
                result=call('tools/call',{'name':name,'arguments':{}})
                self.assertTrue(result['isError']);self.assertIn('not permitted',result['content'][0]['text'])
        self.assertFalse(call('tools/call',{'name':'get_display'})['isError'])
        with self.assertRaises(ValueError): permitted_tools('unknown')

    def test_svg_resource_limits(self):
        self.assertIn('M0 0',sanitize('<path d="M0 0L1e2 2"/>'))
        for body in ('<path d="M0 0L1e999 2"/>','<circle cx="1000001" cy="1" r="1"/>',
                     '<path d="M0 0"/>'*257,'<path d="M0 0"','<path d="M0 0" stroke="url(https://example.org)"/>'):
            with self.assertRaises(ValueError): sanitize(body)

    def test_manifest_limits_and_symlinks(self):
        row=json.loads(MANIFEST.read_text())[0]
        with TemporaryDirectory() as tmp:
            p=Path(tmp);manifest=p/'manifest.json'
            manifest.write_text('[{"id":"a","id":"b"}]')
            with self.assertRaises(ValueError): LocalRegistry(manifest)
            manifest.write_text(json.dumps([dict(row,tags=['x']*129)]))
            with self.assertRaises(ValueError): LocalRegistry(manifest)
            (p/'icons').mkdir();(p/'LICENSE').write_text('test')
            target=p/'source.svg';target.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="M0 0"/></svg>')
            (p/'icons/demo.svg').symlink_to(target);(p/'icons/demo.json').write_text('{}')
            with self.assertRaises(ValueError): merge(p,'1.2.3',[])

    def test_gateway_deadline(self):
        # A peer that dribbles bytes cannot reset the total exchange deadline.
        listener=socket.socket();listener.bind(('127.0.0.1',0));listener.listen(1)
        port=listener.getsockname()[1];stop=threading.Event()
        def serve():
            try:
                conn,_=listener.accept()
                with conn:
                    conn.settimeout(2);request=b''
                    while b'\r\n\r\n' not in request:
                        chunk=conn.recv(4096)
                        if not chunk: return
                        request+=chunk
                    headers,body=request.split(b'\r\n\r\n',1)
                    length=next(int(line.split(b':',1)[1]) for line in headers.split(b'\r\n') if line.lower().startswith(b'content-length:'))
                    while len(body)<length:
                        chunk=conn.recv(4096)
                        if not chunk: return
                        body+=chunk
                    conn.sendall(b'HTTP/1.0 200 OK\r\nContent-Length: 1000\r\n\r\n')
                    while not stop.wait(.01): conn.sendall(b' ')
            except OSError: pass
            finally: listener.close()
        worker=threading.Thread(target=serve,daemon=True);worker.start()
        with patch.object(chat,'TIMEOUT',.15),patch.dict(os.environ,{'NEON_EXPLAIN_AGENT_HOST':'127.0.0.1','NEON_EXPLAIN_AGENT_PORT':str(port),'NEON_EXPLAIN_AGENT_MODEL':'agent','NEON_EXPLAIN_AGENT_KEY':'x'*48},clear=True):
            start=time.monotonic()
            try:
                with self.assertRaises(chat.ChatError) as caught: chat.reply({'messages':[{'role':'user','content':'test'}]})
                self.assertEqual(caught.exception.status,502);self.assertLess(time.monotonic()-start,1)
                self.assertTrue(chat.BUSY.acquire(False));chat.BUSY.release()
            finally: stop.set();worker.join(2)


if __name__=='__main__': unittest.main()
