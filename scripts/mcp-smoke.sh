#!/usr/bin/env bash
set -euo pipefail
export NEON_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
cd "$NEON_ROOT"
export NEON_PORT="${NEON_PORT:-8096}"
source core/scripts/common.sh
docker compose --profile agent exec -T mcp python - <<'PY'
import json, os, http.client
headers={'Content-Type':'application/json','Accept':'application/json, text/event-stream','Authorization':'Bearer '+os.environ['NEON_EXPLAIN_MCP_TOKEN'],'MCP-Protocol-Version':'2025-11-25'}
def rpc(method,params=None,notification=False):
    request={'jsonrpc':'2.0','method':method,'params':params or {}}
    if not notification:request['id']=1
    conn=http.client.HTTPConnection('127.0.0.1',8090,timeout=5)
    try:
        conn.request('POST','/mcp',body=json.dumps(request).encode(),headers=headers)
        response=conn.getresponse()
        if notification:assert response.status==202;return
        assert response.status==200,response.status
        d=json.load(response);assert 'error' not in d,d;return d['result']
    finally:conn.close()
print('Server:',rpc('initialize',{'protocolVersion':'2025-11-25','capabilities':{},'clientInfo':{'name':'smoke','version':'1'}})['serverInfo'])
rpc('notifications/initialized',notification=True)
names={t['name'] for t in rpc('tools/list')['tools']}
from neon_explain.mcp_server import permitted_tools, TOOL_SPECS
mode=os.getenv('NEON_EXPLAIN_MCP_MODE','full')
assert names==permitted_tools(mode),names
if mode=='read-only':
    for name,spec in TOOL_SPECS.items():
        if not spec[-1]:
            result=rpc('tools/call',{'name':name,'arguments':{}})
            assert result['isError'] is True,result
print('Tools:',', '.join(sorted(names)))
def call(name,args):
    result=rpc('tools/call',{'name':name,'arguments':args})
    assert result['isError'] is False,result
    return json.loads(result['content'][0]['text'])
assert call('search_assets',{'query':'rocket'})['items'][0]['id']=='lucide:rocket'
assert call('get_asset',{'id':'lucide:rocket'})['id']=='lucide:rocket'
capabilities=call('get_visual_capabilities',{})
assert {'list','chart','metric','gauge','formula'} <= set(capabilities['tile_types'])
assert set(capabilities['chart_types'])=={'bar','line','donut','histogram','heatmap'}
from neon_visual import version_info
from neon_explain.schema import SCHEMA
from neon_visual.schema import TILE
info = version_info()
assert {k: capabilities[k] for k in info} == info
schema = call('get_schema', {})['schema']
assert schema == SCHEMA and schema['properties']['tiles']['items'] == TILE
assert schema['properties']['schema_version']['const'] == 1
variants = {v['properties']['type']['const']: v for v in TILE['oneOf']}
assert set(capabilities['tile_types']) == set(variants)
assert {'sequence', 'packet-header', 'segmented-range'} <= variants.keys()
assert {'regions', 'events', 'x_axis', 'y_axis'} <= variants['chart']['properties'].keys()
print('Visual:', info, '| tile types:', len(variants))
for candidate in call('search_explanations',{'limit':3}):
    ident=candidate['id']
    record=call('get_explanation',{'id':ident})
    assert record['document']['id']==ident
    assert record['source_id']==candidate['source_id']
    assert any(l['id']==ident for l in record['localizations'])
    assert call('validate_explanation',{'document':record['document']})['valid'] is True
    assert call('list_revisions',{'id':ident,'limit':1})[0]['revision']==record['revision']
    print('Catalog entry:',ident,'revision',record['revision'])
marker=call('get_display',{})
if marker['id'] is not None:
    record=call('get_explanation',{'id':marker['id'],'revision':marker['revision']})
    assert call('validate_explanation',{'document':record['document']})['valid'] is True
print('Catalog, display and schema validation: OK')
PY
