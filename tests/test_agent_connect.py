"""Hermes adapters: isolated configuration, name-based discovery and diagnostics."""
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch, MagicMock

PATH = Path(__file__).resolve().parents[1] / 'scripts/agent_adapters/hermes.py'
spec = importlib.util.spec_from_file_location('hermes_connector', PATH)
hermes = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hermes)
NAME = 'hermes-agent-platform-hermes-1'


class AgentConnectTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / 'private').mkdir()
        self.settings = self.root / 'private/settings.env'
        self.settings.write_text('LOCAL_URL=http://localhost:8096\n# keep\n')
        (self.root / 'private/mcp.env').write_text('NEON_EXPLAIN_MCP_TOKEN=' + 'a'*48 + '\n')
        self.info = {'Id': 'abc123', 'Name': '/' + NAME, 'State': {'Running': True},
                     'Config': {'Env': ['HERMES_UID=1000', 'HERMES_GID=1000']},
                     'Mounts': [{'Destination': '/opt/data', 'RW': True}], 'NetworkSettings': {'Networks': {}}}
        self.calls = []
        self.native_tools = '\n'.join('    '+name+' description' for name in hermes.REQUIRED_TOOLS)

    def fake_docker(self, *args, payload=None):
        self.calls.append(args)
        if args[0] == 'ps':
            self.assertIn('{{.Names}}', args)
            return 'neon-explain-app-1' if 'label=com.docker.compose.service=app' in args else NAME
        if args[0] == 'inspect':
            return json.dumps([self.info])
        if args[:2] == ('network', 'inspect'):
            return '[{"Internal":true}]'
        if args[:2] == ('network', 'connect'):
            self.assertEqual(args[-1], NAME)
            self.info['NetworkSettings']['Networks'][args[-2]] = {'IPAddress': '172.20.0.2'}
            return ''
        if args[0] == 'exec':
            self.assertNotIn('a'*48, ' '.join(args))
            self.assertNotIn('b'*48, ' '.join(args))
            if 'neon-explain-app-1' in args:
                self.assertEqual(json.loads(payload)['KEY'], 'b'*48)
                self.assertEqual(args[-1], '--check-chat-in-container')
                return json.dumps({'status': 'PROBE', 'stage': 'reading model discovery response', 'code': 'PASS'})
            self.assertIn(NAME, args)
            self.assertIn('1000:1000', args)
            self.assertIn('HERMES_HOME=/opt/data', args)
            self.assertEqual(args[args.index('-w') + 1], '/opt/hermes')
            if args[-4:] == ('hermes', 'mcp', 'test', hermes.MCP_SERVER):
                self.assertIsNone(payload)
                return self.native_tools
            if args[-2] == 'mcp':
                self.assertEqual(json.loads(payload), {'token': 'a'*48})
                return json.dumps({'tools': sorted(hermes.REQUIRED_TOOLS)})
            self.assertEqual(args[-2], 'chat')
            self.assertEqual(json.loads(payload)['host'], '172.20.0.2')
            return json.dumps({'key': 'b'*48, 'port': '8643', 'model': 'hermes-agent',
                               'network': {'stage': 'reading model discovery response',
                                           'code': 'PASS', 'model': 'hermes-agent'}})
        self.fail(f'Unexpected Docker command: {args[0]}')

    def test_mcp_connect_idempotent_does_not_configure_chat(self):
        original = self.settings.read_bytes()
        with patch.object(hermes, 'docker', side_effect=self.fake_docker), redirect_stdout(io.StringIO()) as output:
            hermes.connect(self.root, 'mcp')
            hermes.connect(self.root, 'mcp', NAME)
        self.assertEqual(self.settings.read_bytes(), original)
        self.assertEqual([c[-2] for c in self.calls if c[:2] == ('network', 'connect')], ['neon-explain-agent'])
        self.assertEqual(sum(c[-4:] == ('hermes', 'mcp', 'test', hermes.MCP_SERVER) for c in self.calls), 2)
        self.assertEqual({c[0] for c in self.calls}, {'ps', 'inspect', 'network', 'exec'})
        snapshot = self.root / 'private/hermes-mcp.json'
        self.assertEqual(json.loads(snapshot.read_text()), {'container': NAME, 'state': '/opt/data',
                         'tools': sorted(hermes.REQUIRED_TOOLS)})
        self.assertEqual(snapshot.stat().st_mode & 0o777, 0o600)
        self.assertIn('Hermes MCP client: PASS', output.getvalue())
        self.assertNotIn('a'*48, output.getvalue())

    def test_chat_independent_of_mcp_token_and_checks_running_app(self):
        (self.root / 'private/mcp.env').unlink()
        with patch.object(hermes, 'docker', side_effect=self.fake_docker), redirect_stdout(io.StringIO()) as output:
            hermes.connect(self.root, 'chat', NAME, reply_mode='commands')
            hermes.connect(self.root, 'chat', NAME)
            hermes.check_chat(self.root)
        self.assertEqual([c[-2] for c in self.calls if c[:2] == ('network', 'connect')], ['neon-explain-chat'])
        self.assertFalse(any(c[-4:] == ('hermes', 'mcp', 'test', hermes.MCP_SERVER) for c in self.calls))
        settings = self.settings.read_text()
        self.assertIn('LOCAL_URL=http://localhost:8096\n# keep\n', settings)
        self.assertIn('NEON_EXPLAIN_AGENT_HOST='+NAME, settings)
        self.assertIn('NEON_EXPLAIN_AGENT_REPLY_MODE=commands', settings)
        self.assertEqual(hermes.literal(settings, 'NEON_EXPLAIN_AGENT_KEY'), 'b'*48)
        self.assertNotIn('b'*48, output.getvalue())
        self.assertIn('Readiness: PENDING', output.getvalue())
        self.assertIn('Chat Gateway: PASS', output.getvalue())
        self.assertEqual(self.settings.stat().st_mode & 0o777, 0o600)

    def test_native_probe_requires_tools_not_just_connection(self):
        self.native_tools = 'Connected\nTools discovered: 0'
        with patch.object(hermes, 'docker', side_effect=self.fake_docker), redirect_stdout(io.StringIO()) as output:
            with self.assertRaisesRegex(ValueError, 'did not discover'):
                hermes.connect(self.root, 'mcp')
        self.assertNotIn('Hermes MCP client: PASS', output.getvalue())

    def test_stopped_agent_id_and_ambiguous_discovery_are_rejected(self):
        with patch.object(hermes, 'docker', side_effect=self.fake_docker):
            with self.assertRaisesRegex(ValueError, 'container name'):
                hermes.connect(self.root, 'mcp', 'abc123')
            self.info['State']['Running'] = False
            with self.assertRaisesRegex(ValueError, 'not running'):
                hermes.connect(self.root, 'mcp')
        self.assertFalse(any(c[:2] == ('network', 'connect') for c in self.calls))
        with patch.object(hermes, 'docker', return_value='a\nb'):
            with self.assertRaisesRegex(ValueError, 'Select one'):
                hermes.connect(self.root, 'mcp')

    def test_remote_merge_preserves_other_servers_and_credentials(self):
        try:
            from ruamel.yaml import YAML
        except ImportError:
            self.skipTest('ruamel.yaml is provided by Hermes, not required on Explain host')

        def roundtrip_yaml():
            editor = YAML(typ='rt')
            editor.preserve_quotes = True
            return editor

        native = SimpleNamespace(roundtrip_yaml=roundtrip_yaml)
        config = self.root / 'config.yaml'
        env = self.root / '.env'
        config.write_text('# operator comment\nmodel: "example"\nmcp_servers:\n  existing:\n    command: sample\n')
        env.write_text('OPENAI_API_KEY=untouched\nAPI_SERVER_KEY='+'k'*48+'\nAPI_SERVER_PORT=8650\n')
        with (patch.object(hermes, 'probe_mcp', return_value=sorted(hermes.REQUIRED_TOOLS)),
              patch.dict(os.environ, {}, clear=True),
              patch.dict(sys.modules, {'hermes_yaml': native, 'yaml': None})):
            self.assertEqual(hermes.remote_config(self.root, 'mcp', 'a'*48), {'tools': sorted(hermes.REQUIRED_TOOLS)})
            first = config.read_bytes(), env.read_bytes()
            hermes.remote_config(self.root, 'mcp', 'a'*48)
            self.assertEqual(first, (config.read_bytes(), env.read_bytes()))
            self.assertNotIn('API_SERVER_ENABLED', env.read_text())
            result = hermes.remote_config(self.root, 'chat')
            self.assertEqual(result, {'key': 'k'*48, 'port': '8650', 'model': 'hermes-agent', 'configured': True})
            self.assertEqual(first[0], config.read_bytes())
        self.assertIn('# operator comment', config.read_text())
        self.assertIn('model: "example"', config.read_text())
        data = roundtrip_yaml().load(config.read_text())
        self.assertEqual(data['model'], 'example')
        self.assertEqual(data['mcp_servers']['existing'], {'command': 'sample'})
        self.assertEqual(data['mcp_servers']['neon_explain']['keepalive_interval'], 15)
        self.assertIs(data['mcp_servers']['neon_explain']['platform_fast_recovery'], True)
        self.assertEqual(data['mcp_servers']['neon_explain']['headers']['Authorization'], 'Bearer ${NEON_EXPLAIN_MCP_TOKEN}')
        self.assertIn('OPENAI_API_KEY=untouched', env.read_text())
        self.assertEqual(hermes.literal(env.read_text(), 'NEON_EXPLAIN_MCP_TOKEN'), 'a'*48)

    def test_only_explain_server_opts_into_recovery(self):
        config = self.root / 'config.yaml'
        config.write_text('model: example\n')
        other = {'url': 'https://example.invalid', 'keepalive_interval': 120}
        data = {'mcp_servers': {'other': dict(other)}}
        editor = MagicMock()
        editor.load.return_value = data
        editor.dump.side_effect = lambda value, output: output.write(json.dumps(value))
        native = SimpleNamespace(roundtrip_yaml=lambda: editor)
        with (patch.object(hermes, 'probe_mcp', return_value=sorted(hermes.REQUIRED_TOOLS)),
              patch.dict(os.environ, {}, clear=True),
              patch.dict(sys.modules, {'hermes_yaml': native})):
            hermes.remote_config(self.root, 'mcp', 'a'*48)
            hermes.remote_config(self.root, 'mcp', 'a'*48)
        editor.dump.assert_called_once()
        servers = json.loads(config.read_text())['mcp_servers']
        self.assertEqual(servers['other'], other)
        self.assertEqual(servers['neon_explain']['keepalive_interval'], 15)
        self.assertIs(servers['neon_explain']['platform_fast_recovery'], True)
        self.assertNotIn('a'*48, config.read_text())

    def test_missing_native_yaml_is_reported_without_writing(self):
        config = self.root / 'config.yaml'
        config.write_text('model: example\n')
        with patch.dict(sys.modules, {'hermes_yaml': None}), patch.object(hermes, 'probe_mcp') as probe:
            with self.assertRaises(hermes.ProbeFailure) as caught:
                hermes.remote_config(self.root, 'mcp', 'a'*48)
        self.assertEqual(hermes.remote_failure(caught.exception), 'configuration:HERMES_YAML_MISSING')
        self.assertEqual(hermes.reported_failure('NEON_CONNECT_FAILURE=configuration:HERMES_YAML_MISSING'),
                         'configuration: HERMES_YAML_MISSING')
        self.assertEqual(config.read_text(), 'model: example\n')
        self.assertFalse((self.root / '.env').exists())
        probe.assert_not_called()

    def test_wire_probe_handshake_and_read_only_call(self):
        def rpc_result(result):
            return {'jsonrpc': '2.0', 'id': 1, 'result': result}
        results = [rpc_result({'serverInfo': {'name': 'neon-explain'}, 'instructions': 'Use tools.'}), None,
                   rpc_result({'tools': [{'name': n} for n in hermes.REQUIRED_TOOLS]}),
                   rpc_result({'isError': False, 'content': [{'text': '{"id":null,"revision":null,"display_revision":0}'}]})]
        calls = []
        def open_request(req, timeout):
            message = json.loads(req.data)
            calls.append(message)
            self.assertEqual(req.get_header('Authorization'), 'Bearer '+'a'*48)
            data = results.pop(0)
            response = io.BytesIO(json.dumps(data).encode() if data is not None else b'')
            response.status = 200 if data is not None else 202
            return response
        opener = MagicMock()
        opener.open.side_effect = open_request
        with patch('urllib.request.build_opener', return_value=opener):
            self.assertEqual(hermes.probe_mcp('a'*48), sorted(hermes.REQUIRED_TOOLS))
        self.assertEqual([x['method'] for x in calls], ['initialize', 'notifications/initialized', 'tools/list', 'tools/call'])
        self.assertNotIn('id', calls[1])
        self.assertEqual(calls[-1]['params']['name'], 'get_display')

    def test_discovery_redirect_is_denied(self):
        self.assertIsNone(hermes.NoRedirect().redirect_request(None, None, 302, 'Found', {}, 'https://example.invalid/'))

    def test_duplicate_env_key_rejected(self):
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            hermes.update_env('KEY=one\nKEY=two\n', {'KEY': 'three'})
