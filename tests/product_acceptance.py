"""Exercise the installed Explain/Core image with disposable data and real HTTP/MCP listeners."""
import copy
from contextlib import ExitStack, contextmanager
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time


HTTP_PORT = 18096
MCP_PORT = 18090
ORIGIN = f'http://127.0.0.1:{HTTP_PORT}'
IDENT = 'acceptance-fixture'
TOKEN = secrets.token_urlsafe(48)
PASSWORD = secrets.token_urlsafe(32)


def request(port, method, path, *, body=None, headers=None, status=200, raw=False):
    conn = HTTPConnection('127.0.0.1', port, timeout=5)
    try:
        h = dict(headers or {})
        payload = None
        if body is not None:
            h['Content-Type'] = 'application/json'
            payload = json.dumps(body).encode('utf-8')
        conn.request(method, path, body=payload, headers=h)
        response = conn.getresponse()
        data = response.read()
        assert response.status == status, (method, path, response.status, status)
        return (data if raw else json.loads(data) if data else None), dict(response.getheaders())
    finally:
        conn.close()


def http(path, cookie='', *, body=None, status=200, csrf='', raw=False):
    headers = {'Origin': ORIGIN}
    if cookie:
        headers['Cookie'] = cookie
    if csrf:
        headers['X-CSRF-Token'] = csrf
    return request(HTTP_PORT, 'GET' if body is None else 'POST', path,
                   body=body, headers=headers, status=status, raw=raw)


def login(role):
    _, headers = http('/api/login', body={'email': role + '@example.invalid', 'password': PASSWORD})
    cookie = headers['Set-Cookie'].split(';', 1)[0]
    session, _ = http('/api/session', cookie)
    assert session['user']['role'] == role
    return cookie, session['user']['csrf']


