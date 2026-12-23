"""Private, stateless MCP Streamable HTTP endpoint for catalog and display operations.

Implements the bounded tools-only subset of MCP 2025-06-18 / 2025-11-25.
No SSE, sessions, sampling, elicitation, arbitrary files, shell, or network tools.
"""
import hmac
import http.client
import inspect
import json
import logging
import os
import re
import socket
import threading
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from . import __version__, agent_outcome
from .agent_policy import mcp_instructions
from .catalog_contract import CatalogPort, CATALOG_LIMIT, Conflict, NotFound
from .schema import SCHEMA, TILE, DOC_ID, ASSET_ID, validate, ValidationError
from neon_visual.visual_assets import registry, RegistryError
from neon_visual.visual_composition import capabilities
from neon_visual import version_info
from .http_input import BodyError, SocketDeadline, read_json_body

LOG=logging.getLogger('neon_explain.mcp')
VERSIONS=('2025-06-18','2025-11-25')
MAX_REQUEST=768*1024  # Allow JSON escaping of a valid 96 KiB document.
REQUEST_DEADLINE=20
TOKEN_PATTERN=r"[A-Za-z0-9._~-]{32,256}"


def object_schema(props, required=None):
    return {'type':'object','properties':props,'required':list(props) if required is None else required,'additionalProperties':False}


REV={'type':'integer','minimum':1}
NEW_REV={'type':['integer','null'],'minimum':1}
PAGE={'limit':{'type':'integer','minimum':1,'maximum':CATALOG_LIMIT},'offset':{'type':'integer','minimum':0,'maximum':2**31-1}}
def _authoring_guide():
    # Ship one standard with the product. Only marked sections are served over MCP.
    text = Path(__file__).with_name('visual_authoring.md').read_text(encoding='utf-8')
    _, body = text.split('<!-- BEGIN RUNTIME INSTRUCTIONS -->')
    compact, details = body.split('<!-- END RUNTIME INSTRUCTIONS -->')
    sections = {'instructions': compact.strip()}
    for block in details.split('<!-- GUIDE: ')[1:]:
        name, content = block.split(' -->', 1)
        sections[name] = content.split('<!-- END GUIDE -->', 1)[0].strip()
    return sections


AUTHORING_GUIDE = _authoring_guide()


