"""NEON Core browser adapter. Agent writes never traverse the public HTTP listener."""
import json
import re
import socket
from urllib.parse import urlsplit, parse_qs, quote
from neon_core import db, diagnostics as diag
from neon_core.errors import Error
from . import chat, chat_progress, chat_context
from .chat_diagnostics import ChatTrace
from .agent_outcome import TurnJournal
from .catalog_contract import CATALOG_LIMIT, Conflict, NotFound
from . import catalog, ownership
from .catalog_service import LocalCatalogReader
from .schema import ValidationError
from .http_input import BodyError, SocketDeadline, read_json_body


def snapshot(c, role):
    documents = LocalCatalogReader(c)
    active=documents.active()
    if active['explanation']: active['explanation']=ownership.annotate(c,active['explanation'],{'role':role})
    return {'catalog':[ownership.annotate(c,r,{'role':role}) for r in documents.search(limit=CATALOG_LIMIT,grouped=True)],'chat_enabled':chat.enabled(role),**active}


def handle_chat(handler, trace):
    if any(len(handler.headers.get_all(name, [])) != 1 for name in ('Host','Origin','X-CSRF-Token')):
        raise Error(403, 'Ambiguous request headers.')
    with db.transaction() as c:
        user = handler.require(c, csrf=True)
        if user['role'] != 'admin': raise Error(403, 'Administrator access required.')
        trace.step('configure')
        if not chat.enabled(user['role']): raise Error(503, 'Local Agent chat is not configured.')
    # Release the SQLite transaction before calling the agent; MCP must be able to write.
    # Chat text is not part of Core's optional diagnostic payload capture.
    trace.step('read_body')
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
    previous_id = None
    if isinstance(payload, dict) and 'previous_id' in payload:
        previous_id = payload.pop('previous_id')
        if not chat_progress.valid_id(previous_id):
            raise Error(400, 'Invalid request ID.')
    trace.step('context')
    context = None
    if isinstance(payload, dict) and 'context' in payload:
        raw_context = payload.pop('context')
        try:
            with db.transaction() as c:
                # Resolve identity and provider metadata, never hold a transaction during the agent call.
                context = chat_context.normalize(raw_context, LocalCatalogReader(c))
            trace.display_snapshot(context)
        except chat_context.ContextError as exc:
            raise Error(exc.status, str(exc)) from exc
    journal = TurnJournal(db.transaction, db.audit, user['id'], getattr(handler, 'request_id', None))
    try: result = chat.reply(payload, previous_id=previous_id, owner=user['id'], request_id=request_id, context=context, trace=trace, journal=journal)
    except chat.ChatError as exc: raise Error(exc.status, str(exc)) from exc
    trace.step('deliver')
    handler.send(200, result)
    trace.step('complete')
    return True


