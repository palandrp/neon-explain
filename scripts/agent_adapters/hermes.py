"""Configure network and API access for a running Hermes container."""
import argparse
import http.client
import ipaddress
from io import StringIO
import json
import os
from pathlib import Path
import re
import secrets
import signal
import socket
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

TOKEN = r'[A-Za-z0-9._~-]{32,256}'
MODEL = r'[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,199}'
HOST = r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*'
GATEWAY_STAGES = {'DNS/TCP connection', 'sending model discovery request',
                  'waiting for response headers', 'reading model discovery response'}
GATEWAY_CODES = {'DNS_FAILURE', 'CONNECTION_REFUSED', 'NETWORK_FAILURE', 'TIMEOUT',
                 'INVALID_JSON', 'INVALID_RESPONSE_SHAPE', 'RESPONSE_TOO_LARGE',
                 'MODEL_UNAVAILABLE', 'MODEL_AMBIGUOUS', 'REMOTE_DISCONNECTED',
                 'CONNECTION_RESET', 'INVALID_HTTP_RESPONSE', 'UNEXPECTED_FAILURE',
                 'IO_FAILURE', 'PASS'}
CONFIG_FIELDS = ('HOST', 'PORT', 'MODEL', 'KEY', 'REPLY_MODE')
ASSIGNMENT = re.compile(r'^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$')
NETWORKS = {'mcp': 'neon-explain-agent', 'chat': 'neon-explain-chat'}
MCP_URL = 'http://neon-explain-mcp:8090/mcp'
MCP_SERVER = 'neon_explain'
REQUIRED_TOOLS = {'get_schema', 'get_visual_capabilities', 'search_explanations',
                  'get_explanation', 'get_display', 'validate_explanation',
                  'save_explanation', 'promote_to_english', 'show_explanation'}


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
    'Invalid API_SERVER_MODEL_NAME.': 'GATEWAY_MODEL_INVALID',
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
    'HERMES_YAML_MISSING', 'REMOTE_DISCONNECTED', 'CONNECTION_RESET', 'INVALID_HTTP_RESPONSE',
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
    if isinstance(exc, http.client.RemoteDisconnected):
        return 'REMOTE_DISCONNECTED'
    if isinstance(exc, ConnectionResetError):
        return 'CONNECTION_RESET'
    if isinstance(exc, http.client.HTTPException):
        return 'INVALID_HTTP_RESPONSE'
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
    return sorted(names)


def gateway_result(stage, code, **extra):
    return {'stage': stage, 'code': code, **extra}


def gateway_deadline(*_args):
    raise TimeoutError('Gateway probe deadline exceeded.')


def probe_gateway(host, port, key, preferred_model, *, strict=False):
    """Model discovery from this network namespace. Never emit response bodies."""
    stage = 'DNS/TCP connection'
    conn = http.client.HTTPConnection(host, int(port), timeout=5)
    previous = signal.signal(signal.SIGALRM, gateway_deadline)
    signal.setitimer(signal.ITIMER_REAL, 8)
    try:
        conn.connect()
        stage = 'sending model discovery request'
        conn.request('GET', '/v1/models', headers={'Authorization': 'Bearer ' + key})
        stage = 'waiting for response headers'
        response = conn.getresponse()
        if response.status != 200:
            return gateway_result(stage, f'HTTP_{response.status}')
        stage = 'reading model discovery response'
        raw = response.read(256 * 1024 + 1)
        if len(raw) > 256 * 1024:
            return gateway_result(stage, 'RESPONSE_TOO_LARGE')
        data = json.loads(raw)['data']
        if not isinstance(data, list) or not all(isinstance(item, dict) and
                isinstance(item.get('id'), str) and re.fullmatch(MODEL, item['id']) for item in data):
            return gateway_result(stage, 'INVALID_RESPONSE_SHAPE')
        models = {item['id'] for item in data}
        primary = {item['id'] for item in data if 'parent' in item and item['parent'] is None}
        # Prefer the configured alias, otherwise use the advertised primary model
        # (Hermes may advertise a profile-specific name). Never guess a route.
        if preferred_model in models:
            model = preferred_model
        elif strict:
            return gateway_result(stage, 'MODEL_UNAVAILABLE')
        elif len(primary) == 1:
            model = next(iter(primary))
        elif len(models) == 1:
            model = next(iter(models))
        else:
            return gateway_result(stage, 'MODEL_AMBIGUOUS' if models else 'MODEL_UNAVAILABLE')
        return gateway_result(stage, 'PASS', model=model)
    except Exception as exc:
        return gateway_result(stage, failure_code(exc))
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)
        conn.close()


