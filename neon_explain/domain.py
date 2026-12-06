"""NEON Core browser adapter. Agent writes never traverse the public HTTP listener."""
from urllib.parse import urlsplit, parse_qs
from neon_core import db
from neon_core.errors import Error
from . import chat
from .catalog_contract import CATALOG_LIMIT, NotFound
from .catalog_service import LocalCatalogReader
from .schema import ValidationError


def snapshot(c, role):
    documents = LocalCatalogReader(c)
    return {'catalog':documents.search(limit=CATALOG_LIMIT,grouped=True),'chat_enabled':chat.enabled(role),**documents.active()}


def handle(handler,path,method):
    if path == '/api/explain/chat' and method == 'POST':
        with db.transaction() as c:
            user = handler.require(c, csrf=True)
            if user['role'] != 'admin': raise Error(403, 'Administrator access required.')
            if not chat.enabled(user['role']): raise Error(503, 'Local Agent chat is not configured.')
        # Release the SQLite transaction before calling the agent; MCP must be able to write.
        try: result = chat.reply(handler.payload())
        except chat.ChatError as exc: raise Error(exc.status, str(exc)) from exc
        handler.send(200, result)
        return True
    if method!='GET' or path not in ('/api/explain/display','/api/explain/document','/api/explain/catalog','/api/explain/active'): return False
    with db.transaction() as c:
        handler.require(c)
        documents = LocalCatalogReader(c)
        try:
            if path.endswith('/display'): result=documents.display()
            elif path.endswith('/active'): result=documents.active()
            elif path.endswith('/catalog'):
                params=parse_qs(urlsplit(handler.path).query,keep_blank_values=True)
                if set(params)-{'query','offset'} or any(len(v)!=1 for v in params.values()):
                    raise ValidationError('Invalid catalog query parameters.')
                try: offset=int(params.get('offset',['0'])[0])
                except ValueError as exc: raise ValidationError('Invalid page offset.') from exc
                result=documents.search(query=params.get('query',[''])[0],limit=CATALOG_LIMIT,offset=offset,grouped=True)
            else:
                params=parse_qs(urlsplit(handler.path).query)
                if set(params)!={'id'} or len(params['id'])!=1: raise ValidationError('One id parameter required.')
                result=documents.describe(params['id'][0])
        except NotFound as exc: raise Error(404,str(exc)) from exc
        except ValidationError as exc: raise Error(400,str(exc)) from exc
    handler.send(200,result)
    return True
