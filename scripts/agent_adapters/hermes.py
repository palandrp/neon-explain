"""Configure network and API access for a running Hermes container."""
import argparse
from io import StringIO
import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

TOKEN = r'[A-Za-z0-9._~-]{32,256}'
ASSIGNMENT = re.compile(r'^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$')
NETWORKS = {'mcp': 'neon-explain-agent', 'chat': 'neon-explain-chat'}
MCP_URL = 'http://neon-explain-mcp:8090/mcp'
MCP_SERVER = 'neon_explain'
REQUIRED_TOOLS = {'get_schema', 'get_visual_capabilities', 'search_explanations',
                  'get_explanation', 'get_display', 'validate_explanation',
                  'save_explanation', 'show_explanation'}


def literal(text, key, default=''):
    values = [m[2] for line in text.splitlines() if (m := ASSIGNMENT.fullmatch(line)) and m[1] == key]
    if not values:
        return default
    if len(values) != 1:
        raise ValueError(f'Duplicate {key} assignment.')
    match = re.fullmatch(r'''(?:"([^"\n]*)"|'([^'\n]*)'|([^\s#]*))(?:\s+#.*)?''', values[0])
    if not match:
        raise ValueError(f'{key} must be a literal value.')
    return next(v for v in match.groups() if v is not None)


def update_env(text, values):
    lines = []
    seen = set()
    for line in text.splitlines(keepends=True):
        match = ASSIGNMENT.fullmatch(line.rstrip('\r\n'))
        if match and match[1] in values:
            key = match[1]
            if key in seen:
                raise ValueError(f'Duplicate {key} assignment.')
            lines.append(f'{key}={values[key]}\n')
            seen.add(key)
        else:
            lines.append(line)
    if lines and not lines[-1].endswith('\n'):
        lines[-1] += '\n'
    lines.extend(f'{k}={v}\n' for k, v in values.items() if k not in seen)
    return ''.join(lines)


def private_write(path, text):
    if path.is_symlink():
        raise ValueError(f'Refusing symlink: {path.name}')
    previous = path.stat() if path.exists() else None
    if previous and path.read_text() == text:
        path.chmod(0o600)
        return
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix='.' + path.name + '-')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            if previous and os.geteuid() == 0:
                os.fchown(handle.fileno(), previous.st_uid, previous.st_gid)
            handle.write(text)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def verify_environment(values):
    for name, value in values.items():
        if name in os.environ and os.environ[name] != value:
            raise ValueError(f'Container environment overrides {name}; reconcile it first.')


# Only fixed diagnostic codes cross the Docker boundary on failure. Neither
# exception strings nor raw subprocess output are safe to expose.
FAILURE_PREFIX = 'NEON_CONNECT_FAILURE='
FAILURE_REASONS = {
    'Expected regular Hermes .env file.': 'ENV_FILE_INVALID',
    'Expected existing Hermes config.yaml.': 'CONFIG_MISSING_OR_SYMLINK',
    'Hermes config.yaml must contain a mapping.': 'CONFIG_NOT_MAPPING',
    'Hermes mcp_servers must contain a mapping.': 'MCP_SERVERS_NOT_MAPPING',
    'Invalid MCP configuration.': 'MCP_CONFIGURATION_INVALID',
    'Existing API_SERVER_KEY does not meet Explain gateway requirements.': 'GATEWAY_KEY_INVALID',
    'Invalid API_SERVER_PORT.': 'GATEWAY_PORT_INVALID',
    'MCP response exceeds limit.': 'RESPONSE_TOO_LARGE',
    'MCP notification rejected.': 'NOTIFICATION_REJECTED',
    'MCP protocol response invalid.': 'RPC_INVALID',
    'Unexpected MCP server identity or missing instructions.': 'SERVER_IDENTITY_OR_INSTRUCTIONS_INVALID',
    'MCP endpoint does not expose the required Explain tools in full mode.': 'REQUIRED_TOOLS_MISSING',
    'MCP display probe failed.': 'DISPLAY_PROBE_FAILED',
    'Invalid MCP display marker.': 'DISPLAY_MARKER_INVALID',
}
FAILURE_CODES = frozenset(FAILURE_REASONS.values()) | {
    'DNS_FAILURE', 'CONNECTION_REFUSED', 'NETWORK_FAILURE', 'TIMEOUT',
    'PERMISSION_DENIED', 'FILE_NOT_FOUND', 'IO_FAILURE', 'DEPENDENCY_MISSING',
    'HERMES_YAML_MISSING',
    'INVALID_JSON', 'INVALID_YAML', 'INVALID_RESPONSE_SHAPE', 'ENV_OVERRIDE',
    'ENV_DUPLICATE', 'ENV_INVALID', 'SYMLINK_REFUSED', 'UNEXPECTED_FAILURE',
}
PROBE_STEPS = {'initialize', 'notifications/initialized', 'tools/list', 'tools/call'}