def gateway_probe_text(result):
    """Validate the diagnostic envelope before printing anything from Docker."""
    if not isinstance(result, dict):
        raise ValueError('Invalid gateway probe result.')
    stage, code = result.get('stage'), result.get('code')
    if not isinstance(stage, str) or stage not in GATEWAY_STAGES or not isinstance(code, str) or (
            code not in GATEWAY_CODES | FAILURE_CODES and not re.fullmatch(r'HTTP_[1-5][0-9]{2}', code)):
        raise ValueError('Invalid gateway probe result.')
    return f'{code} ({stage})'


def gateway_model(result):
    if result['code'] != 'PASS':
        return None
    model = result.get('model')
    if not isinstance(model, str) or not re.fullmatch(MODEL, model):
        raise ValueError('Invalid gateway model returned by agent.')
    return model


def configure_chat(envfile, old_env, host=None, preferred_model=None):
    # A container-level credential/port is authoritative over the state file.
    # Reuse it instead of generating a conflicting credential.
    def setting(name, default=''):
        return os.environ[name] if name in os.environ else literal(old_env, name, default)

    key = setting('API_SERVER_KEY') or secrets.token_urlsafe(48)
    port = setting('API_SERVER_PORT', '8642')
    model = preferred_model or setting('API_SERVER_MODEL_NAME') or 'hermes-agent'
    if not re.fullmatch(TOKEN, key):
        raise ValueError('Existing API_SERVER_KEY does not meet Explain gateway requirements.')
    if not re.fullmatch(r'[0-9]{1,5}', port) or not 1 <= int(port) <= 65535:
        raise ValueError('Invalid API_SERVER_PORT.')
    if not re.fullmatch(MODEL, model):
        raise ValueError('Invalid API_SERVER_MODEL_NAME.')
    result = {'key': key, 'port': port, 'model': model}
    if host:
        network = probe_gateway(host, port, key, model)
        result['network'] = network
        if network['code'] == 'PASS':
            # Already accessible with the existing credential; no Hermes writes
            # or restart are necessary to attach Explain to the running gateway.
            result['model'] = gateway_model(network)
            result['configured'] = False
            return result
        loopback = probe_gateway('127.0.0.1', port, key, model)
        result['loopback'] = loopback
        if loopback['code'] == 'PASS':
            result['model'] = gateway_model(loopback)
    enabled = os.environ.get('API_SERVER_ENABLED', 'true')
    if enabled.lower() not in ('true', '1', 'yes', 'on'):
        return dict(result, configuration_error='GATEWAY_DISABLED_OVERRIDE')
    if os.environ.get('API_SERVER_HOST', '0.0.0.0') != '0.0.0.0':
        return dict(result, configuration_error='GATEWAY_BIND_OVERRIDE')
    values = dict(API_SERVER_ENABLED=enabled, API_SERVER_HOST='0.0.0.0',
                  API_SERVER_PORT=port, API_SERVER_KEY=key)
    verify_environment(values)
    private_write(envfile, update_env(old_env, values))
    result['configured'] = True
    return result


