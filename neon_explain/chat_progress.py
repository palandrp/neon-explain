"""Request-scoped activity and bounded OpenAI-compatible SSE decoding.

Only fixed phases leave this module. Tool arguments, labels, reasoning and
heartbeat payloads are not forwarded to the browser.
"""
import re
import threading
from .json_codec import decode

MAX_FRAME = 256 * 1024
MAX_STREAM = 4 * 1024 * 1024
LOCK = threading.Lock()
_active = None


def valid_id(value):
    return isinstance(value, str) and re.fullmatch(r'[0-9a-f]{32}', value) is not None


def begin(owner, request_id):
    global _active
    with LOCK:
        _active = (owner, request_id, 'waiting')


def update(owner, request_id, phase):
    global _active
    if phase not in ('waiting', 'thinking', 'tools', 'working'):
        raise ValueError('Invalid activity phase.')
    with LOCK:
        if _active and _active[:2] == (owner, request_id):
            _active = (owner, request_id, phase)


def get(owner, request_id):
    with LOCK:
        return _active[2] if _active and _active[:2] == (owner, request_id) else 'waiting'


def end(owner, request_id):
    global _active
    with LOCK:
        if _active and _active[:2] == (owner, request_id):
            _active = None


def frames(response, deadline):
    """Parse complete SSE events; tolerate comments and multiline data."""
    total = size = 0
    event = b'message'
    data = []
    while True:
        line = response.readline(MAX_FRAME + 1)
        deadline.check()
        if not line:
            return
        total += len(line)
        size += len(line)
        if total > MAX_STREAM or size > MAX_FRAME:
            raise ValueError('Gateway stream limit exceeded.')
        line = line.rstrip(b'\r\n')
        if not line:
            if data:
                yield event, b'\n'.join(data)
            data, event, size = [], b'message', 0
        elif not line.startswith(b':'):
            field, sep, value = line.partition(b':')
            if sep and value.startswith(b' '):
                value = value[1:]
            if field == b'event':
                event = value or b'message'
            elif field == b'data':
                data.append(value)


def completion(response, deadline, mode, notify):
    """Return final text only for dialogue; require a successful terminal event."""
    finished = False
    active_tools = set()
    content = []
    for event, raw in frames(response, deadline):
        if event == b'message' and raw == b'[DONE]':
            if not finished:
                raise ValueError('Missing gateway finish reason.')
            return ''.join(content) if mode == 'dialogue' else None
        if event == b'hermes.tool.progress':
            data = decode(raw)
            ident, status = data.get('toolCallId'), data.get('status')
            if isinstance(ident, str) and 0 < len(ident) <= 256:
                if status == 'running':
                    if len(active_tools) >= 256:
                        raise ValueError('Too many active tool calls.')
                    active_tools.add(ident)
                    notify('tools')
                elif status == 'completed':
                    active_tools.discard(ident)
                    notify('tools' if active_tools else 'working')
            continue
        if event == b'hermes.status':
            # This event is evidence of activity, not a semantic stage or result.
            notify('tools' if active_tools else 'working')
            continue
        if event != b'message':
            continue
        data = decode(raw)
        if not isinstance(data, dict) or data.get('error'):
            raise ValueError('Gateway stream failed.')
        choices = data.get('choices')
        if not isinstance(choices, list):
            raise ValueError('Invalid gateway chunk.')
        if not choices:  # optional usage-only chunk
            continue
        choice = choices[0]
        reason = choice.get('finish_reason')
        if reason is not None:
            if reason != 'stop':
                raise ValueError('Agent turn did not finish normally.')
            finished = True
        delta = choice.get('delta', {})
        if delta.get('reasoning_content'):
            notify('tools' if active_tools else 'thinking')
        text = delta.get('content')
        if text is not None and not isinstance(text, str):
            raise ValueError('Invalid gateway content.')
        if text:
            notify('tools' if active_tools else 'working')
            if mode == 'dialogue':
                content.append(text)
    raise ValueError('Gateway stream ended before completion.')
