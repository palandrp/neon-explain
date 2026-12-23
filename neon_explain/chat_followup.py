"""Short-lived, owner-bound command receipts. Never cache prompts or agent prose."""
from collections import OrderedDict
from dataclasses import dataclass
import hashlib
import re
import threading
import time

_LOCK = threading.Lock()
_RECEIPTS = OrderedDict()
_TTL = 3600
_LIMIT = 128
_RETRY = re.compile(r'(?:повтори(?:\s+(?:попытку|запрос|ещё раз|еще раз))?|попробуй\s+ещ[её]\s+раз|retry|try again|repeat(?: the request)?)', re.I)


def _fingerprint(text):
    return hashlib.sha256(text.encode('utf-8')).digest()


def _target(context):
    view = (context or {}).get('view') or {}
    return view.get('document_id'), view.get('revision')


@dataclass(frozen=True)
class Receipt:
    expires: float
    submitted: bytes
    task: bytes
    target: tuple
    status: str
    mutations: int
    rejected: tuple


def remember(owner, request_id, original, effective, context, result):
    if owner is None or request_id is None:
        return
    with _LOCK:
        key = (owner, request_id)
        _RECEIPTS[key] = Receipt(time.monotonic() + _TTL, _fingerprint(original), _fingerprint(effective),
                                 _target(context), result['status'], result.get('mutation_count', 0),
                                 tuple(result.get('save_rejections', ())))
        _RECEIPTS.move_to_end(key)
        while len(_RECEIPTS) > _LIMIT:
            _RECEIPTS.popitem(last=False)


def resolve(owner, previous_id, messages, context):
    """Resolve exact retry shortcuts only against the verified preceding user turn."""
    text = messages[-1]['content']
    retry = _RETRY.fullmatch(text.strip().rstrip('.!?…').strip())
    with _LOCK:
        receipt = _RECEIPTS.get((owner, previous_id)) if previous_id else None
    if (not receipt or receipt.expires <= time.monotonic() or len(messages) < 3
            or receipt.submitted != _fingerprint(messages[-3]['content'])):
        return (None if retry else text), None
    same = receipt.target == _target(context)
    summary = {'status': receipt.status, 'mutation_count': receipt.mutations,
               'save_rejections': list(receipt.rejected), 'same_view': same, 'retry': bool(retry)}
    if retry:
        if not same:
            return None, summary
        text = next((m['content'] for m in reversed(messages[:-1]) if m['role'] == 'user'
                     and _fingerprint(m['content']) == receipt.task), None)
    return text, summary