class ProbeFailure(Exception):
    def __init__(self, step, code):
        self.step, self.code = step, code


def failure_code(exc):
    if isinstance(exc, urllib.error.HTTPError):
        return f'HTTP_{exc.code}' if type(exc.code) is int and 100 <= exc.code <= 599 else 'NETWORK_FAILURE'
    if isinstance(exc, urllib.error.URLError):
        reason = exc.reason
        return failure_code(reason) if isinstance(reason, OSError) else 'NETWORK_FAILURE'
    if isinstance(exc, socket.gaierror):
        return 'DNS_FAILURE'
    if isinstance(exc, ConnectionRefusedError):
        return 'CONNECTION_REFUSED'
    if isinstance(exc, TimeoutError):
        return 'TIMEOUT'
    if isinstance(exc, PermissionError):
        return 'PERMISSION_DENIED'
    if isinstance(exc, FileNotFoundError):
        return 'FILE_NOT_FOUND'
    if isinstance(exc, OSError):
        return 'IO_FAILURE'
    if isinstance(exc, ImportError):
        return 'DEPENDENCY_MISSING'
    if isinstance(exc, json.JSONDecodeError):
        return 'INVALID_JSON'
    if type(exc).__module__.split('.')[0] in {'yaml', 'ruamel'}:
        return 'INVALID_YAML'
    if isinstance(exc, (KeyError, TypeError, IndexError, AttributeError)):
        return 'INVALID_RESPONSE_SHAPE'
    if type(exc) is ValueError:
        message = str(exc)
        if message in FAILURE_REASONS:
            return FAILURE_REASONS[message]
        if message.startswith('Container environment overrides '):
            return 'ENV_OVERRIDE'
        if message.startswith('Duplicate '):
            return 'ENV_DUPLICATE'
        if message.endswith(' must be a literal value.'):
            return 'ENV_INVALID'
        if message.startswith('Refusing symlink: '):
            return 'SYMLINK_REFUSED'
    return 'UNEXPECTED_FAILURE'


def remote_failure(exc):
    if isinstance(exc, ProbeFailure):
        return f'{exc.step}:{exc.code}'
    return f'configuration:{failure_code(exc)}'


def reported_failure(stderr):
    for line in stderr.splitlines():
        if not line.startswith(FAILURE_PREFIX):
            continue
        step, sep, code = line[len(FAILURE_PREFIX):].partition(':')
        if sep and step in PROBE_STEPS | {'configuration'} and (
                code in FAILURE_CODES or re.fullmatch(r'HTTP_[1-5][0-9]{2}', code)):
            return f'{step}: {code}'
    return None


