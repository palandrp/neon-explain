"""Exercise the real update script, adapter and client checks with a local Docker double."""
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from neon_explain.mcp_server import Server, Tools, permitted_tools

ROOT = Path(__file__).resolve().parents[1]
OLD = sorted(permitted_tools('full'))
NEW = sorted(OLD + ['new_tool'])
HOST = 'hermes-agent-platform-hermes-1'


class MCPUpdateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        shutil.copytree(ROOT/'scripts', self.root/'scripts')
        (self.root/'private').mkdir()
        (self.root/'private/settings.env').write_text('LOCAL_URL=http://localhost:8096\n')
        (self.root/'private/mcp.env').write_text('NEON_EXPLAIN_MCP_TOKEN='+'x'*48+'\n')
        self.snapshot = self.root/'private/hermes-mcp.json'
        self.calls = self.root/'calls'
        self.script('core/scripts/common.sh', 'validate_compose() { :; }')
        self.script('scripts/start.sh', 'echo start >> calls; touch started; exit "$START_EXIT"')
        self.script('scripts/publish.sh', 'echo "publish $1" >> calls; echo https://test.local')
        self.script('bin/docker', r"""
case "$*" in
  'compose --profile publication ps --status running -q tailscale') echo "$SIDE" ;;
  'compose --profile publication exec -T tailscale tailscale serve status --json') echo '{}' ;;
  'compose exec -T app python -c '*) echo public ;;
  'ps --format '*network=neon-explain-agent) printf '%s\n' "$CLIENT" ;;
  'compose --profile agent ps -q --status running mcp') echo old-mcp ;;
  'compose --profile agent exec -T mcp python -')
    cat >/dev/null
    echo list >> calls
    if [[ -f started ]]; then echo "$AFTER"; else echo "$BEFORE"; fi ;;
  'exec -i --user hermes '*" neon_explain http://neon-explain-mcp:8090/mcp")
    cat >/dev/null
    echo "$PAIR" ;;
  'inspect --type container '*)
    echo "inspect $4" >> calls
    echo '[{"State":{"Running":true},"Name":"/'"$4"'","Config":{"Env":[]},"Mounts":[{"Destination":"/opt/data","RW":true}],"NetworkSettings":{"Networks":{"neon-explain-agent":{}}}}]' ;;
  'network inspect neon-explain-agent') echo '[{"Internal":true}]' ;;
  'exec '*--configure-in-container' mcp /opt/data')
    cat >/dev/null
    echo configure >> calls
    echo '{"tools":'"$AFTER"'}' ;;
  'exec '*" hermes mcp test neon_explain")
    echo probe >> calls
    printf '%s\n' "$NATIVE" ;;
  *) echo unexpected >> calls; exit 77 ;;
esac
""")

    def script(self, name, body):
        path = self.root/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('#!/bin/bash\n' + body + '\n')
        path.chmod(0o755)

    def update(self, *args, before=OLD, after=NEW, native=None, **variables):
        env = dict(os.environ, PATH=str(self.root/'bin')+':'+os.environ['PATH'],
                   BEFORE=json.dumps(before), AFTER=json.dumps(after), CLIENT=HOST,
                   NATIVE='\n'.join(native if native is not None else after or []),
                   SIDE='', START_EXIT='0', PAIR='connected')
        env.update(variables)
        self.calls.write_text('')
        result = subprocess.run(['./scripts/update.sh', *args], cwd=self.root, env=env,
                                capture_output=True, text=True, timeout=15)
        calls = self.calls.read_text().splitlines()
        self.assertNotIn('unexpected', calls)
        self.assertNotIn('x'*48, result.stdout + result.stderr)
        if env['START_EXIT']=='0':
            self.assertEqual(result.returncode, 0, result.stderr)
        return result, calls

    def test_first_upgrade_and_repeat_after_publication_restore(self):
        result, calls = self.update(SIDE='sidecar')
        self.assertEqual(calls, ['publish origin','list','start','publish on','list','inspect '+HOST,'configure','probe'])
        self.assertIn('New MCP tools: new_tool', result.stdout)
        self.assertIn(HOST+' hermes gateway restart', result.stdout)
        self.assertEqual(json.loads(self.snapshot.read_text())['tools'], NEW)
        result, calls = self.update()
        self.assertEqual(calls, ['start','list'])
        self.assertNotIn('gateway restart', result.stdout)

    def test_removal_and_reordering_do_not_trigger_but_rename_does(self):
        result, calls = self.update(after=OLD[::-1])
        self.assertNotIn('configure', calls)
        result, calls = self.update(after=OLD[:-1])
        self.assertNotIn('configure', calls)
        result, calls = self.update('--agent', after=OLD[:-2]+['replacement'])
        self.assertIn('configure', calls)
        self.assertIn('New MCP tools: replacement', result.stdout)

    def test_native_probe_must_see_new_tool_before_advancing(self):
        result, calls = self.update(native=OLD)
        self.assertIn('probe', calls)
        self.assertIn('refresh is pending', result.stderr)
        self.assertNotIn('gateway restart', result.stdout)
        self.assertEqual(json.loads(self.snapshot.read_text())['tools'], OLD)
        result, calls = self.update()
        self.assertIn('probe', calls)
        self.assertIn('gateway restart', result.stdout)

    def test_skip_without_hermes_or_if_mcp_disabled(self):
        for args, client in (([], ''), (['--no-mcp'], HOST)):
            result, calls = self.update(*args, CLIENT=client)
            self.assertEqual(calls, ['start'])
            self.assertFalse(self.snapshot.exists())

    def test_existing_installation_with_new_promotion_tool(self):
        before = [name for name in OLD if name != 'promote_to_english']
        result, calls = self.update(before=before, after=OLD)
        self.assertIn('New MCP tools: promote_to_english', result.stdout)
        self.assertEqual(calls.count('configure'), 1)
        self.assertEqual(calls.count('probe'), 1)

    def test_disconnected_client_and_explicit_disable_stay_disconnected(self):
        result, calls = self.update(PAIR='')
        self.assertNotIn('configure', calls)
        self.assertNotIn('gateway restart', result.stdout)
        result, calls = self.update('--no-mcp')
        self.assertEqual(calls, ['start'])
        self.assertEqual(json.loads(self.snapshot.read_text())['tools'], OLD)

    def test_failed_start_and_unreadable_or_read_only_listing(self):
        result, calls = self.update(START_EXIT='1')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(calls, ['list','start'])
        for after in (None, [], ['bad\nname']):
            result, calls = self.update(after=after)
            self.assertEqual(calls, ['start','list'])
            self.assertEqual(json.loads(self.snapshot.read_text())['tools'], OLD)

    def test_actual_mcp_listener(self):
        with patch.object(sys, 'path', [str(ROOT/'scripts'), *sys.path]):
            code = runpy.run_path(str(ROOT/'scripts/mcp-update.py'))['LIST_TOOLS']
        with Server(('127.0.0.1',0), Tools(None), 'a'*48, []) as server:
            server.allowed_hosts = {'127.0.0.1:'+str(server.server_port)}
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                env = dict(os.environ, MCP_PORT=str(server.server_port), NEON_EXPLAIN_MCP_TOKEN='a'*48,
                           NEON_EXPLAIN_MCP_MODE='full')
                raw = subprocess.check_output([sys.executable,'-'], input=code, text=True, env=env, timeout=10)
                self.assertEqual(sorted(json.loads(raw)), OLD)
            finally:
                server.shutdown()
                thread.join()
