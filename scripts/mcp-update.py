"""Refresh discovery for an existing Hermes connection after an Explain update."""
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys

from agent_adapters import hermes

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / 'private/hermes-mcp.json'

# Ask the running service. A rebuilt image can reuse the same version and tag.
# The credential stays inside the MCP container.
LIST_TOOLS = """
import http.client, json, os
if os.getenv('NEON_EXPLAIN_MCP_MODE', 'full') != 'full':
    print('null')
    raise SystemExit
conn = http.client.HTTPConnection('127.0.0.1', int(os.getenv('MCP_PORT','8090')), timeout=6)
headers = {'Authorization': 'Bearer ' + os.environ['NEON_EXPLAIN_MCP_TOKEN'],
           'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream',
           'MCP-Protocol-Version': '2025-11-25'}
conn.request('POST', '/mcp', json.dumps({'jsonrpc':'2.0','method':'tools/list','id':1}), headers)
response = conn.getresponse()
if response.status != 200:
    raise SystemExit(1)
data = json.loads(response.read(1024*1024))
if data.get('id') != 1 or 'error' in data or data['result'].get('nextCursor'):
    raise SystemExit(1)
print(json.dumps([t['name'] for t in data['result']['tools']]))
"""


def running_names():
    raw = hermes.docker('compose', '--profile', 'agent', 'exec', '-T', 'mcp', 'python', '-',
                        payload=LIST_TOOLS)
    names = json.loads(raw)
    return None if names is None else hermes.checked_names(names)


def capture_legacy():
    # A successful manual connection already recorded the exact host and state.
    # For earlier releases, only adopt the standard service on the private MCP network.
    if SNAPSHOT.exists():
        return
    hosts = hermes.docker('ps', '--format', '{{.Names}}',
                          '--filter', 'label=com.docker.compose.project=hermes-agent-platform',
                          '--filter', 'label=com.docker.compose.service=hermes',
                          '--filter', 'network=' + hermes.NETWORKS['mcp']).splitlines()
    if not hosts:
        return
    if len(hosts) != 1:
        raise ValueError('Ambiguous Hermes target.')
    host = hosts[0]
    if not hermes.docker('compose', '--profile', 'agent', 'ps', '-q', '--status', 'running', 'mcp'):
        raise ValueError('Previous MCP is offline.')
    names = running_names()
    if names:
        hermes.save_mcp_snapshot(ROOT, host, '/opt/data', names)


def still_connected(host, state):
    # A container name can be reused. Never provision a new client or restore
    # a deliberately removed server entry during an application update.
    probe = """
from pathlib import Path
import sys
from hermes_yaml import roundtrip_yaml
config = Path(sys.argv[1]) / 'config.yaml'
if config.is_symlink() or not config.is_file():
    raise SystemExit(1)
data = roundtrip_yaml().load(config.read_text())
entry = data.get('mcp_servers', {}).get(sys.argv[2], {})
if entry.get('url') == sys.argv[3] and entry.get('enabled', True) is True:
    print('connected')
"""
    return hermes.docker('exec', '-i', '--user', 'hermes', '-w', '/opt/hermes', host,
                         '/opt/hermes/.venv/bin/python', '-', state, hermes.MCP_SERVER,
                         hermes.MCP_URL, payload=probe) == 'connected'


def refresh():
    if not SNAPSHOT.exists():
        return
    if SNAPSHOT.is_symlink():
        raise ValueError('Invalid snapshot.')
    saved = json.loads(SNAPSHOT.read_text())
    host, state = saved['container'], saved['state']
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]{0,62}', host) or not state.startswith('/'):
        raise ValueError('Invalid target.')
    old = hermes.checked_names(saved['tools'])
    current = running_names()
    if current is None:
        print('MCP is read-only. Skipping Hermes refresh.')
        return
    added = current - old
    if not added:
        if old != current:
            hermes.save_mcp_snapshot(ROOT, host, state, current)
        return
    if not still_connected(host, state):
        print('Hermes has no active Explain MCP entry. Skipping automatic setup.')
        return
    print('New MCP tools: ' + ', '.join(sorted(added)), flush=True)
    # Pin the same client, including non-default deployments. The connector
    # commits the new list only after both the wire and native probes succeed.
    cmd = ['./scripts/agent.sh', 'hermes-connect', 'mcp', host]
    if state != '/opt/data':
        cmd.extend(['--state', state])
    if subprocess.run(cmd, cwd=ROOT).returncode:
        raise ValueError('Hermes discovery failed.')
    restart = ['docker', 'exec', '--user', 'hermes', '-e', 'HOME=' + state,
               '-e', 'HERMES_HOME=' + state, host, 'hermes', 'gateway', 'restart']
    print('Restart the Hermes Gateway to load the new tools when active requests have finished:')
    print('  ' + ' '.join(shlex.quote(arg) for arg in restart))
    print('Then verify the gateway with ./scripts/agent.sh hermes-connect chat-check')


if __name__ == '__main__':
    try:
        {'before': capture_legacy, 'after': refresh}[sys.argv[1]]()
    except (ValueError, OSError, KeyError, IndexError, TypeError, AttributeError):
        # Never echo untrusted Docker output, credentials or configuration.
        sys.exit(1)