def handle_revision_export(handler, path):
    with db.transaction() as c:
        user = handler.require(c)
        if user['role'] != 'admin':
            raise Error(403, 'Administrator access required.')
        documents = LocalCatalogReader(c)
        try:
            params = parse_qs(urlsplit(handler.path).query, keep_blank_values=True, max_num_fields=2)
            history = path == '/api/explain/revisions'
            allowed = {'id', 'offset'} if history else {'id', 'revision'}
            if (set(params) - allowed or 'id' not in params or
                    any(len(values) != 1 for values in params.values())):
                raise ValidationError('Invalid revision export parameters.')
            ident = params['id'][0]
            if history:
                offset = params.get('offset', ['0'])[0]
                if not re.fullmatch(r'[0-9]{1,10}', offset):
                    raise ValidationError('Invalid revision offset.')
                result = documents.revisions(ident, limit=CATALOG_LIMIT, offset=int(offset))
            else:
                value = params.get('revision', [''])[0]
                if not re.fullmatch(r'[1-9][0-9]{0,15}', value) or int(value) > 2**53 - 1:
                    raise ValidationError('Invalid revision.')
                revision = int(value)
                result = documents.revision_document(ident, revision)
        except NotFound as exc:
            raise Error(404, str(exc)) from exc
        except ValueError as exc:
            raise Error(400, str(exc) if isinstance(exc, ValidationError) else 'Invalid revision export parameters.') from exc
    if history:
        handler.send(200, result)
    else:
        body = (json.dumps(result, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
        filename = f'{quote(ident, safe="")}-r{revision}.json'
        handler.send(200, body, headers=[('Content-Disposition', f'attachment; filename="{filename}"')])
    return True


def handle_delete(handler):
    with db.transaction(write=True) as c:
        user=handler.require(c,csrf=True)
        payload=handler.payload(4096)
        if (not isinstance(payload,dict) or not {'id','expected_revision'}<=set(payload) or
                set(payload)-{'id','expected_revision','permanent'} or type(payload.get('permanent',False)) is not bool):
            raise Error(400,'Invalid delete request.')
        permanent=payload.get('permanent',False)
        if permanent and user['role']!='admin':
            raise Error(403,'Administrator access required for permanent deletion.')
        try:
            catalog.check(payload['id'],catalog.DOC_ID,'id')
            if not ownership.may_delete(c,user,payload['id']):
                raise Error(403,'Only the owner, administrator or manager may delete this explanation.')
            result=catalog.delete_family(c,payload['id'],payload['expected_revision'],
                                         lambda *args:db.audit(c,user['id'],*args),permanent=permanent)
        except NotFound as exc: raise Error(404,str(exc)) from exc
        except Conflict as exc: raise Error(409,str(exc)) from exc
        except ValidationError as exc: raise Error(400,str(exc)) from exc
    handler.send(200,result)
    return True


def handle(handler,path,method):
    if path=='/api/explain/delete' and method=='POST':
        return handle_delete(handler)
    if method == 'GET' and path in ('/api/explain/revisions', '/api/explain/export'):
        return handle_revision_export(handler, path)
    if path == '/api/explain/chat' and method == 'POST':
        trace = ChatTrace()
        status = 200
        try:
            return handle_chat(handler, trace)
        except Exception as exc:
            status = exc.status if isinstance(exc, Error) else 500
            trace.fail(exc, {
                'authorize': 'access_or_configuration_rejected', 'read_body': 'invalid_request_body',
                'context': 'context_conflict' if status == 409 else 'invalid_context', 'validate': 'invalid_chat_request',
                'configure': 'gateway_not_configured', 'admit': 'agent_busy',
            }.get(trace.stage) if isinstance(exc, Error) else None)
            raise
        finally:
            # Core has already verified the recording owner and session. Do not
            # invoke its business-payload hook for chat; attach only fixed metadata.
            summary = trace.summary()
            item = diag.CURRENT.get()
            if item is not None and item['route'] == '/api/explain/chat':
                item['agent_gateway'] = summary
                if trace.failure:
                    item['diagnostic_error'] = {key: trace.failure[key] for key in ('stage', 'code')}
            # Same server-generated reference as Core's http.request and X-Request-ID.
            task_status = (trace.task_result or {}).get('status')
            task_failed = task_status not in (None, 'changes_recorded', 'no_changes', 'clarification_required', 'cancelled')
            diag.event('explain.chat', 'ERROR' if status >= 500 else 'WARNING' if status >= 400 or task_failed else 'INFO',
                       request_id=getattr(handler, 'request_id', None), status=status, agent_gateway=trace.summary(include_network=False))
    if path == '/api/explain/chat-stop' and method == 'POST':
        if any(len(handler.headers.get_all(name, [])) != 1 for name in ('Host','Origin','X-CSRF-Token')):
            raise Error(403, 'Ambiguous request headers.')
        with db.transaction() as c:
            user = handler.require(c, csrf=True)
            if user['role'] != 'admin': raise Error(403, 'Administrator access required.')
            if not chat.enabled(user['role']): raise Error(503, 'Local Agent chat is not configured.')
        try:
            payload = read_json_body(handler.headers, handler.rfile, 256)
        except BodyError as exc:
            raise Error(exc.status, str(exc)) from exc
        if not isinstance(payload, dict) or set(payload) != {'request_id'} or not chat_progress.valid_id(payload['request_id']):
            raise Error(400, 'Invalid request ID.')
        handler.send(200, {'stopped': chat_progress.cancel(user['id'], payload['request_id'])})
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
        handler.send(200, chat_progress.snapshot(user['id'], params['id'][0]))
        return True
    if method!='GET' or path not in ('/api/explain/display','/api/explain/document','/api/explain/catalog','/api/explain/active'): return False
    with db.transaction() as c:
        user=handler.require(c)
        documents = LocalCatalogReader(c)
        try:
            if path.endswith('/display'): result=documents.display()
            elif path.endswith('/active'):
                result=documents.active()
                if result['explanation']: result['explanation']=ownership.annotate(c,result['explanation'],user)
            elif path.endswith('/catalog'):
                params=parse_qs(urlsplit(handler.path).query,keep_blank_values=True,max_num_fields=4)
                if set(params)-{'query','offset','archived'} or any(len(v)!=1 for v in params.values()):
                    raise ValidationError('Invalid catalog query parameters.')
                try: offset=int(params.get('offset',['0'])[0])
                except ValueError as exc: raise ValidationError('Invalid page offset.') from exc
                archived=params.get('archived',['0'])[0]
                if archived not in ('0','1'): raise ValidationError('Invalid archive filter.')
                if archived=='1' and user['role']!='admin': raise Error(403,'Administrator access required.')
                search=documents.search_archived if archived=='1' else documents.search
                result=[ownership.annotate(c,r,user) for r in search(query=params.get('query',[''])[0],limit=CATALOG_LIMIT,offset=offset,grouped=True)]
            else:
                params=parse_qs(urlsplit(handler.path).query,max_num_fields=4,keep_blank_values=True)
                if set(params)!={'id'} or len(params['id'])!=1: raise ValidationError('One id parameter required.')
                result=documents.describe(params['id'][0])
                if result['archived']: raise NotFound('Explanation not found.')
                result=ownership.annotate(c,result,user)
        except NotFound as exc: raise Error(404,str(exc)) from exc
        except ValidationError as exc: raise Error(400,str(exc)) from exc
    handler.send(200,result)
    return True