TOOL_SPECS={
    'search_assets': ('Search local visual assets by name, ID, category and keywords. Results contain reusable IDs, not SVG. Use short English keywords.',{'query':{'type':'string','maxLength':200},'category':{'type':'string','maxLength':64},**PAGE},[],True),
    'get_asset': ('Get metadata and provenance for one visual asset ID.',{'id':ASSET_ID},['id'],True),
    'get_visual_capabilities': ('Discover installed Visual version, API, schema, tile types and asset placement options. Read with get_schema and its authoring_instructions before drafting or editing.',{},[],True),
    'get_schema': ('Read authoring_instructions, the installed explanation JSON Schema and semantic rules before drafting or editing. Pair with get_visual_capabilities. Use get_authoring_guide for details.',{},[],True),
    'get_authoring_guide': (
        'Read visual authoring guidance by section. Use instructions for the compact rules alone, composition for layout and density, or review for the pre-save checklist.',
        {'section': {'type': 'string', 'enum': list(AUTHORING_GUIDE)}}, ['section'], True),
    'search_explanations': ('Search active document text and metadata. Ranked by subject match. Empty query lists the live catalog; use offset for additional pages. Archived documents are never returned.',{'query':{'type':'string','maxLength':200},**PAGE},[],True),
    'search_archived_explanations': ('Search archived documents only. Use only for an explicit archive/recovery request by an authenticated administrator or manager. Requires the current server-generated chat_turn; unavailable for unbound direct MCP sessions.',{'query':{'type':'string','maxLength':200},**PAGE},[],True),
    'get_explanation': ('Read the complete declarative JSON document and its revision. Omit revision for the latest; pass a revision to read historical content. Returns source_id, source_digest and available localizations with stale flags. Compare candidates before selecting.',{'id':DOC_ID,'revision':REV},['id'],True),
    'validate_explanation': ('Validate a complete draft reviewed against get_schema authoring_instructions without persisting or displaying it. Checks structural and semantic invariants, not factual accuracy or rendered layout. Repair errors in memory.',{'document':SCHEMA},None,True),
    'save_explanation': ('Apply get_schema authoring_instructions and validate before saving a reviewed document. For a new ID pass null revision; for existing ID pass its current revision. For translations use source ID plus --l10n-- plus lowercase locale, and translation.source_id/source_digest from the source. Does not change the selected ID; updating the selected document refreshes followers.',{'document':SCHEMA,'expected_revision':NEW_REV},None,False),
    'promote_to_english': (
        'Only for an explicit request to give the open non-English original an English canonical source. '
        'Use get_display with chat_turn and get_explanation first. Supply a complete English translation '
        'with the original ID, references and visual structure, without translation metadata. Requires '
        'an admin chat turn and no existing variants. Preserves the original language as a linked variant atomically.',
        {'document':SCHEMA,'expected_revision':REV},['document','expected_revision'],False),
    'replace_tile': ('Read get_schema authoring_instructions before replacing a tile by ID. Validates the entire resulting document and requires the current revision.',{'id':DOC_ID,'tile':TILE,'expected_revision':REV},None,False),
    'list_revisions': ('List immutable revisions of a document, newest first.',{'id':DOC_ID,**PAGE},['id'],True),
    'archive_explanation': ('Archive a document, removing it from normal search and clearing the shared display if selected. Requires current revision. History is retained.',{'id':DOC_ID,'expected_revision':REV},None,False),
    'restore_revision': ('Restore content from an existing revision as a new current revision, including unarchiving. Requires current expected_revision.',{'id':DOC_ID,'revision':REV,'expected_revision':REV},None,False),
    'clear_display': ('Clear the shared display without deleting the document.',{},[],False),
    'get_display': ('Read the shared active sheet ID, document revision and display revision.',{},[],True),
    'show_explanation': ('Select an existing validated explanation for all browsers following the agent. Requires its current revision.',{'id':DOC_ID,'expected_revision':REV},None,False),
}


def permitted_tools(mode):
    if mode not in ('full', 'read-only'):
        raise ValueError('Invalid MCP access mode.')
    return frozenset(name for name, spec in TOOL_SPECS.items() if mode == 'full' or spec[-1])


def tool_list(allowed=None):
    if allowed is None: allowed = permitted_tools('full')
    return [{'name':name,'description':description,'inputSchema':object_schema(
                {**props, 'chat_turn': {'type':'string','pattern':'^[0-9a-f]{32}$',
                 'description':'Server-generated chat_turn from the current Explain request. Include it in chat operations.'}} if name in agent_outcome.TAGGED_TOOLS else props,
                list(props) if required is None else required + (['chat_turn'] if name in ('search_archived_explanations','promote_to_english') else [])),
             'annotations':{'readOnlyHint':read_only,'destructiveHint':not read_only,'idempotentHint':read_only,'openWorldHint':False}}
            for name,(description,props,required,read_only) in TOOL_SPECS.items() if name in allowed]


