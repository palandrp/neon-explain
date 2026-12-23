"""Metadata-only chat trace. Never retain messages, gateway bodies or credentials."""
import http.client
import ipaddress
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
        self.network = None
        self.task_result = None
        self.display_context = None
        self.step('authorize')

    def elapsed(self):
        return round((time.monotonic() - self.started) * 1000, 2)

    def step(self, stage):
        self.stage = stage
        self.steps.append({'stage': stage, 'ms': self.elapsed()})

    def display_snapshot(self, context):
        # Submission state and the later tagged MCP probe are separate evidence.
        if context is None:
            return
        view, shared = context['view'], context['shared_display']
        self.display_context = {
            'mode': view['mode'],
            'view_present': view['document_id'] is not None,
            'shared_present': shared['document_id'] is not None,
            'same_revision': view['document_id'] is not None and
                             (view['document_id'], view['revision']) == (shared['document_id'], shared['revision']),
            'non_english_source_open': view['document_id'] is not None and
                                       view['document_id'] == view['source_id'] and view['language'] != 'en',
        }

    def target(self, host, port):
        self.network = {'host': host, 'port': port, 'resolved_ips': [],
                        'attempts': [], 'peer_ip': None, 'truncated': False}

    def connect(self, address, timeout, source_address=None):
        """Record the addresses used by HTTPConnection's socket connector."""
        host, port = address
        self.target(host, port)
        network = self.network
        addresses = socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM)
        for _, _, _, _, sockaddr in addresses:
            ip = str(ipaddress.ip_address(sockaddr[0].split('%', 1)[0]))
            if ip not in network['resolved_ips']:
                if len(network['resolved_ips']) < 16:
                    network['resolved_ips'].append(ip)
                else:
                    network['truncated'] = True
        last_error = None
        for family, kind, proto, _, sockaddr in addresses:
            ip = str(ipaddress.ip_address(sockaddr[0].split('%', 1)[0]))
            attempt = {'ip': ip}
            if len(network['attempts']) < 16:
                network['attempts'].append(attempt)
            else:
                network['truncated'] = True
            started = time.monotonic()
            sock = None
            try:
                sock = socket.socket(family, kind, proto)
                sock.settimeout(timeout)
                if source_address:
                    sock.bind(source_address)
                sock.connect(sockaddr)
                attempt['outcome'] = 'connected'
                network['peer_ip'] = ip
                return sock
            except OSError as exc:
                last_error = exc
                attempt['outcome'] = classify(exc)
                if type(exc.errno) is int:
                    attempt['errno'] = exc.errno
                if sock is not None:
                    sock.close()
            finally:
                attempt['duration_ms'] = round((time.monotonic() - started) * 1000, 2)
        if last_error is not None:
            raise last_error
        raise OSError('No gateway addresses available.')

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

    def summary(self, *, include_network=True):
        result = {'stage': self.stage, 'duration_ms': self.elapsed(), 'steps': self.steps,
                  'activity': dict(self.activity), 'last_progress_ms': self.last_progress,
                  'gateway_status': self.gateway_status, 'transport': self.transport,
                  'reply_mode': self.mode, 'outcome': 'failed' if self.failure else 'completed'}
        if self.failure: result['failure'] = self.failure
        if self.display_context is not None: result['display_context'] = self.display_context
        if self.task_result is not None: result['task_result'] = self.task_result
        if include_network and self.network is not None:
            result['network'] = self.network
        return result
