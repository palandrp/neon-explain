"""Compare the current MCP listing with one stored Hermes API turn, without replaying it."""
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys


REQUIRED = ('get_display', 'get_explanation', 'get_schema', 'get_visual_capabilities',
            'validate_explanation', 'promote_to_english', 'save_explanation', 'show_explanation')
KNOWN = REQUIRED + ('get_authoring_guide', 'search_explanations', 'search_assets', 'get_asset',
                    'replace_tile', 'list_revisions', 'archive_explanation', 'restore_revision',
                    'clear_display', 'search_archived_explanations')
PREFIXES = ('mcp__neon_explain__', 'mcp_neon_explain_', '')


def fixed_name(value):
    if isinstance(value, dict):
        function = value.get('function', value)
        value = function.get('name') if isinstance(function, dict) else None
    if isinstance(value, str):
        for prefix in PREFIXES:
            if value.startswith(prefix) and value[len(prefix):] in KNOWN:
                return value[len(prefix):]
        if value in ('tool_search', 'search_tools', 'discover_tools'):
            return 'tool_discovery'
    return 'other'


def unpack(value):
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return None


def session_listing(db, session):
    try:
        row = db.execute('SELECT COALESCE(p.prompt,s.tool_names) FROM sessions s '
                         'LEFT JOIN system_prompts p ON p.hash=s.tool_names WHERE s.id=?', (session,)).fetchone()
    except sqlite3.OperationalError:
        row = db.execute('SELECT tool_names FROM sessions WHERE id=?', (session,)).fetchone()
    data = unpack(row[0]) if row else None
    if isinstance(data, dict):
        data = data.get('tools', data.get('names', list(data)))
    if not isinstance(data, list):
        return None
    names = {fixed_name(item) for item in data}
    return names if names.intersection(KNOWN) else None


def stored_turn(db, turn):
    db.execute('PRAGMA query_only=ON')
    # The browser's HTTP request ID is sent as chat_turn. Never select a nearby
    # session by time or expose raw message text, IDs, arguments or tool output.
    match = db.execute("SELECT session_id,id FROM messages WHERE role='user' "
                       "AND instr(content,?) AND instr(content,'chat_turn') ORDER BY id DESC LIMIT 2",
                       (turn,)).fetchall()
    if len(match) != 1:
        return {'history': 'ambiguous' if match else 'not_found'}
    session, start = match[0]
    names = session_listing(db, session)
    result = {'history':'matched', 'session_listing':'unknown' if names is None else
              {name: name in names for name in REQUIRED}}
    calls, returned = [], []
    for role, tool, raw in db.execute("SELECT role,tool_name,tool_calls FROM messages "
                                      "WHERE session_id=? AND id>? ORDER BY id LIMIT 256", (session, start)):
        if role == 'user':
            break
        if role == 'assistant':
            entries = unpack(raw)
            if isinstance(entries, list):
                calls.extend(fixed_name(entry) for entry in entries[:64])
        if role == 'tool':
            returned.append(fixed_name(tool))
    result.update(calls=calls[:64], tool_responses=returned[:64])
    return result


def live(port=8090):
    import http.client
    headers = {'Authorization': 'Bearer ' + os.environ['NEON_EXPLAIN_MCP_TOKEN'],
               'Content-Type':'application/json','Accept':'application/json, text/event-stream',
               'MCP-Protocol-Version':'2025-11-25'}
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=6)
    try:
        conn.request('POST','/mcp',json.dumps({'jsonrpc':'2.0','method':'tools/list','id':1,'params':{}}),headers)
        response = conn.getresponse()
        if response.status != 200:
            return {'http_status':response.status}
        tools = json.loads(response.read(1024*1024))['result']['tools']
        names = {t['name'] for t in tools}
        return {'count':len(names),'required':{n:n in names for n in REQUIRED}}
    finally:
        conn.close()


def check(command, source):
    try:
        p = subprocess.run(command, input=source, text=True, capture_output=True, timeout=25)
        if p.returncode == 0:
            return json.loads(p.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    return {'status':'unavailable'}


def main(args):
    if not 1 <= len(args) <= 2 or not re.fullmatch('[0-9a-f]{32}', args[0]):
        raise SystemExit('Usage: python3 scripts/agent-turn-check.py REQUEST_ID [HERMES_CONTAINER]')
    container = args[1] if len(args)>1 else 'hermes-agent-platform-hermes-1'
    if not re.fullmatch('[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}', container):
        raise SystemExit('Invalid container name.')
    source = Path(__file__).read_text(encoding='utf-8')
    os.chdir(Path(__file__).resolve().parents[1])
    os.environ['NEON_ROOT'] = os.getcwd()
    os.environ.setdefault('NEON_PORT','8096')
    current = check(['docker','compose','--profile','agent','exec','-T','mcp','python','-B','-','live'], source)
    stored = check(['docker','exec','-i','--user','hermes',container,
                    '/opt/hermes/.venv/bin/python','-B','-','history',args[0]],source)
    print(json.dumps({'mcp_now':current,'hermes_turn':stored},indent=2))


if __name__ == '__main__':
    if sys.argv[0] != '-':
        main(sys.argv[1:])
    elif sys.argv[1] == 'live':
        print(json.dumps(live()))
    else:
        with sqlite3.connect('file:/opt/data/state.db?mode=ro', uri=True, timeout=3) as db:
            print(json.dumps(stored_turn(db, sys.argv[2])))