def rpc(method, params=None, *, token=TOKEN, status=200):
    result, _ = request(MCP_PORT, 'POST', '/mcp', status=status,
                        body={'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params or {}},
                        headers={'Authorization': 'Bearer ' + token,
                                 'Accept': 'application/json, text/event-stream',
                                 'MCP-Protocol-Version': '2025-11-25'}, raw=status != 200)
    if status != 200:
        return None
    assert result['id'] == 1 and 'error' not in result, method
    return result['result']


def call(name, arguments=None, *, error=False):
    result = rpc('tools/call', {'name': name, 'arguments': arguments or {}})
    assert result['isError'] is error, (name, 'unexpected tool result')
    if error:
        assert 'Internal tool failure' not in result['content'][0]['text'], name
        return None
    return json.loads(result['content'][0]['text'])


@contextmanager
def service(module, env, probe):
    # Logs contain only generated fixture data; retain a bounded tail on failure.
    with tempfile.TemporaryFile(mode='w+b') as log:
        proc = subprocess.Popen([sys.executable, '-m', module], env=env,
                                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + 15
            while True:
                if proc.poll() is not None:
                    raise RuntimeError(f'{module} exited before readiness')
                try:
                    probe()
                    break
                except (OSError, HTTPException):
                    if time.monotonic() >= deadline:
                        raise RuntimeError(f'{module} readiness timeout') from None
                    time.sleep(.1)
            yield
        except BaseException:
            log.seek(max(0, os.fstat(log.fileno()).st_size - 6000))
            print(log.read().decode('utf-8', errors='replace'), file=sys.stderr)
            raise
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)


def run_cli(module, args, env, data=None):
    subprocess.run([sys.executable, '-m', module, *args], env=env, input=data,
                   text=True, check=True, timeout=30)


def main():
    if not __debug__:
        raise SystemExit('Do not run acceptance with Python optimization enabled.')
    if sys.argv[1:] != ['--disposable']:
        raise SystemExit('Use the isolated Docker command in docs/product-acceptance.md.')
    with tempfile.TemporaryDirectory(prefix='neon-product-acceptance-') as tmp:
        # Never read private deployment settings, existing data, or credentials.
        env = {k: v for k, v in os.environ.items()
               if k in ('PATH', 'PYTHONPATH', 'LANG', 'LC_ALL', 'TZ', 'NEON_PRODUCT_STATIC')}
        env.update(NEON_PRODUCT='neon_explain.product', DATA_DIR=str(Path(tmp)/'data'),
                   LOCAL_URL=ORIGIN, PUBLIC_URL='', PORT=str(HTTP_PORT), PUBLIC_PROXY_PORT='0',
                   MCP_PORT=str(MCP_PORT), MCP_ALLOWED_HOSTS=f'127.0.0.1:{MCP_PORT}',
                   NEON_EXPLAIN_MCP_TOKEN=TOKEN, NEON_EXPLAIN_MCP_MODE='full',
                   PYTHONDONTWRITEBYTECODE='1', PYTHONUNBUFFERED='1')
        os.environ.clear()
        os.environ.update(env)
        from neon_core import db
        from neon_explain import catalog, __version__
        db.init()
        with db.transaction(True) as conn:
            for role in ('admin', 'viewer','manager'):
                conn.execute('INSERT INTO users(id,email,role,password) VALUES(?,?,?,?)',
                             (db.uid(), role+'@example.invalid', role, db.password_hash(PASSWORD)))
        source = {'schema_version': 1, 'id': IDENT, 'title': 'Acceptance fixture',
                  'subtitle': 'Local test only', 'language': 'en', 'tags': ['acceptance'],
                  'sources': [], 'tiles': [{'id': 'facts', 'title': 'Facts', 'type': 'list',
                  'span': 12, 'tone': 'cyan', 'items': [{'label': 'Queue', 'body': 'Ordered data', 'tone': 'neutral'}]}]}
        ru = copy.deepcopy(source)
        ru.update(id=IDENT+'--l10n--ru', title='Тестовый документ', language='ru',
                  translation={'source_id': IDENT, 'source_digest': catalog.digest(source)})
        bundle = '\n'.join(json.dumps(d, ensure_ascii=False) for d in (source, ru)) + '\n'
        run_cli('neon_explain.data_cli', ['--localizations', '--show'], env, bundle)
        run_cli('neon_explain.data_cli', ['--localizations', '--show'], env, bundle)
        print('Import and repeat import: PASS')
        web_probe = lambda: http('/healthz')
        mcp_probe = lambda: rpc('ping')
        with ExitStack() as stack:
            stack.enter_context(service('neon_core.web', env, web_probe))
            stack.enter_context(service('neon_explain.mcp_server', env, mcp_probe))
            _, headers = http('/', raw=True)
            csp = headers['Content-Security-Policy']
            assert "script-src 'self'" in csp and 'unsafe-eval' not in csp
            for path in ('/api/explain/display', '/api/explain/active', '/api/explain/catalog',
                         '/api/explain/document?id='+IDENT, '/api/state'):
                http(path, status=401)
            admin, admin_csrf = login('admin')
            viewer, viewer_csrf = login('viewer')
            manager, manager_csrf = login('manager')
            http('/api/users', admin)
            http('/api/users', viewer, status=403)
            http('/api/audit', viewer, status=403)
            http('/api/explain/chat', viewer, body={'messages': []}, csrf=viewer_csrf, status=403)
            http('/api/logout', admin, body={}, status=403)
            assert http('/api/explain/active', viewer)[0]['explanation']['document']==source
            rows = http('/api/explain/catalog?query=acceptance', viewer)[0]
            assert len(rows)==1 and set(rows[0]['languages'])=={'en','ru'}
            assert http('/api/explain/document?id='+ru['id'], viewer)[0]['document']==ru
            print('HTTP authorization, roles, CSP and localized catalog: PASS')
            rpc('ping', token='wrong', status=401)
            assert rpc('initialize', {'protocolVersion': '2025-11-25', 'capabilities': {},
                       'clientInfo': {'name': 'product-acceptance', 'version': '1'}})['serverInfo']['version']==__version__
            schema = call('get_schema')
            assert 'visual-first authoring' in schema['authoring_instructions']
            assert 'Set no target percentage for visual tiles' in schema['authoring_instructions']
            assert 'Test every arrow' in schema['authoring_instructions']
            assert 'Whole-sheet review' in call(schema['authoring_guide']['tool'], {'section': 'composition'})['guidance']
            assert 'Pass B' in call(schema['authoring_guide']['tool'], {'section': 'review'})['guidance']
            assert call('get_explanation', {'id': IDENT})['revision']==1
            assert call('validate_explanation', {'document': source})['valid']
            assert call('show_explanation', {'id': ru['id'], 'expected_revision': 1})['id']==ru['id']
            assert http('/api/explain/display', viewer)[0]['id']==ru['id']
            updated = copy.deepcopy(source)
            updated['title'] = 'Revised acceptance fixture'
            assert call('save_explanation', {'document': updated, 'expected_revision': 1})['revision']==2
            call('save_explanation', {'document': source, 'expected_revision': 1}, error=True)
            invalid = copy.deepcopy(updated)
            invalid['tiles'][0]['raw_html'] = '<script>invalid</script>'
            call('save_explanation', {'document': invalid, 'expected_revision': 2}, error=True)
            assert call('get_explanation', {'id': IDENT})['revision']==2
            assert next(x for x in call('get_explanation', {'id': IDENT})['localizations'] if x['id']==ru['id'])['stale']
            assert call('archive_explanation', {'id': ru['id'], 'expected_revision': 1})['revision']==2
            assert call('get_display')['id'] is None
            assert call('archive_explanation', {'id': IDENT, 'expected_revision': 2})['revision']==3
            assert not call('search_explanations', {'query': IDENT})
            assert call('restore_revision', {'id': IDENT, 'revision': 1, 'expected_revision': 3})['revision']==4
            assert call('restore_revision', {'id': ru['id'], 'revision': 1, 'expected_revision': 2})['revision']==3
            assert call('show_explanation', {'id': IDENT, 'expected_revision': 4})['id']==IDENT
            assert http('/api/explain/active', viewer)[0]['explanation']['document']==source
            assert http('/api/audit', admin)[0]
            print('MCP mutation, revision conflict, stale locale, archive and restore: PASS')
            # Use a second disposable family to exercise full deletion without changing
            # the fixture whose history is needed by the later backup/restore checks.
            purge_source=source|{'id':'purge-fixture'}
            purge_ru=ru|{'id':'purge-fixture--l10n--ru','translation':{
                'source_id':'purge-fixture','source_digest':catalog.digest(purge_source)}}
            for doc in (purge_source,purge_ru):
                assert call('save_explanation',{'document':doc,'expected_revision':None})['revision']==1
            payload={'id':purge_source['id'],'expected_revision':1,'permanent':True}
            for cookie,csrf in ((viewer,viewer_csrf),(manager,manager_csrf)):
                http('/api/explain/delete',cookie,body=payload,csrf=csrf,status=403)
                http('/api/explain/catalog?archived=1',cookie,status=403)
            http('/api/explain/delete',admin,body=payload,status=403)
            http('/api/explain/delete',manager,body=payload|{'permanent':False},csrf=manager_csrf)
            assert call('search_explanations',{'query':'purge-fixture'})==[]
            call('search_explanations',{'include_archived':True},error=True)
            call('search_archived_explanations',error=True)
            from neon_explain.agent_outcome import TurnJournal
            for role in ('admin','manager','viewer'):
                with db.transaction() as conn:
                    owner=conn.execute('SELECT id FROM users WHERE role=?',(role,)).fetchone()[0]
                journal=TurnJournal(db.transaction,db.audit,owner,None)
                journal.open()
                try:
                    found=call('search_archived_explanations',{'chat_turn':journal.id,'query':'purge-fixture'},error=role=='viewer')
                    if role!='viewer':
                        assert {row['id'] for row in found}=={purge_source['id'],purge_ru['id']}
                finally:
                    journal.finish()
                call('search_archived_explanations',{'chat_turn':journal.id},error=True)
            archived=http('/api/explain/catalog?archived=1&query=purge-fixture',admin)[0]
            assert len(archived)==1 and archived[0]['id']==purge_source['id']
            http('/api/explain/delete',admin,body=payload|{'expected_revision':2},csrf=admin_csrf)
            for doc in (purge_source,purge_ru):
                call('get_explanation',{'id':doc['id']},error=True)
                assert call('save_explanation',{'document':doc,'expected_revision':None})['revision']==1
            http('/api/explain/delete',admin,body=payload,csrf=admin_csrf)
            assert not http('/api/explain/catalog?archived=1&query=purge-fixture',admin)[0]
            print('Archive-only discovery, privileged purge and ID reuse: PASS')
            backup = db.backup()
            assert backup.is_file()
            call('clear_display')
            http('/api/logout', viewer, body={}, csrf=viewer_csrf)
            http('/api/explain/display', viewer, status=401)
        # Restore only after both processes stop. CLI must revoke saved sessions.
        run_cli('neon_core.cli', ['restore', str(backup)], env)
        run_cli('neon_core.cli', ['check'], env)
        with db.transaction() as conn:
            assert conn.execute('SELECT count(*) FROM sessions').fetchone()[0]==0
            assert catalog.display(conn)['id']==IDENT
            assert [x['revision'] for x in catalog.revisions(conn, IDENT)]==[4,3,2,1]
            assert catalog.get(conn, IDENT, 2)['document']==updated
        print('Backup, offline restore, history and session revocation: PASS')
        readonly = {**env, 'NEON_EXPLAIN_MCP_MODE': 'read-only'}
        with service('neon_core.web', env, web_probe), service('neon_explain.mcp_server', readonly, mcp_probe):
            http('/api/explain/display', admin, status=401)
            admin, admin_csrf = login('admin')
            assert http('/api/explain/active', admin)[0]['display']['revision']==4
            names = {x['name'] for x in rpc('tools/list')['tools']}
            assert 'get_display' in names and 'clear_display' not in names
            assert 'get_authoring_guide' in names
            assert call('get_authoring_guide', {'section': 'instructions'})['guidance']==schema['authoring_instructions']
            call('clear_display', error=True)
            assert call('get_display')['id']==IDENT
            http('/api/logout', admin, body={}, csrf=admin_csrf)
        print('Restart, read-only MCP and restored display: PASS')
    print('Product acceptance: PASS')


if __name__ == '__main__':
    main()
