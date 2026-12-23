"""Command outcomes and transaction-scoped MCP evidence."""
from contextvars import ContextVar
import json
import re
import secrets
import time

from .catalog_contract import Conflict

SAVE_REJECTIONS = ('canonical_language_change_blocked', 'save_conflict',
                   'save_validation_failed', 'save_reference_missing')
ENTITY = 'agent_turn'
MCP_ACTOR = 'mcp:neon-explain'
LEASE_SECONDS = 1200
TURN_ID = ContextVar('explain_chat_turn', default=None)
TAGGED_TOOLS = frozenset(('get_display', 'save_explanation', 'promote_to_english', 'replace_tile',
                          'archive_explanation', 'restore_revision', 'clear_display',
                          'show_explanation', 'search_archived_explanations'))
MARKERS = frozenset(('TURN_COMPLETE', 'TOOLS_UNAVAILABLE', 'TURN_FAILED',
                     'CLARIFICATION_REQUIRED', 'NO_CHANGES'))
MAX_MARKER_CHARS = 64


def valid_turn(value):
    return isinstance(value, str) and re.fullmatch(r'[0-9a-f]{32}', value) is not None


def marker(text):
    if isinstance(text, str) and len(text) <= MAX_MARKER_CHARS:
        value = text.strip()
        if value in MARKERS:
            return value
    return None


def require_active(connection, ident):
    row = connection.execute(
        "SELECT action,after_json,actor FROM audit WHERE entity=? AND entity_id=? "
        "AND action IN ('open','close') ORDER BY id DESC LIMIT 1", (ENTITY, ident)).fetchone()
    if row is None or row[0] != 'open' or json.loads(row[1])['expires_at'] <= time.time():
        raise Conflict('Chat turn is closed or expired. Send a new request.')
    return row[2]


def require_promotion(connection, turn, document, revision):
    if turn is None:
        raise Conflict('Promotion requires an administrator chat turn.')
    actor = require_active(connection, turn)
    if not connection.execute("SELECT 1 FROM users WHERE id=? AND role='admin' AND enabled=1",
                              (actor,)).fetchone():
        raise Conflict('An enabled administrator is required.')
    row = connection.execute("SELECT after_json FROM audit WHERE entity=? AND entity_id=? AND action='open'",
                             (ENTITY, turn)).fetchone()
    target = json.loads(row[0]).get('promotion_target')
    if not isinstance(document, dict) or not target or target != [document.get('id'), revision]:
        raise Conflict('Open the current non-English source before requesting promotion.')
    if not evidence(connection, turn)['probe']:
        raise Conflict('Check the display with the current chat_turn before promotion.')


def require_archive_reader(connection):
    turn=TURN_ID.get()
    if turn is None:
        raise Conflict('Archive search requires an authenticated administrator or manager chat turn.')
    actor=require_active(connection,turn)
    row=connection.execute('SELECT role,enabled FROM users WHERE id=?',(actor,)).fetchone()
    if row is None or row[0] not in ('admin','manager') or row[1]!=1:
        raise Conflict('Archive search requires an authenticated administrator or manager chat turn.')
    return actor


def evidence(connection, ident):
    counts = dict(connection.execute(
        "SELECT action,count(*) FROM audit WHERE entity=? AND entity_id=? AND actor=? "
        "GROUP BY action", (ENTITY, ident, MCP_ACTOR)))
    proof = {'probe': counts.get('probe', 0) > 0, 'mutation_count': counts.get('mutation', 0)}
    if proof['probe']:
        row = connection.execute(
            "SELECT after_json FROM audit WHERE entity=? AND entity_id=? AND actor=? "
            "AND action='probe' ORDER BY id LIMIT 1", (ENTITY, ident, MCP_ACTOR)).fetchone()
        try:
            info = json.loads(row[0]) if row and row[0] else None
        except (TypeError, ValueError):
            info = None
        if isinstance(info, dict) and type(info.get('present')) is bool:
            proof['first_probe_present'] = info['present']
    rejected = [code for code in SAVE_REJECTIONS if code in counts]
    if rejected:
        proof['save_rejections'] = rejected
    return proof


def record_once(connection, audit, ident, action, detail=None):
    require_active(connection, ident)
    if not connection.execute(
            "SELECT 1 FROM audit WHERE entity=? AND entity_id=? AND actor=? AND action=? LIMIT 1",
            (ENTITY, ident, MCP_ACTOR, action)).fetchone():
        audit(connection, ENTITY, ident, action, None, detail)


