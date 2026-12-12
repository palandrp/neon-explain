"""NEON Core browser adapter. Agent writes never traverse the public HTTP listener."""
import socket
from urllib.parse import urlsplit, parse_qs
from neon_core import db
from neon_core.errors import Error
from . import chat, chat_progress, chat_context
from .catalog_contract import CATALOG_LIMIT, NotFound
from .catalog_service import LocalCatalogReader
from .schema import ValidationError
from .http_input import BodyError, SocketDeadline, read_json_body


def snapshot(c, role):
    documents = LocalCatalogReader(c)
    return {'catalog':documents.search(limit=CATALOG_LIMIT,grouped=True),'chat_enabled':chat.enabled(role),**documents.active()}


def handle(handler,path,method):
    if path == '/api/explain/chat' and method == 'POST':
        if any(len(handler.headers.get_all(name, [])) != 1 for name in ('Host','Origin','X-CSRF-Token')):
            raise Error(403, 'Ambiguous request headers.')
        with db.transaction() as c:
            user = handler.require(c, csrf=True)
            if user['role'] != 'admin': raise Error(403, 'Administrator access required.')
            if not chat.enabled(user['role']): raise Error(503, 'Local Agent chat is not configured.')
        # Release the SQLite transaction before calling the agent; MCP must be able to write.
        # Chat text is not part of Core's optional diagnostic payload capture.
        deadline=SocketDeadline(handler.connection,20,socket.SHUT_RD)
        try:
            payload=read_json_body(handler.headers,handler.rfile,65536)
            deadline.check()
        except BodyError as exc: raise Error(exc.status,str(exc)) from exc
        except TimeoutError as exc: raise Error(408,'Request deadline exceeded.') from exc
        finally: deadline.cancel()
        request_id = None
        if isinstance(payload, dict) and 'request_id' in payload:
            request_id = payload.pop('request_id')
            if not chat_progress.valid_id(request_id): raise Error(400, 'Invalid request ID.')
        context = None
        if isinstance(payload, dict) and 'context' in payload:
            raw_context = payload.pop('context')
            try:
                with db.transaction() as c:
                    # Resolve identity and provider metadata, never hold a transaction during the agent call.
                    context = chat_context.normalize(raw_context, LocalCatalogReader(c))
            except chat_context.ContextError as exc:
                raise Error(exc.status, str(exc)) from exc
        try: result = chat.reply(payload, owner=user['id'], request_id=request_id, context=context)
        except chat.ChatError as exc: raise Error(exc.status, str(exc)) from exc
        handler.send(200, result)
        return True
    if path == '/api/explain/chat-progress' and method == 'GET':
        with db.transaction() as c:
            user = handler.require(c)
            if user['role'] != 'admin': raise Error(403, 'Administrator access required.')
            if not chat.enabled(user['role']): raise Error(503, 'Local Agent chat is not configured.')
        try: params = parse_qs(urlsplit(handler.path).query, keep_blank_values=True, max_num_fields=1)
        except ValueError as exc: raise Error(400, 'Invalid request ID.') from exc
        if set(params) != {'id'} or len(params['id']) != 1 or not chat_progress.valid_id(params['id'][0]):
            raise Error(400, 'Invalid request ID.')
        handler.send(200, {'phase': chat_progress.get(user['id'], params['id'][0])})
        return True
    if method!='GET' or path not in ('/api/explain/display','/api/explain/document','/api/explain/catalog','/api/explain/active'): return False
    with db.transaction() as c:
        handler.require(c)
        documents = LocalCatalogReader(c)
        try:
            if path.endswith('/display'): result=documents.display()
            elif path.endswith('/active'): result=documents.active()
            elif path.endswith('/catalog'):
                params=parse_qs(urlsplit(handler.path).query,keep_blank_values=True,max_num_fields=4)
                if set(params)-{'query','offset'} or any(len(v)!=1 for v in params.values()):
                    raise ValidationError('Invalid catalog query parameters.')
                try: offset=int(params.get('offset',['0'])[0])
                except ValueError as exc: raise ValidationError('Invalid page offset.') from exc
                result=documents.search(query=params.get('query',[''])[0],limit=CATALOG_LIMIT,offset=offset,grouped=True)
            else:
                params=parse_qs(urlsplit(handler.path).query,max_num_fields=4,keep_blank_values=True)
                if set(params)!={'id'} or len(params['id'])!=1: raise ValidationError('One id parameter required.')
                result=documents.describe(params['id'][0])
        except NotFound as exc: raise Error(404,str(exc)) from exc
        except ValidationError as exc: raise Error(400,str(exc)) from exc
    handler.send(200,result)
    return True