def remote_config(state, interface, token=None, host=None, preferred_model=None):
    # Execute as the Hermes runtime user, in its own Python environment.
    envfile = state / '.env'
    if envfile.is_symlink() or (envfile.exists() and not envfile.is_file()):
        raise ValueError('Expected regular Hermes .env file.')
    old_env = envfile.read_text() if envfile.exists() else ''
    if interface == 'chat':
        return configure_chat(envfile, old_env, host, preferred_model)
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
             'keepalive_interval': 15, 'platform_fast_recovery': True,
             'headers': {'Authorization': 'Bearer ${NEON_EXPLAIN_MCP_TOKEN}'}}
    tools = probe_mcp(token)
    if servers.get(MCP_SERVER) != entry:
        servers[MCP_SERVER] = entry
        output = StringIO()
        editor.dump(data, output)
        private_write(config, output.getvalue())
    private_write(envfile, new_env)
    return {'tools': tools}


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


def checked_names(values):
    if (not isinstance(values, list) or not values or
            any(not isinstance(n, str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,128}', n) for n in values)
            or len(set(values)) != len(values)):
        raise ValueError('Invalid MCP tool list.')
    return set(values)


def save_mcp_snapshot(root, host, state, names):
    # No token, configuration body or tool arguments in the deployment snapshot.
    data = {'container': host, 'state': state, 'tools': sorted(names)}
    private_write(root / 'private/hermes-mcp.json', json.dumps(data, sort_keys=True) + '\n')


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
    if interface == 'chat':
        # Probe the private interface itself, not a hostname that may resolve to
        # a different interface via /etc/hosts or another attached network.
        attached = json.loads(docker('inspect', '--type', 'container', host))[0]
        endpoint = attached['NetworkSettings']['Networks'].get(network, {})
        try:
            address = str(ipaddress.ip_address(endpoint.get('IPAddress') or endpoint.get('GlobalIPv6Address')))
        except ValueError:
            raise ValueError('Hermes has no assigned address on neon-explain-chat.') from None
        payload = {'host': address, 'preferred_model': literal(old_settings, prefix + 'MODEL') or None}
    source = Path(__file__).read_text()
    result = json.loads(docker(*runtime, '/opt/hermes/.venv/bin/python', '-c', source,
                               '--configure-in-container', interface, state, payload=json.dumps(payload)))
    if interface == 'mcp':
        names = checked_names(result.get('tools'))
        if not REQUIRED_TOOLS <= names:
            raise ValueError('Invalid MCP probe result.')
        print(f'MCP wire probe: PASS ({len(names)} tools, read-only display probe).')
        # The native CLI loads the persisted config and .env, not the supplied probe token.
        # Do not print its output: it may contain headers or configuration details.
        try:
            output = docker(*runtime, 'hermes', 'mcp', 'test', MCP_SERVER)
        except ValueError as exc:
            raise ValueError(f'Hermes MCP client probe failed; configuration saved. {exc}') from None
        plain = re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]', '', output)
        discovered = {line.split()[0] for line in plain.splitlines() if line.strip()}
        if not names <= discovered:
            # Hermes CLI lists original tool names; a successful connection alone may expose no tools.
            raise ValueError('Hermes MCP client probe did not discover all required tools; configuration saved.')
        save_mcp_snapshot(root, host, state, names)
        print(f'Hermes MCP client: PASS ({host}; required tools discovered). Open a new agent session.')
    else:
        if (not re.fullmatch(TOKEN, result['key']) or not 1 <= int(result['port']) <= 65535 or
                not re.fullmatch(MODEL, result['model'])):
            raise ValueError('Invalid gateway configuration returned by agent.')
        values = {prefix+'HOST': host, prefix+'PORT': str(result['port']), prefix+'MODEL': result['model'],
                  prefix+'KEY': result['key'], prefix+'REPLY_MODE': mode}
        network_result = result['network']
        network_text = gateway_probe_text(network_result)
        loopback = result.get('loopback')
        loopback_text = gateway_probe_text(loopback) if loopback is not None else None
        print(f'Hermes Chat Gateway target: {host}:{result["port"]} ({mode}).')
        print('Hermes private-interface probe: ' + network_text)
        if loopback_text is not None:
            print('Hermes loopback probe: ' + loopback_text)
            if loopback['code'] == 'PASS':
                print('The gateway answers on loopback but not on its private Docker address. Check listener binding.')
        if result.get('configuration_error'):
            messages = {'GATEWAY_DISABLED_OVERRIDE': 'Container environment prevents enabling the API server.',
                        'GATEWAY_BIND_OVERRIDE': 'Container environment prevents binding the API server to all interfaces.'}
            raise ValueError(messages.get(result['configuration_error'], 'Invalid gateway configuration result.') +
                             ' Reconcile the Hermes Compose environment first; Explain settings were not changed.')
        private_write(settings, update_env(old_settings, values))
        print('Hermes Chat Gateway configured.')
        if network_result['code'] == 'PASS':
            print('Hermes listener: ready; existing gateway configuration left unchanged.')
            print('Readiness: PENDING app check. Run hermes-connect chat-apply to apply saved Explain settings and check readiness.')
        else:
            print('Readiness: PENDING. Hermes settings saved; check the probe above, start/reload the gateway if needed, then run hermes-connect chat-apply.')
            print(gateway_hint(network_result['code']))
    print(f'Keep {network} in the Hermes Compose configuration for container recreation.')