def probe_mcp(token):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    headers = {'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream',
               'Authorization': 'Bearer ' + token, 'MCP-Protocol-Version': '2025-11-25'}

    def rpc(method, params=None, notification=False):
        message = {'jsonrpc': '2.0', 'method': method, 'params': params or {}}
        if not notification:
            message['id'] = 1
        req = urllib.request.Request(MCP_URL, data=json.dumps(message).encode(), headers=headers)
        try:
            with opener.open(req, timeout=8) as response:
                raw = response.read(256 * 1024 + 1)
                if len(raw) > 256 * 1024:
                    raise ValueError('MCP response exceeds limit.')
                if notification:
                    if response.status != 202:
                        raise ValueError('MCP notification rejected.')
                    return None
                data = json.loads(raw)
                if data.get('id') != 1 or data.get('jsonrpc') != '2.0' or 'error' in data:
                    raise ValueError('MCP protocol response invalid.')
                return data['result']
        except Exception as exc:
            raise ProbeFailure(method, failure_code(exc)) from None

    info = rpc('initialize', {'protocolVersion': '2025-11-25', 'capabilities': {},
                              'clientInfo': {'name': 'neon-explain-connector', 'version': '1'}})
    if info['serverInfo']['name'] != 'neon-explain' or not info.get('instructions'):
        raise ProbeFailure('initialize', 'SERVER_IDENTITY_OR_INSTRUCTIONS_INVALID')
    rpc('notifications/initialized', notification=True)
    names = {t['name'] for t in rpc('tools/list')['tools']}
    if not REQUIRED_TOOLS <= names:
        raise ProbeFailure('tools/list', 'REQUIRED_TOOLS_MISSING')
    result = rpc('tools/call', {'name': 'get_display', 'arguments': {}})
    if result.get('isError') is not False:
        raise ProbeFailure('tools/call', 'DISPLAY_PROBE_FAILED')
    marker = json.loads(result['content'][0]['text'])
    if not {'id', 'revision', 'display_revision'} <= marker.keys():
        raise ProbeFailure('tools/call', 'DISPLAY_MARKER_INVALID')
    return len(names)


def remote_config(state, interface, token=None):
    # Execute as the Hermes runtime user, in its own Python environment.
    envfile = state / '.env'
    if envfile.is_symlink() or (envfile.exists() and not envfile.is_file()):
        raise ValueError('Expected regular Hermes .env file.')
    old_env = envfile.read_text() if envfile.exists() else ''
    if interface == 'chat':
        key = literal(old_env, 'API_SERVER_KEY') or secrets.token_urlsafe(48)
        port = literal(old_env, 'API_SERVER_PORT', '8642')
        if not re.fullmatch(TOKEN, key):
            raise ValueError('Existing API_SERVER_KEY does not meet Explain gateway requirements.')
        if not re.fullmatch(r'[0-9]{1,5}', port) or not 1 <= int(port) <= 65535:
            raise ValueError('Invalid API_SERVER_PORT.')
        values = dict(API_SERVER_ENABLED='true', API_SERVER_HOST='0.0.0.0',
                      API_SERVER_PORT=port, API_SERVER_KEY=key)
        verify_environment(values)
        private_write(envfile, update_env(old_env, values))
        return {'key': key, 'port': port}
    if interface != 'mcp' or not isinstance(token, str) or not re.fullmatch(TOKEN, token):
        raise ValueError('Invalid MCP configuration.')
    config = state / 'config.yaml'
    if not config.is_file() or config.is_symlink():
        raise ValueError('Expected existing Hermes config.yaml.')
    # Use the agent's native YAML policy, not the removed PyYAML dependency.
    try:
        from hermes_yaml import roundtrip_yaml
    except ImportError:
        raise ProbeFailure('configuration', 'HERMES_YAML_MISSING') from None
    editor = roundtrip_yaml()
    data = editor.load(config.read_text())
    if not isinstance(data, dict):
        raise ValueError('Hermes config.yaml must contain a mapping.')
    servers = data.setdefault('mcp_servers', {})
    if not isinstance(servers, dict):
        raise ValueError('Hermes mcp_servers must contain a mapping.')
    values = {'NEON_EXPLAIN_MCP_TOKEN': token}
    verify_environment(values)
    new_env = update_env(old_env, values)
    entry = {'url': MCP_URL, 'skip_preflight': True,
             'headers': {'Authorization': 'Bearer ${NEON_EXPLAIN_MCP_TOKEN}'}}
    count = probe_mcp(token)
    if servers.get(MCP_SERVER) != entry:
        servers[MCP_SERVER] = entry
        output = StringIO()
        editor.dump(data, output)
        private_write(config, output.getvalue())
    private_write(envfile, new_env)
    return {'tools': count}