class Tools:
    def __init__(self, documents: CatalogPort | None):
        self.documents = documents
    def search_assets(self,query='',category='',limit=30,offset=0):
        return registry().search(query,category=category,limit=limit,offset=offset)
    def get_asset(self,id):
        return registry().get(id)
    def get_visual_capabilities(self):
        return {**capabilities(), **version_info()}
    def get_authoring_guide(self, section):
        if not isinstance(section, str) or section not in AUTHORING_GUIDE:
            raise ValidationError('Unknown authoring guide section.')
        return {'section': section, 'guidance': AUTHORING_GUIDE[section]}
    def get_schema(self):
        return {'authoring_instructions': AUTHORING_GUIDE['instructions'],
                'authoring_guide': {'tool': 'get_authoring_guide', 'sections': list(AUTHORING_GUIDE)},
                'schema':SCHEMA,'semantic_rules':['Unique tile IDs.','Each table row matches header width.','Automatic diagrams: see get_visual_capabilities for layout and object rules.', 'Quantitative tiles: see get_visual_capabilities for data, provenance and chart constraints.', 'Graph nodes fit within 600×220 coordinates, do not overlap, and labels fit.','Graph edges reference distinct existing nodes; no duplicate edges.','96 KiB maximum encoded document. Plain text and registered asset IDs only. Use search_assets to discover icons; never embed SVG or external URLs.','Desktop grid has 12 columns; span 2–12. Use sequence for ordered participant exchanges, flow for short non-interparticipant stages, graph for connectivity, cycle or loop for recurrence, hierarchy for trees, architecture for layers, packet-header for bit fields, segmented-range for intervals, and line-chart regions/events for phases and annotated samples.','Search and revision history are paginated, at most 100 records per call.','Author sources in English by default. Translations carry translation.source_id and translation.source_digest from get_explanation; use <source-id>--l10n--<lowercase-language>. Keep tile IDs and structure; translate text and adapt graph labels to fit. A changed source makes translations stale.']}
    def search_explanations(self,query='',limit=30,offset=0):
        return self.documents.search(query,limit,offset,False)
    def search_archived_explanations(self,query='',limit=30,offset=0):
        return self.documents.search_archived(query,limit,offset)
    def get_explanation(self,id,revision=None):
        return self.documents.describe(id,revision)
    def list_revisions(self,id,limit=30,offset=0):
        return self.documents.revisions(id,limit,offset)
    def archive_explanation(self,id,expected_revision):
        return self.documents.archive(id,expected_revision)
    def restore_revision(self,id,revision,expected_revision):
        return self.documents.restore(id,revision,expected_revision)
    def clear_display(self):
        return self.documents.clear()
    def validate_explanation(self,document):
        validate(document);return {'valid':True,'id':document['id'],'tile_count':len(document['tiles'])}
    def save_explanation(self,document,expected_revision):
        return self.documents.save(document,expected_revision)
    def promote_to_english(self,document,expected_revision):
        return self.documents.promote_to_english(document,expected_revision)
    def replace_tile(self,id,tile,expected_revision):
        return self.documents.replace_tile(id,tile,expected_revision)
    def get_display(self):
        return self.documents.display()
    def show_explanation(self,id,expected_revision):
        return self.documents.show(id,expected_revision)
    def call(self,name,arguments):
        if not isinstance(name,str) or name not in TOOL_SPECS: raise ValidationError('Unknown tool.')
        if not isinstance(arguments,dict): raise ValidationError('Arguments must be an object.')
        arguments = dict(arguments)
        turn = None
        if 'chat_turn' in arguments:
            turn = arguments.pop('chat_turn')
            if name not in agent_outcome.TAGGED_TOOLS or not agent_outcome.valid_turn(turn):
                raise ValidationError('Invalid chat_turn.')
        func=getattr(self,name)
        try: inspect.signature(func).bind(**arguments)
        except TypeError as exc: raise ValidationError('Invalid tool arguments.') from exc
        token = agent_outcome.TURN_ID.set(turn)
        try:
            return func(**arguments)
        finally:
            agent_outcome.TURN_ID.reset(token)


def valid_id(ident):
    return type(ident) is int or (type(ident) is str and len(ident)<=256 and not any(0xD800<=ord(c)<=0xDFFF for c in ident))


def rpc_error(ident,code,message):return {'jsonrpc':'2.0','id':ident,'error':{'code':code,'message':message}}