def gateway_hint(code):
    if code in ('HTTP_401', 'HTTP_403'):
        return 'Gateway rejected authentication. Check the effective API_SERVER_KEY and reload the gateway if credentials changed.'
    if code == 'DNS_FAILURE':
        return 'Check Docker DNS and attachment of both containers to neon-explain-chat.'
    if code == 'CONNECTION_REFUSED':
        return 'Check that the API server listens on the configured port and is bound to a non-loopback address.'
    if code == 'TIMEOUT':
        return 'Check the listener, Docker networking and gateway responsiveness.'
    if code in ('MODEL_UNAVAILABLE', 'MODEL_AMBIGUOUS'):
        return 'Check the model alias advertised by the gateway; reconnect after correcting it.'
    if code.startswith('HTTP_'):
        return 'Check the gateway HTTP API and its status.'
    return 'Check the gateway listener and model discovery protocol.'


def remote_check_chat(expected):
    """Check the actual running app configuration and its native bridge probe."""
    from neon_explain import chat
    if os.getenv('PUBLIC_URL', '').strip():
        return {'status': 'PUBLIC_MODE'}
    config = chat.gateway()
    if config is None or chat.reply_mode() is None:
        probe = probe_gateway(expected['HOST'], expected['PORT'], expected['KEY'], expected['MODEL'], strict=True)
        return {'status': 'INVALID_RUNTIME_CONFIGURATION', 'preflight': probe}
    wanted = (expected['HOST'], int(expected['PORT']), expected['MODEL'], expected['KEY'], expected['REPLY_MODE'])
    mismatches = [field for field, actual, desired in zip(CONFIG_FIELDS, (*config, chat.reply_mode()), wanted)
                  if actual != desired]
    if mismatches:
        # Test saved settings independently, without changing the actual running
        # app configuration. A passing preflight is not readiness.
        probe = probe_gateway(expected['HOST'], expected['PORT'], expected['KEY'], expected['MODEL'], strict=True)
        return {'status': 'CONFIGURATION_MISMATCH', 'fields': mismatches, 'preflight': probe}

    stage = 'DNS/TCP connection'
    def notify(value):
        nonlocal stage
        stage = value

    previous = signal.signal(signal.SIGALRM, gateway_deadline)
    signal.setitimer(signal.ITIMER_REAL, 12)
    try:
        chat.check_gateway(notify=notify)
        return {'status': 'PROBE', **gateway_result(stage, 'PASS')}
    except chat.ChatError as exc:
        if exc.__cause__ is not None:
            code = failure_code(exc.__cause__)
        elif match := re.fullmatch(r'Gateway model discovery rejected \(HTTP ([1-5][0-9]{2})\).', str(exc)):
            code = 'HTTP_' + match[1]
        elif str(exc) == 'Configured gateway model is unavailable.':
            code = 'MODEL_UNAVAILABLE'
        else:
            code = 'UNEXPECTED_FAILURE'
        return {'status': 'PROBE', **gateway_result(stage, code)}
    except Exception as exc:
        return {'status': 'PROBE', **gateway_result(stage, failure_code(exc))}
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def saved_chat_settings(root):
    path = root / 'private/settings.env'
    if not path.is_file() or path.is_symlink():
        raise ValueError('Configure Chat Gateway first.')
    settings = path.read_text()
    prefix = 'NEON_EXPLAIN_AGENT_'
    values = {name: literal(settings, prefix + name) for name in CONFIG_FIELDS}
    if not all(values.values()):
        raise ValueError('Configure Chat Gateway first.')
    if (not re.fullmatch(TOKEN, values['KEY']) or len(values['HOST']) > 253 or not re.fullmatch(HOST, values['HOST']) or
            not re.fullmatch(r'[0-9]{1,5}', values['PORT']) or not 1 <= int(values['PORT']) <= 65535 or
            not re.fullmatch(MODEL, values['MODEL']) or values['REPLY_MODE'] not in ('commands', 'dialogue')):
        raise ValueError('Invalid saved Chat Gateway configuration. Run hermes-connect chat.')
    return values


