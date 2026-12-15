"""Metadata-only chat trace. Never retain messages, gateway bodies or credentials."""
import http.client
import json
import socket
import time
import traceback
from pathlib import Path

# Exact developer-authored strings only; Core never captures arbitrary error text.
SAFE_ERRORS = frozenset({
    'Ambiguous request headers.', 'Administrator access required.',
    'Local Agent chat is not configured.', 'Local agent chat is not configured.',
    'Request deadline exceeded.', 'Invalid request ID.', 'Expected messages only.',
    'JSON required.', 'Encoded request bodies are not supported.', 'Invalid content length.',
    'Request too large or empty.', 'Invalid or incomplete JSON.', 'Invalid display context.',
    'The shared display changed. Check the current sheet and send again.',
    'The open explanation is no longer available. Reopen it before sending.',
    'The open explanation changed. Reopen it before sending.', 'The open explanation is no longer available.',
    'Send up to ten complete turns and one user message.', 'Invalid message sequence.',
    'Empty message.', 'Invalid Unicode.', 'Message exceeds 12,000 UTF-8 bytes.',
    'Conversation context exceeds 40,000 UTF-8 bytes.', 'Another agent request is running.',
    'Agent gateway rejected the request. Check gateway and credentials.',
    'Agent response exceeds the bridge limit.', 'Agent did not finish the request.',
    'Invalid gateway completion.', 'Agent gateway returned no text reply.',
    'Agent connection or response failed. Check the shared display before retrying.',
    'The agent has stopped reporting progress. Some changes may have been saved; check the shared display before retrying.',
    'The agent reached the maximum request duration. Some changes may have been saved; check the shared display before retrying.',
})


class StreamError(ValueError):
    """A fixed protocol failure identifier; compatible with ValueError callers."""
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def classify(exc):
    if isinstance(exc, socket.gaierror): return 'dns_failure'
    if isinstance(exc, ConnectionRefusedError): return 'connection_refused'
    if isinstance(exc, http.client.RemoteDisconnected): return 'remote_disconnected'
    if isinstance(exc, ConnectionResetError): return 'connection_reset'
    if isinstance(exc, BrokenPipeError): return 'broken_pipe'
    if isinstance(exc, TimeoutError): return 'socket_timeout'
    if isinstance(exc, http.client.IncompleteRead): return 'incomplete_http_body'
    if isinstance(exc, http.client.HTTPException): return 'invalid_http_response'
    if isinstance(exc, json.JSONDecodeError): return 'invalid_json'
    if isinstance(exc, StreamError): return exc.code
    if isinstance(exc, OSError): return 'socket_error'
    if isinstance(exc, (ValueError, KeyError, IndexError, TypeError, AttributeError)):
        return 'invalid_data'
    return 'internal_error'


class ChatTrace:
    def __init__(self):
        self.started = time.monotonic()
        self.stage = 'authorize'
        self.steps = []
        self.failure = None
        self.gateway_status = None
        self.transport = None
        self.mode = None
        self.activity = {'tool_started': 0, 'tool_completed': 0, 'model_delta': 0}
        self.last_progress = None
        self.step('authorize')

    def elapsed(self):
        return round((time.monotonic() - self.started) * 1000, 2)

    def step(self, stage):
        self.stage = stage
        self.steps.append({'stage': stage, 'ms': self.elapsed()})

    def progress(self, kind):
        if kind in self.activity:
            self.activity[kind] += 1
            self.last_progress = self.elapsed()

    def fail(self, exc, code=None):
        # Preserve the earliest (bridge-level) cause across the domain's HTTP wrapping.
        if self.failure is not None: return
        root = exc
        while root.__cause__ is not None:
            root = root.__cause__
        self.failure = {'stage': self.stage, 'code': code or classify(root),
                        'exception_type': type(root).__name__,
                        'stack': [{'file': Path(f.filename).name, 'function': f.name, 'line': f.lineno}
                                  for f in traceback.extract_tb(root.__traceback__)[-8:]]}
        if isinstance(root, OSError) and type(root.errno) is int:
            self.failure['errno'] = root.errno

    def summary(self):
        result = {'stage': self.stage, 'duration_ms': self.elapsed(), 'steps': self.steps,
                  'activity': dict(self.activity), 'last_progress_ms': self.last_progress,
                  'gateway_status': self.gateway_status, 'transport': self.transport,
                  'reply_mode': self.mode, 'outcome': 'failed' if self.failure else 'completed'}
        if self.failure: result['failure'] = self.failure
        return result