def record_probe(connection, audit, ident, *, present=None):
    detail = {'present': present} if type(present) is bool else None
    record_once(connection, audit, ident, 'probe', detail)


def record_mutation(connection, audit, ident, entity, record_id, action, after):
    detail = {'entity': entity, 'record_id': record_id, 'action': action}
    if isinstance(after, dict):
        for key in ('revision', 'display_revision'):
            if type(after.get(key)) is int:
                detail[key] = after[key]
    if entity == 'explain_display' and isinstance(after, dict):
        detail['selected_document_id'] = after.get('id')
    audit(connection, ENTITY, ident, 'mutation', None, detail)


class TurnJournal:
    """A short-lived lease and evidence in the existing audit table."""
    def __init__(self, transaction, audit, owner, request_id):
        self.transaction = transaction
        self.audit = audit
        self.owner = owner
        self.id = request_id if valid_turn(request_id) else secrets.token_hex(16)
        self.active = False

    def open(self, context=None):
        lease = {'expires_at': int(time.time()) + LEASE_SECONDS}
        view = (context or {}).get('view') or {}
        if (view.get('document_id') and view['document_id'] == view.get('source_id')
                and view.get('language') and view['language'] != 'en'):
            lease['promotion_target'] = [view['document_id'], view['revision']]
        with self.transaction(write=True) as connection:
            if connection.execute('SELECT 1 FROM audit WHERE entity=? AND entity_id=? LIMIT 1',
                                  (ENTITY, self.id)).fetchone():
                raise Conflict('Chat turn ID has already been used.')
            self.audit(connection, self.owner, ENTITY, self.id, 'open', None, lease)
        self.active = True

    def finish(self):
        with self.transaction(write=True) as connection:
            result = evidence(connection, self.id)
            self.audit(connection, self.owner, ENTITY, self.id, 'close', None, None)
        self.active = False
        return result


MESSAGES = {
    'changes_recorded': 'Catalog or display changes recorded. Check the shared display.',
    'tools_unavailable': 'The agent reported that required Explain tools are unavailable. Check the MCP connection and gateway session.',
    'failed': 'The agent reported a failure. The shared display check was not confirmed for this request.',
    'partial': 'Catalog or display changes recorded. Completion remains unconfirmed. Check the shared display before retrying.',
    'clarification_required': 'The agent needs clarification. Specify the explanation and the requested change.',
    'no_changes': 'The agent reported that no changes were needed. No correlated changes were recorded.',
    'unverified': 'The agent finished without verifiable completion. Check the shared display and the diagnostic report.',
    'invalid_outcome': 'The agent returned an invalid completion status. Check the shared display and the diagnostic report.',
}


def outcome(reported, proof=None):
    proof = proof or {'probe': False, 'mutation_count': 0}
    changed = proof['mutation_count'] > 0
    if reported == 'TURN_COMPLETE' and proof['probe'] and changed:
        status = 'changes_recorded'
    elif changed:
        status = 'partial'
    elif reported == 'TOOLS_UNAVAILABLE':
        status = 'tools_unavailable'
    elif reported == 'TURN_FAILED':
        status = 'failed'
    elif reported == 'CLARIFICATION_REQUIRED':
        status = 'clarification_required'
    elif reported == 'NO_CHANGES' and proof['probe']:
        status = 'no_changes'
    elif reported in ('TURN_COMPLETE', 'NO_CHANGES'):
        status = 'unverified'
    else:
        status = 'invalid_outcome'
    summary = {'reported_outcome': reported, 'status': status, **proof}
    message = MESSAGES[status]
    if status == 'failed':
        if 'canonical_language_change_blocked' in proof.get('save_rejections', ()):
            message = ('Explain blocked a change to the canonical source language. '
                       'Open the original and explicitly request an English canonical version.')
        elif proof['probe']:
            selection = {True: 'The first display check found a selection.',
                         False: 'The shared display was empty at the first check.'}
            check = selection.get(proof.get('first_probe_present'), 'The shared display was checked.')
            message = f'The agent reported a failure. {check} No changes were confirmed for this request.'
    if status == 'unverified' and not proof['probe']:
        message = 'MCP access could not be verified in this gateway session. Check the MCP connection and diagnostic report.'
    return {'reply': message, 'reply_kind': 'status', 'outcome': status}, summary
