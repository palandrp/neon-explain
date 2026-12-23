"""Request-scoped activity and bounded OpenAI-compatible SSE decoding.

Only fixed phases leave this module. Tool arguments, labels, reasoning and
heartbeat payloads are not forwarded to the browser.
"""
import re
import socket
import threading
import time
from dataclasses import dataclass
from .json_codec import decode
from .chat_diagnostics import StreamError
from .agent_outcome import marker, MAX_MARKER_CHARS

MAX_FRAME = 256 * 1024
MAX_STREAM = 4 * 1024 * 1024
MAX_TOOL_IDS = 4096
LOCK = threading.Lock()
_active = None


def valid_id(value):
    return isinstance(value, str) and re.fullmatch(r'[0-9a-f]{32}', value) is not None


@dataclass
class RequestActivity:
    owner: object
    request_id: str
    started: float
    last_progress: float
    phase: str = 'waiting'
    completed_tools: int = 0
    control: object = None


def _matches(owner, request_id):
    return _active is not None and (_active.owner, _active.request_id) == (owner, request_id)


def begin(owner, request_id, control=None):
    global _active
    with LOCK:
        now = time.monotonic()
        _active = RequestActivity(owner, request_id, now, now, control=control)


def update(owner, request_id, phase):
    if phase not in ('waiting', 'thinking', 'tools', 'working'):
        raise ValueError('Invalid activity phase.')
    with LOCK:
        if _matches(owner, request_id):
            _active.phase = phase


def activity(owner, request_id, kind):
    if kind not in ('tool_started', 'tool_completed', 'model_delta'):
        raise ValueError('Invalid progress kind.')
    with LOCK:
        if _matches(owner, request_id):
            _active.last_progress = time.monotonic()
            if kind == 'tool_completed':
                _active.completed_tools += 1


def get(owner, request_id):
    with LOCK:
        return _active.phase if _matches(owner, request_id) else 'waiting'


def snapshot(owner, request_id):
    with LOCK:
        if not _matches(owner, request_id):
            return {'phase': 'waiting', 'active': False}
        now = time.monotonic()
        return {'phase': _active.phase, 'active': True,
                'elapsed_seconds': int(now - _active.started),
                'idle_seconds': int(now - _active.last_progress),
                'completed_tools': _active.completed_tools}


def end(owner, request_id):
    global _active
    with LOCK:
        if _matches(owner, request_id):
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
            raise StreamError('stream_limit', 'Gateway stream limit exceeded.')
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


def completion(response, deadline, mode, notify, activity=lambda kind: None):
    """Decode dialogue text or an allowlisted command marker."""
    finished = False
    active_tools = set()
    completed_tools = set()
    content = []
    command = ''
    overflow = False
    for event, raw in frames(response, deadline):
        if event == b'message' and raw == b'[DONE]':
            if not finished:
                raise StreamError('missing_finish_reason', 'Missing gateway finish reason.')
            if mode == 'dialogue':
                return ''.join(content)
            return marker(command) if not overflow else None
        if event == b'hermes.tool.progress':
            data = decode(raw)
            ident, status = data.get('toolCallId'), data.get('status')
            if isinstance(ident, str) and 0 < len(ident) <= 256:
                if status == 'running' and ident not in active_tools and ident not in completed_tools:
                    if len(active_tools) >= 256 or len(active_tools) + len(completed_tools) >= MAX_TOOL_IDS:
                        raise StreamError('tool_limit', 'Too many tool calls.')
                    active_tools.add(ident)
                    activity('tool_started')
                    notify('tools')
                elif status == 'completed' and ident not in completed_tools:
                    if ident not in active_tools and len(active_tools) + len(completed_tools) >= MAX_TOOL_IDS:
                        raise StreamError('tool_limit', 'Too many tool calls.')
                    active_tools.discard(ident)
                    completed_tools.add(ident)
                    activity('tool_completed')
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
            raise StreamError('gateway_stream_error', 'Gateway stream failed.')
        choices = data.get('choices')
        if not isinstance(choices, list):
            raise StreamError('invalid_stream_chunk', 'Invalid gateway chunk.')
        if not choices:  # optional usage-only chunk
            continue
        choice = choices[0]
        reason = choice.get('finish_reason')
        if reason is not None:
            if reason != 'stop':
                raise StreamError('nonstop_finish_reason', 'Agent turn did not finish normally.')
            finished = True
        delta = choice.get('delta', {})
        reasoning = delta.get('reasoning_content')
        if reasoning is not None and not isinstance(reasoning, str):
            raise StreamError('invalid_reasoning_delta', 'Invalid gateway reasoning delta.')
        if reasoning and reasoning.strip():
            activity('model_delta')
            notify('tools' if active_tools else 'thinking')
        text = delta.get('content')
        if text is not None and not isinstance(text, str):
            raise StreamError('invalid_content_delta', 'Invalid gateway content.')
        if text:
            if text.strip() and not (reasoning and reasoning.strip()):
                activity('model_delta')
            notify('tools' if active_tools else 'working')
            if mode == 'dialogue':
                content.append(text)
            elif not overflow:
                if len(command) + len(text) > MAX_MARKER_CHARS:
                    command = ''
                    overflow = True
                else:
                    command += text
    raise StreamError('incomplete_stream', 'Gateway stream ended before completion.')


class TurnControl:
    """Linearize Stop against completion. The gateway socket belongs to this turn."""
    def __init__(self, journal):
        self.lock = threading.Lock()
        self.journal = journal
        self.sock = None
        self.stopped = False
        self.finished = False
        self.proof = None

    def attach(self, sock):
        with self.lock:
            if self.stopped:
                raise InterruptedError('Chat request stopped.')
            self.sock = sock

    def seal(self):
        with self.lock:
            self.finished = True
            return self.stopped

    def cancel(self):
        with self.lock:
            if self.finished:
                return False
            if self.stopped:
                return True
            # Serialize with any in-flight SQLite write. Later tagged writes fail closed.
            if self.journal is not None and self.journal.active:
                self.proof = self.journal.finish()
            self.stopped = True
            if self.sock is not None:
                try:
                    self.sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
            return True

    def receipt(self, trace):
        proof = self.proof or {'probe': False, 'mutation_count': 0}
        trace.step('cancelled')
        trace.task_result = {'reported_outcome': None, 'status': 'cancelled', **proof}
        message = ('Stopped. Changes already saved were kept. Check the display.' if proof['mutation_count']
                   else 'Stopped. No changes were confirmed for this request.')
        return {'reply': message, 'reply_kind': 'status', 'outcome': 'cancelled'}


def cancel(owner, request_id):
    with LOCK:
        control = _active.control if _matches(owner, request_id) else None
    return control is not None and control.cancel()
