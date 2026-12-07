"""Configure network and API access for a running Hermes container."""
import argparse
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile
import urllib.request

TOKEN = r'[A-Za-z0-9._~-]{32,256}'
ASSIGNMENT = re.compile(r'^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$')
NETWORKS = ('neon-explain-agent', 'neon-explain-chat')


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


def remote_config(state, token):
    # Executed in Hermes' own Python environment (PyYAML is not a host dependency).
    import yaml
    if not re.fullmatch(TOKEN, token):
        raise ValueError('Invalid MCP token.')
    config, envfile = state/'config.yaml', state/'.env'
    if not config.is_file() or config.is_symlink() or envfile.is_symlink():
        raise ValueError('Expected existing Hermes config.yaml and regular .env in state directory.')
    old_yaml = config.read_text()
    data = yaml.safe_load(old_yaml)
    if not isinstance(data, dict):
        raise ValueError('Hermes config.yaml must contain a mapping.')
    servers = data.setdefault('mcp_servers', {})
    if not isinstance(servers, dict):
        raise ValueError('Hermes mcp_servers must contain a mapping.')
    old_env = envfile.read_text() if envfile.exists() else ''
    key = literal(old_env, 'API_SERVER_KEY') or secrets.token_urlsafe(48)
    port = literal(old_env, 'API_SERVER_PORT', '8642')
    if not re.fullmatch(TOKEN, key):
        raise ValueError('Existing API_SERVER_KEY does not meet Explain gateway requirements.')
    if not re.fullmatch(r'[0-9]{1,5}', port) or not 1 <= int(port) <= 65535:
        raise ValueError('Invalid API_SERVER_PORT.')
    values = dict(API_SERVER_ENABLED='true', API_SERVER_HOST='0.0.0.0', API_SERVER_PORT=port,
                  API_SERVER_KEY=key, NEON_EXPLAIN_MCP_TOKEN=token)
    # Process environment may override .env, so refuse conflicting injected settings.
    for name, value in values.items():
        if name in os.environ and os.environ[name] != value:
            raise ValueError(f'Container environment overrides {name}; reconcile it first.')
    new_env = update_env(old_env, values)
    entry = {'url':'http://neon-explain-mcp:8090/mcp', 'skip_preflight':True,
             'headers':{'Authorization':'Bearer ${NEON_EXPLAIN_MCP_TOKEN}'}}
    # Authenticate to MCP from the existing agent network before changing its configuration.
    req = urllib.request.Request(entry['url'], data=b'{"jsonrpc":"2.0","id":1,"method":"tools/list"}',
                                 headers={'Content-Type':'application/json', 'Accept':'application/json, text/event-stream',
                                          'Authorization':'Bearer '+token})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    with opener.open(req, timeout=8) as response:
        raw = response.read(256 * 1024 + 1)
        if len(raw) > 256 * 1024:
            raise ValueError('MCP discovery response exceeds limit.')
        result = json.loads(raw)
    if not {'get_explanation','show_explanation'} <= {t['name'] for t in result['result']['tools']}:
        raise ValueError('MCP endpoint does not expose Explain tools.')
    # Preserve other YAML values; serialization may change comments and formatting.
    if servers.get('neon_explain') != entry:
        servers['neon_explain'] = entry
        private_write(config, yaml.safe_dump(data, sort_keys=False, allow_unicode=True))
    private_write(envfile, new_env)
    return {'key':key,'port':port}


def docker(*args, payload=None):
    try:
        result = subprocess.run(['docker', *args], input=payload, text=True, capture_output=True, timeout=60)
    except subprocess.TimeoutExpired:
        raise ValueError('Docker command exceeded connection setup deadline.') from None
    if result.returncode:
        # Inspect/configuration output can contain credentials; never echo it.
        raise ValueError(f'Docker {args[0]} failed. Check the selected container, networks and configuration.')
    return result.stdout.strip()