def docker(*args, payload=None):
    try:
        result = subprocess.run(['docker', *args], input=payload, text=True, capture_output=True, timeout=60)
    except subprocess.TimeoutExpired:
        raise ValueError(f'Docker {args[0]} exceeded the connection deadline.') from None
    if result.returncode:
        # Inspect/configuration output and CLI errors may contain credentials.
        if '--configure-in-container' in args:
            detail = reported_failure(result.stderr)
            if detail:
                raise ValueError(f'Hermes connector failed: {detail}.')
            raise ValueError(f'Hermes configuration helper could not complete (Docker exec exit {result.returncode}).')
        raise ValueError(f'Docker {args[0]} failed (exit {result.returncode}). Check the selected container, networks and configuration.')
    return result.stdout.strip()


def find_container(project, service):
    names = docker('ps', '--format', '{{.Names}}', '--filter', f'label=com.docker.compose.project={project}',
                   '--filter', f'label=com.docker.compose.service={service}').splitlines()
    if len(names) != 1:
        raise ValueError(f'Select one running {service} container by name.')
    return names[0]


def connect(root, interface, container=None, state='/opt/data', reply_mode=None):
    if interface not in NETWORKS:
        raise ValueError('Select mcp or chat.')
    settings = root / 'private/settings.env'
    if not settings.is_file() or settings.is_symlink():
        raise ValueError('Start Explain before connecting an external agent.')
    if interface == 'mcp':
        token_file = root / 'private/mcp.env'
        if not token_file.is_file() or token_file.is_symlink():
            raise ValueError('Start Explain MCP first.')
        token = literal(token_file.read_text(), 'NEON_EXPLAIN_MCP_TOKEN')
        if not re.fullmatch(TOKEN, token):
            raise ValueError('Invalid Explain MCP credential.')
        payload = {'token': token}
    else:
        old_settings = settings.read_text()
        prefix = 'NEON_EXPLAIN_AGENT_'
        for name in ('HOST', 'PORT', 'MODEL', 'KEY', 'REPLY_MODE'):
            literal(old_settings, prefix + name)
        mode = reply_mode or literal(old_settings, prefix + 'REPLY_MODE', 'dialogue')
        if mode not in ('dialogue', 'commands'):
            raise ValueError('Invalid chat reply mode.')
        payload = {}
    container = container or find_container('hermes-agent-platform', 'hermes')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', container):
        raise ValueError('Invalid Docker container name.')
    info = json.loads(docker('inspect', '--type', 'container', container))[0]
    if not info['State']['Running']:
        raise ValueError('Hermes container is not running.')
    host = info['Name'].lstrip('/')
    if container != host or not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?', host):
        raise ValueError('Use the exact Docker container name, not its ID.')
    if not state.startswith('/') or not any(m['Destination'] == state and m.get('RW') for m in info.get('Mounts', [])):
        raise ValueError('Select the mounted writable Hermes state directory (default /opt/data).')
    network = NETWORKS[interface]
    details = json.loads(docker('network', 'inspect', network))[0]
    if not details.get('Internal'):
        raise ValueError(f'Expected private internal network {network}.')
    if network not in info['NetworkSettings']['Networks']:
        docker('network', 'connect', '--alias', host, network, host)
    env = dict(item.split('=', 1) for item in info['Config'].get('Env', []) if '=' in item)
    uid, gid = env.get('HERMES_UID', ''), env.get('HERMES_GID', '')
    user = ['--user', f'{uid}:{gid}'] if uid.isdecimal() and gid.isdecimal() else ['--user', 'hermes']
    runtime = ['exec', '-i', *user, '-w', '/opt/hermes', '-e', f'HOME={state}', '-e', f'HERMES_HOME={state}', host]
    source = Path(__file__).read_text()
    result = json.loads(docker(*runtime, '/opt/hermes/.venv/bin/python', '-c', source,
                               '--configure-in-container', interface, state, payload=json.dumps(payload)))
    if interface == 'mcp':
        if type(result.get('tools')) is not int or result['tools'] < len(REQUIRED_TOOLS):
            raise ValueError('Invalid MCP probe result.')
        print(f'MCP wire probe: PASS ({result["tools"]} tools, read-only display probe).')
        # The native CLI loads the persisted config and .env, not the supplied probe token.
        # Do not print its output: it may contain headers or configuration details.
        try:
            output = docker(*runtime, 'hermes', 'mcp', 'test', MCP_SERVER)
        except ValueError as exc:
            raise ValueError(f'Hermes MCP client probe failed; configuration saved. {exc}') from None
        plain = re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]', '', output)
        discovered = {line.split()[0] for line in plain.splitlines() if line.strip()}
        if not REQUIRED_TOOLS <= discovered:
            # Hermes CLI lists original tool names; a successful connection alone may expose no tools.
            raise ValueError('Hermes MCP client probe did not discover all required tools; configuration saved.')
        print(f'Hermes MCP client: PASS ({host}; required tools discovered). Open a new agent session.')
    else:
        if not re.fullmatch(TOKEN, result['key']) or not 1 <= int(result['port']) <= 65535:
            raise ValueError('Invalid gateway configuration returned by agent.')
        values = {prefix+'HOST': host, prefix+'PORT': str(result['port']), prefix+'MODEL': 'hermes-agent',
                  prefix+'KEY': result['key'], prefix+'REPLY_MODE': mode}
        private_write(settings, update_env(old_settings, values))
        print(f'Hermes Chat Gateway configured: {host} ({mode}).')
        print('Readiness: PENDING. Start/reload the Hermes gateway, apply Explain settings, then run hermes-connect chat-check.')
    print(f'Keep {network} in the Hermes Compose configuration for container recreation.')