def rpc(message,tools,allowed=None):
    if allowed is None: allowed = permitted_tools('full')
    if not isinstance(message,dict) or message.get('jsonrpc')!='2.0' or not isinstance(message.get('method'),str): return 400,rpc_error(None,-32600,'Invalid request.')
    method=message['method'];ident=message.get('id');params=message.get('params',{})
    if not isinstance(params,dict):return 400,rpc_error(None,-32600,'Invalid params.')
    if 'id' not in message:
        # Notifications never invoke mutation tools.
        if method.startswith('notifications/'): return 202,None
        return 400,rpc_error(None,-32600,'Request ID required.')
    if not valid_id(ident): return 400,rpc_error(None,-32600,'Invalid request ID or params.')
    if method=='initialize':
        requested=params.get('protocolVersion')
        client=params.get('clientInfo')
        if not isinstance(requested,str) or not isinstance(params.get('capabilities'),dict) or not isinstance(client,dict) or any(not isinstance(client.get(k),str) for k in ('name','version')):
            return 200,rpc_error(ident,-32602,'protocolVersion, capabilities and clientInfo required.')
        result={'protocolVersion':requested if requested in VERSIONS else VERSIONS[-1],
                'capabilities':{'tools':{'listChanged':False}},
                'serverInfo':{'name':'neon-explain','version':__version__},
                'instructions':mcp_instructions(allowed == permitted_tools('full'))}
    elif method=='ping':result={}
    elif method=='tools/list':result={'tools':tool_list(allowed)}
    elif method=='tools/call':
        try:
            name=params.get('name')
            if not isinstance(name,str) or name not in allowed:
                raise ValidationError('Tool not permitted or unknown.')
            data=tools.call(name,params.get('arguments',{}))
            result={'content':[{'type':'text','text':json.dumps(data,ensure_ascii=False,separators=(',',':'))}],'isError':False}
        except (ValidationError,RegistryError,Conflict,NotFound) as exc:
            result={'content':[{'type':'text','text':str(exc)}],'isError':True}
        except Exception as exc:
            LOG.error('Tool failed: %s',type(exc).__name__);result={'content':[{'type':'text','text':'Internal tool failure; check server logs.'}],'isError':True}
    else:return 200,rpc_error(ident,-32601,'Method not found.')
    return 200,{'jsonrpc':'2.0','id':ident,'result':result}


class Server(ThreadingHTTPServer):
    daemon_threads=True
    request_queue_size=32
    def __init__(self,address,tools,token,allowed_hosts,mode='full'):
        self.slots=threading.BoundedSemaphore(16)
        if not re.fullmatch(TOKEN_PATTERN,token): raise ValueError('Invalid MCP credential.')
        self.tools=tools;self.token=token;self.allowed_hosts=frozenset(allowed_hosts)
        self.allowed_tools=permitted_tools(mode)
        super().__init__(address,Handler)
    def handle_error(self,request,client_address):
        # Never include request contents, credentials or exception messages in logs.
        LOG.warning('MCP transport failure.')
    def process_request(self,sock,addr):
        if not self.slots.acquire(False): self.shutdown_request(sock);return
        try:super().process_request(sock,addr)
        except BaseException:self.slots.release();raise
    def process_request_thread(self,*args):
        try:super().process_request_thread(*args)
        finally:self.slots.release()