def connect(root, container=None, state='/opt/data'):
    settings = root/'private/settings.env'
    if not settings.is_file() or settings.is_symlink():
        raise ValueError('Start Explain with --agent before connecting an external agent.')
    old_settings = settings.read_text()
    token = literal((root/'private/mcp.env').read_text(), 'NEON_EXPLAIN_MCP_TOKEN')
    if not re.fullmatch(TOKEN, token):
        raise ValueError('Invalid Explain MCP credential.')
    if not container:
        ids = docker('ps','-q','--filter','label=com.docker.compose.project=hermes-agent-platform',
                     '--filter','label=com.docker.compose.service=hermes').splitlines()
        if len(ids) != 1:
            raise ValueError('Select one running Hermes container explicitly.')
        container = ids[0]
    if container.startswith('-') or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', container):
        raise ValueError('Invalid Docker container identifier.')
    info = json.loads(docker('inspect','--type','container',container))[0]
    if not info['State']['Running']:
        raise ValueError('Hermes container is not running.')
    ident = info['Id']
    host = info['Name'].lstrip('/')
    if not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?',host):
        raise ValueError('Container name must be a DNS label for the chat gateway.')
    if not state.startswith('/') or not any(m['Destination'] == state and m.get('RW') for m in info.get('Mounts', [])):
        raise ValueError('Select the mounted writable Hermes state directory (default /opt/data).')
    for network in NETWORKS:
        details = json.loads(docker('network','inspect',network))[0]
        if not details.get('Internal'):
            raise ValueError(f'Expected private internal network {network}.')
    # Validate duplicate keys before attaching or changing external state.
    prefix = 'NEON_EXPLAIN_AGENT_'
    for name in ('HOST','PORT','MODEL','KEY'):
        literal(old_settings, prefix+name)
    attached = info['NetworkSettings']['Networks']
    for network in NETWORKS:
        if network not in attached:
            docker('network','connect','--alias',host,network,ident)
    env = dict(item.split('=',1) for item in info['Config'].get('Env',[]) if '=' in item)
    uid, gid = env.get('HERMES_UID',''), env.get('HERMES_GID','')
    user = ['--user',f'{uid}:{gid}'] if uid.isdecimal() and gid.isdecimal() else []
    # Code is passed as an argument; credentials are sent on stdin, never in argv.
    source = Path(__file__).read_text()
    result = json.loads(docker('exec','-i',*user,ident,'/opt/hermes/.venv/bin/python','-c',source,
                               '--configure-in-container',state,payload=json.dumps({'token':token})))
    if not re.fullmatch(TOKEN,result['key']) or not 1 <= int(result['port']) <= 65535:
        raise ValueError('Invalid gateway configuration returned by agent.')
    values = {prefix+'HOST':host, prefix+'PORT':str(result['port']), prefix+'MODEL':'hermes-agent', prefix+'KEY':result['key']}
    private_write(settings, update_env(old_settings,values))
    print(f'Hermes connection configured: {host}.')
    print('Reload the Hermes gateway configuration; run scripts/update.sh to apply Explain settings.')
    print('Network attachments are temporary; retain both networks in the external Compose project for container recreation.')


def main():
    if len(sys.argv) == 3 and sys.argv[1] == '--configure-in-container':
        print(json.dumps(remote_config(Path(sys.argv[2]), json.load(sys.stdin)['token'])))
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('container', nargs='?')
    parser.add_argument('state', nargs='?', default='/opt/data')
    args = parser.parse_args()
    connect(Path(__file__).resolve().parents[2], args.container, args.state)


if __name__ == '__main__':
    try:
        main()
    except ValueError as exc:
        # Remote output is captured; local ValueErrors use fixed messages.
        sys.exit(str(exc) if type(exc) is ValueError else 'Agent connection failed; check configuration.')
    except (OSError, KeyError, IndexError, TypeError, ImportError):
        sys.exit('Agent connection failed; check Docker, state directory and agent configuration.')
