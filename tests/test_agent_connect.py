"""Configuration and network attachment without container lifecycle changes."""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, MagicMock
from contextlib import redirect_stdout
import io

PATH = Path(__file__).resolve().parents[1]/'scripts/agent_adapters/hermes.py'
spec = importlib.util.spec_from_file_location('hermes_connector', PATH)
hermes = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hermes)


class AgentConnectTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root/'private').mkdir()
        (self.root/'private/settings.env').write_text('LOCAL_URL=http://localhost:8096\n# keep\n')
        (self.root/'private/mcp.env').write_text('NEON_EXPLAIN_MCP_TOKEN='+'a'*48+'\n')
        self.info = {'Id':'abc123', 'Name':'/hermes-agent-platform-hermes-1', 'State':{'Running':True},
                     'Config':{'Env':['HERMES_UID=1000','HERMES_GID=1000']},
                     'Mounts':[{'Destination':'/opt/data','RW':True}], 'NetworkSettings':{'Networks':{}}}
        self.calls=[]

    def fake_docker(self,*args,payload=None):
        self.calls.append(args)
        if args[0]=='ps':return 'abc123'
        if args[0]=='inspect':return json.dumps([self.info])
        if args[:2]==('network','inspect'):return '[{"Internal":true}]'
        if args[:2]==('network','connect'):
            self.info['NetworkSettings']['Networks'][args[-2]]={}
            return ''
        if args[0]=='exec':
            self.assertIn('--user',args)
            self.assertIn('1000:1000',args)
            self.assertEqual(json.loads(payload), {'token':'a'*48})
            self.assertNotIn('a'*48,' '.join(args))
            return json.dumps({'key':'b'*48,'port':'8643'})
        self.fail(f'Unexpected Docker command: {args[0]}')

    def test_connect_is_idempotent_and_never_runs_lifecycle_commands(self):
        with patch.object(hermes,'docker',side_effect=self.fake_docker), redirect_stdout(io.StringIO()) as output:
            hermes.connect(self.root)
            hermes.connect(self.root)
        self.assertEqual(sum(c[:2]==('network','connect') for c in self.calls),2)
        self.assertEqual({c[0] for c in self.calls},{'ps','inspect','network','exec'})
        settings=(self.root/'private/settings.env').read_text()
        self.assertIn('LOCAL_URL=http://localhost:8096\n# keep\n',settings)
        self.assertIn('NEON_EXPLAIN_AGENT_HOST=hermes-agent-platform-hermes-1',settings)
        self.assertIn('NEON_EXPLAIN_AGENT_PORT=8643',settings)
        self.assertEqual(hermes.literal(settings,'NEON_EXPLAIN_AGENT_KEY'),'b'*48)
        self.assertNotIn('b'*48,output.getvalue())
        self.assertEqual((self.root/'private/settings.env').stat().st_mode & 0o777,0o600)

    def test_stopped_agent_and_ambiguous_discovery_are_rejected(self):
        self.info['State']['Running']=False
        with patch.object(hermes,'docker',side_effect=self.fake_docker):
            with self.assertRaisesRegex(ValueError,'not running'):hermes.connect(self.root)
        self.assertFalse(any(c[:2]==('network','connect') for c in self.calls))
        with patch.object(hermes,'docker',return_value='a\nb'):
            with self.assertRaisesRegex(ValueError,'Select one'):hermes.connect(self.root)

    def test_remote_merge_preserves_other_servers_and_credentials(self):
        try:import yaml
        except ImportError:self.skipTest('PyYAML available inside Hermes, not required on Explain host')
        config=self.root/'config.yaml';env=self.root/'.env'
        config.write_text('model: example\nmcp_servers:\n  existing:\n    command: sample\n')
        env.write_text('OPENAI_API_KEY=untouched\nAPI_SERVER_KEY='+'k'*48+'\nAPI_SERVER_PORT=8650\n')
        response=MagicMock();response.__enter__.side_effect=lambda:io.StringIO('{"result":{"tools":[{"name":"get_explanation"},{"name":"show_explanation"}]}}')
        opener=MagicMock();opener.open.return_value=response
        with patch('urllib.request.build_opener',return_value=opener),patch.dict(os.environ,{},clear=True):
            result=hermes.remote_config(self.root,'a'*48)
            first=config.read_text(),env.read_text()
            hermes.remote_config(self.root,'a'*48)
        self.assertEqual(result,{'key':'k'*48,'port':'8650'})
        self.assertEqual(first,(config.read_text(),env.read_text()))
        data=yaml.safe_load(config.read_text())
        self.assertEqual(data['model'],'example')
        self.assertEqual(data['mcp_servers']['existing'],{'command':'sample'})
        self.assertEqual(data['mcp_servers']['neon_explain']['headers']['Authorization'],'Bearer ${NEON_EXPLAIN_MCP_TOKEN}')
        self.assertIn('OPENAI_API_KEY=untouched',env.read_text())
        self.assertEqual(hermes.literal(env.read_text(),'NEON_EXPLAIN_MCP_TOKEN'),'a'*48)

    def test_discovery_redirect_is_denied(self):
        self.assertIsNone(hermes.NoRedirect().redirect_request(None,None,302,'Found',{},'https://example.invalid/'))

    def test_duplicate_env_key_rejected(self):
        with self.assertRaisesRegex(ValueError,'Duplicate'):
            hermes.update_env('KEY=one\nKEY=two\n',{'KEY':'three'})