def check_chat(root):
    path = root / 'private/settings.env'
    if not path.is_file() or path.is_symlink():
        raise ValueError('Configure Chat Gateway first.')
    settings = path.read_text()
    prefix = 'NEON_EXPLAIN_AGENT_'
    values = {name: literal(settings, prefix + name) for name in ('HOST', 'PORT', 'MODEL', 'KEY', 'REPLY_MODE')}
    if not all(values.values()):
        raise ValueError('Configure Chat Gateway first.')
    app = find_container('neon-explain', 'app')
    source = """import json, sys
from neon_explain import chat
expected = json.load(sys.stdin)
if chat.gateway() != (expected['HOST'], int(expected['PORT']), expected['MODEL'], expected['KEY']) or chat.reply_mode() != expected['REPLY_MODE']:
    sys.exit('Running app configuration differs; apply Explain settings.')
chat.check_gateway()
print('PASS')
"""
    try:
        result = docker('exec', '-i', app, 'python', '-c', source, payload=json.dumps(values))
    except ValueError:
        raise ValueError('Chat Gateway readiness failed. Check that Hermes gateway is running and Explain settings are applied.') from None
    if result != 'PASS':
        raise ValueError('Unexpected Chat Gateway probe result.')
    print(f'Chat Gateway: PASS ({values["REPLY_MODE"]}; authenticated model discovery from running Explain).')
    print('Agent behaviour still requires a live chat request.')


def main():
    if len(sys.argv) == 4 and sys.argv[1] == '--configure-in-container':
        try:
            result = remote_config(Path(sys.argv[3]), sys.argv[2], **json.load(sys.stdin))
        except Exception as exc:
            print(FAILURE_PREFIX + remote_failure(exc), file=sys.stderr)
            sys.exit(1)
        print(json.dumps(result))
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('interface', choices=('mcp', 'chat', 'chat-check'))
    parser.add_argument('container', nargs='?', help='Exact running Hermes container name; auto-discovered by default.')
    parser.add_argument('--state', default='/opt/data')
    parser.add_argument('--reply-mode', choices=('dialogue', 'commands'))
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    if args.interface != 'chat' and args.reply_mode:
        parser.error('--reply-mode is for chat only.')
    if args.interface == 'chat-check':
        if args.container or args.state != '/opt/data':
            parser.error('chat-check probes the running Explain app; no Hermes container argument needed.')
        check_chat(root)
    else:
        connect(root, args.interface, args.container, args.state, args.reply_mode)


if __name__ == '__main__':
    try:
        main()
    except ValueError as exc:
        sys.exit(str(exc) if type(exc) is ValueError else 'Agent connection failed; check configuration.')
    except (OSError, KeyError, IndexError, TypeError, ImportError):
        sys.exit('Agent connection failed; check Docker, state directory and agent configuration.')