def app_chat_request(values, command):
    app = find_container('neon-explain', 'app')
    print(f'Chat Gateway target: {values["HOST"]}:{values["PORT"]} ({values["REPLY_MODE"]}) from running Explain.')
    try:
        result = json.loads(docker('exec', '-i', app, 'python', '-c', Path(__file__).read_text(),
                                   command, payload=json.dumps(values)))
    except ValueError as exc:
        # docker() exposes only fixed messages, never subprocess output.
        if type(exc) is json.JSONDecodeError:
            raise ValueError('Invalid Chat Gateway diagnostic response from Explain.') from None
        raise ValueError(f'Chat Gateway check could not run in Explain: {exc}') from None
    if not isinstance(result, dict):
        raise ValueError('Invalid Chat Gateway diagnostic response from Explain.')
    return result


def check_chat(root):
    values = saved_chat_settings(root)
    result = app_chat_request(values, '--check-chat-in-container')
    status = result.get('status')
    if status == 'PUBLIC_MODE':
        raise ValueError('Chat Gateway: disabled (public access mode).')
    if status == 'INVALID_RUNTIME_CONFIGURATION':
        preflight = result.get('preflight')
        print('Saved endpoint probe from running Explain: ' + gateway_probe_text(preflight))
        if preflight['code'] != 'PASS':
            print(gateway_hint(preflight['code']))
        raise ValueError('Chat Gateway: invalid or missing running app configuration. Apply Explain settings and retry.')
    if status == 'CONFIGURATION_MISMATCH':
        fields = result.get('fields')
        if not isinstance(fields, list) or not fields or any(field not in CONFIG_FIELDS for field in fields):
            raise ValueError('Invalid Chat Gateway diagnostic response from Explain.')
        preflight = result.get('preflight')
        detail = gateway_probe_text(preflight)
        print('Saved endpoint probe from running Explain: ' + detail)
        if preflight['code'] != 'PASS':
            print(gateway_hint(preflight['code']))
        raise ValueError('Chat Gateway: running app configuration differs from saved settings (' +
                         ', '.join(fields) + '). Apply Explain settings and retry.')
    if status == 'CHECK_HELPER_FAILURE':
        raise ValueError('Chat Gateway diagnostic helper failed before model discovery. Check the running Explain image.')
    if status != 'PROBE':
        raise ValueError('Invalid Chat Gateway diagnostic response from Explain.')
    detail = gateway_probe_text(result)
    if result['code'] != 'PASS':
        raise ValueError('Chat Gateway: FAIL — ' + detail + '. ' + gateway_hint(result['code']))
    print(f'Chat Gateway: PASS ({values["REPLY_MODE"]}; authenticated model discovery from running Explain).')
    print('Agent behaviour still requires a live chat request.')