class Handler(BaseHTTPRequestHandler):
    protocol_version='HTTP/1.0'
    server_version='NEON-Explain-MCP/0.1'
    sys_version=''
    def setup(self):
        super().setup();self.connection.settimeout(15)
        self.deadline=SocketDeadline(self.connection,REQUEST_DEADLINE,socket.SHUT_RD)
    def finish(self):
        self.deadline.cancel()
        super().finish()
    def send_error(self,code,message=None,explain=None):
        self.reply(code)
    def log_message(self,format,*args): pass  # No request paths, headers or agent content in access logs.
    def reply(self,status,body=None,extra=()):
        data=b'' if body is None else json.dumps(body,ensure_ascii=True,separators=(',',':')).encode('ascii')
        self.send_response(status);self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff')
        if data:self.send_header('Content-Type','application/json')
        for k,v in extra:self.send_header(k,v)
        self.end_headers()
        if self.command!='HEAD' and data:self.wfile.write(data)
    def authorized(self):
        if self.path!='/mcp': self.reply(404);return False
        hosts=self.headers.get_all('Host',[])
        if len(hosts)!=1 or hosts[0] not in self.server.allowed_hosts or self.headers.get('Origin') is not None: self.reply(403);return False
        values=self.headers.get_all('Authorization',[])
        if len(values)!=1 or not values[0].isascii() or not hmac.compare_digest(values[0], 'Bearer '+self.server.token):self.reply(401,extra=(('WWW-Authenticate','Bearer'),));return False
        return True
    def do_GET(self):
        if self.authorized():self.reply(405,extra=(('Allow','POST'),))
    do_HEAD=do_GET
    do_DELETE=do_GET
    def do_POST(self):
        if not self.authorized():return
        try:
            message=read_json_body(self.headers,self.rfile,MAX_REQUEST)
            self.deadline.check()
        except BodyError as exc:
            self.reply(exc.status,rpc_error(None,-32700,'Invalid JSON.') if exc.status==400 else None);return
        except TimeoutError:
            self.reply(408);return
        finally:
            self.deadline.cancel()
        versions=self.headers.get_all('MCP-Protocol-Version',[])
        if len(versions)>1:self.reply(400,rpc_error(None,-32600,'Duplicate MCP protocol version.'));return
        version=versions[0] if versions else None
        if version and version not in VERSIONS and not (isinstance(message,dict) and message.get('method')=='initialize'):
            self.reply(400,rpc_error(message.get('id') if isinstance(message,dict) and valid_id(message.get('id')) else None,-32600,'Unsupported MCP protocol version.'));return
        status,body=rpc(message,self.server.tools,self.server.allowed_tools);self.reply(status,body)


def listener_responds(server):
    """Any HTTP reply proves the listener is alive, including a policy rejection."""
    connection = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=3)
    try:
        connection.request('POST', '/mcp', b'{"jsonrpc":"2.0","id":1,"method":"ping"}',
                           {'Authorization': 'Bearer ' + server.token,
                            'Content-Type': 'application/json',
                            'Accept': 'application/json, text/event-stream',
                            'MCP-Protocol-Version': VERSIONS[-1]})
        with connection.getresponse():
            return True
    except (OSError, http.client.HTTPException):
        return False
    finally:
        connection.close()


def serve_monitored(server, interval=10):
    """Let Compose replace only this process after a sustained listener stall."""
    worker = threading.Thread(target=server.serve_forever, name='mcp-http', daemon=True)
    worker.start()
    failures = 0
    while True:
        worker.join(interval)
        if not worker.is_alive():
            raise SystemExit('MCP listener stopped unexpectedly.')
        if listener_responds(server):
            if failures:
                LOG.info('MCP listener recovered after %d missed probes.', failures)
            failures = 0
            continue
        failures += 1
        LOG.warning('MCP listener did not respond to loopback probe (%d/4).', failures)
        if failures >= 4:
            raise SystemExit('MCP listener stalled. Exiting for container recovery.')


def main():
    from neon_core import db
    os.umask(0o077)
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s')
    token=os.environ.get('NEON_EXPLAIN_MCP_TOKEN','')
    if not re.fullmatch(TOKEN_PATTERN,token):raise SystemExit('A strong NEON_EXPLAIN_MCP_TOKEN is required.')
    mode=os.getenv('NEON_EXPLAIN_MCP_MODE','full')
    permitted_tools(mode)
    port=int(os.getenv('MCP_PORT','8090'))
    allowed=os.getenv('MCP_ALLOWED_HOSTS',f'neon-explain-mcp:{port},mcp:{port},localhost:{port},127.0.0.1:{port}').split(',')
    # Do not initialize or migrate Core here; the app owns schema lifecycle.
    with db.transaction() as c: db.check_schema(c)
    from .catalog_service import LocalCatalog
    tools=Tools(LocalCatalog(db.transaction,lambda c,*args:db.audit(c,'mcp:neon-explain',*args)))
    with Server(('0.0.0.0',port),tools,token,allowed,mode=mode) as server:
        LOG.info('MCP server started on private container port %d (%s)',port,mode)
        serve_monitored(server)


if __name__=='__main__':main()
