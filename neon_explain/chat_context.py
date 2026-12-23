"""Request-scoped browser hints, resolved against the authorized catalog snapshot."""
import json
from neon_visual import version_info
from neon_visual.visual_composition import capabilities
from .catalog_contract import NotFound
from .schema import DOC_ID, check, ValidationError


class ContextError(ValueError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def require_keys(value, keys):
    if not isinstance(value, dict) or set(value) != set(keys):
        raise ContextError(400, 'Invalid display context.')


def bounded_integer(value, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ContextError(400, 'Invalid display context.')
    return value


def normalize(raw, reader):
    """Browser supplies only geometry and observed identity; catalog/provider supply the rest.

    The caller owns an authenticated read transaction. Hints never grant authority.
    """
    require_keys(raw, ('context_version', 'viewport', 'view'))
    bounded_integer(raw['context_version'], 1, 1)
    viewport, view = raw['viewport'], raw['view']
    require_keys(viewport, ('width', 'height', 'focus_mode'))
    width = bounded_integer(viewport['width'], 1, 16384)
    height = bounded_integer(viewport['height'], 1, 16384)
    if type(viewport['focus_mode']) is not bool:
        raise ContextError(400, 'Invalid display context.')
    require_keys(view, ('mode', 'document_id', 'revision'))
    mode, ident, revision = view['mode'], view['document_id'], view['revision']
    if mode not in ('following', 'local_preview'):
        raise ContextError(400, 'Invalid display context.')
    if ident is None:
        if revision is not None:
            raise ContextError(400, 'Invalid display context.')
    else:
        try:
            check(ident, DOC_ID, 'id')
        except ValidationError as exc:
            raise ContextError(400, 'Invalid display context.') from exc
        bounded_integer(revision, 1, 2**53 - 1)
    marker = reader.display()
    if mode == 'following' and (ident, revision) != (marker['id'], marker['revision']):
        raise ContextError(409, 'The shared display changed. Check the current sheet and send again.')
    current = {'mode': mode, 'document_id': ident, 'revision': revision,
               'source_id': None, 'language': None, 'stale': None}
    if ident is not None:
        try:
            record = reader.describe(ident)
        except NotFound as exc:
            raise ContextError(409, 'The open explanation is no longer available. Reopen it before sending.') from exc
        if record['archived'] or record['revision'] != revision:
            raise ContextError(409, 'The open explanation changed. Reopen it before sending.')
        locale = next((item for item in record['localizations'] if item['id'] == ident), None)
        if locale is None:
            raise ContextError(409, 'The open explanation is no longer available.')
        current.update(source_id=record['source_id'], language=record['document']['language'], stale=locale['stale'])
    return {
        'context_version': 1,
        'viewport': {'width': width, 'height': height, 'unit': 'css_px',
                     'focus_mode': viewport['focus_mode']},
        'view': current,
        'shared_display': {'document_id': marker['id'], 'revision': marker['revision'],
                           'display_revision': marker['display_revision']},
        'visual': {**version_info(), 'tile_types': capabilities()['tile_types']},
    }


def gateway_messages(messages, context, chat_turn=None, previous=None):
    """Wrap the current request; leave earlier history and system policy intact."""
    if context is None and chat_turn is None and previous is None:
        return messages
    payload = {'request': messages[-1]['content'], 'explain_context': context}
    if previous is not None:
        payload['previous_turn'] = previous
    if chat_turn is not None:
        payload['chat_turn'] = chat_turn
    return [*messages[:-1], {'role': 'user', 'content': json.dumps(
        payload, ensure_ascii=False, separators=(',', ':'))}]