def remote_prepare_chat(expected):
    """Compare saved settings even in public mode, without enabling public chat."""
    from neon_explain import chat
    public = bool(os.getenv('PUBLIC_URL', '').strip())
    config = chat.gateway()
    wanted = (expected['HOST'], int(expected['PORT']), expected['MODEL'], expected['KEY'], expected['REPLY_MODE'])
    if config is None or chat.reply_mode() is None:
        fields = list(CONFIG_FIELDS)
    else:
        fields = [field for field, actual, desired in zip(CONFIG_FIELDS, (*config, chat.reply_mode()), wanted)
                  if actual != desired]
    result = {'status': 'MISMATCH' if fields else 'MATCH', 'fields': fields, 'public': public}
    if fields and not public:
        result['preflight'] = probe_gateway(expected['HOST'], expected['PORT'], expected['KEY'],
                                           expected['MODEL'], strict=True)
    return result


def prepare_chat(values):
    result = app_chat_request(values, '--prepare-chat-in-container')
    fields = result.get('fields')
    status = result.get('status')
    if (status not in ('MATCH', 'MISMATCH') or type(result.get('public')) is not bool or
            not isinstance(fields, list) or any(field not in CONFIG_FIELDS for field in fields) or
            bool(fields) != (status == 'MISMATCH')):
        raise ValueError('Invalid Explain settings comparison result.')
    return result


def apply_chat(root):
    """Apply only when the saved gateway configuration differs from the live app."""
    values = saved_chat_settings(root)
    before = prepare_chat(values)
    if before['status'] == 'MATCH':
        print('Chat Gateway settings already applied; no container recreation needed.')
    else:
        print('Chat Gateway settings differ: ' + ', '.join(before['fields']) + '.')
        if not before['public']:
            probe = before.get('preflight')
            print('Saved endpoint probe from running Explain: ' + gateway_probe_text(probe))
            if probe['code'] != 'PASS':
                raise ValueError('Saved endpoint is not ready. Application was not recreated. ' + gateway_hint(probe['code']))
        # This lifecycle path preserves the live publication mode and leaves the
        # independent MCP container alone. It does not build or restart Hermes.
        print('Applying saved settings without rebuilding Explain...', flush=True)
        result = subprocess.run(['bash', str(root / 'scripts/update.sh'), '--settings-only'], cwd=root)
        if result.returncode:
            raise ValueError('Explain settings apply failed. Check the lifecycle diagnostics above.')
        if saved_chat_settings(root) != values:
            raise ValueError('Saved Chat Gateway settings changed during apply; reconcile and retry.')
        after = prepare_chat(values)
        if after['status'] != 'MATCH' or after['public'] != before['public']:
            raise ValueError('Running Explain settings or access mode do not match the expected configuration.')
        print('Chat Gateway settings applied.')
    if before['public']:
        print('Chat Gateway: disabled (public access mode preserved).')
        return
    check_chat(root)


def main():
    if sys.argv[1:] in (['--check-chat-in-container'], ['--prepare-chat-in-container']):
        try:
            helper = remote_prepare_chat if sys.argv[1] == '--prepare-chat-in-container' else remote_check_chat
            result = helper(json.load(sys.stdin))
        except Exception:
            result = {'status': 'CHECK_HELPER_FAILURE'}
        print(json.dumps(result))
        return
    if len(sys.argv) == 4 and sys.argv[1] == '--configure-in-container':
        try:
            result = remote_config(Path(sys.argv[3]), sys.argv[2], **json.load(sys.stdin))
        except Exception as exc:
            print(FAILURE_PREFIX + remote_failure(exc), file=sys.stderr)
            sys.exit(1)
        print(json.dumps(result))
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('interface', choices=('mcp', 'chat', 'chat-check', 'chat-apply'))
    parser.add_argument('container', nargs='?', help='Exact running Hermes container name; auto-discovered by default.')
    parser.add_argument('--state', default='/opt/data')
    parser.add_argument('--reply-mode', choices=('dialogue', 'commands'))
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    if args.interface != 'chat' and args.reply_mode:
        parser.error('--reply-mode is for chat only.')
    if args.interface in ('chat-check', 'chat-apply'):
        if args.container or args.state != '/opt/data':
            parser.error(f'{args.interface} uses the running Explain app; no Hermes container argument needed.')
        if args.interface == 'chat-apply':
            apply_chat(root)
        else:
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
