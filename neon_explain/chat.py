"""Bounded, local-admin chat bridge to an external agent gateway."""
import http.client
import json
import logging
import os
import re
import threading
from .json_codec import decode
from . import chat_progress, agent_outcome, chat_followup
from .chat_context import gateway_messages
from .chat_deadline import ActivityDeadline
from .chat_diagnostics import ChatTrace
from .http_input import SocketDeadline
from .agent_policy import chat_instructions

DEFAULT_HOST = 'neon-explain-agent-gateway'
DEFAULT_PORT = 8642
PREFIX = 'NEON_EXPLAIN_AGENT_'
HOST_PATTERN = r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*'
MAX_HISTORY = 21
MAX_CONTENT = 12000  # UTF-8 bytes per message
MAX_HISTORY_BYTES = 40000
MAX_RESPONSE = 256 * 1024
TIMEOUT = 180  # Legacy non-streaming calls.
IDLE_TIMEOUT = 120
TOTAL_TIMEOUT = 900
CONNECT_TIMEOUT = 10
LOG = logging.getLogger(__name__)
BUSY = threading.BoundedSemaphore(1)
MAX_REPLY = 1000  # UTF-8 bytes; dialogue is an operational acknowledgement, not a sheet.
COMMAND_RECEIPT = 'Previous command status unavailable. Verify current state before acting.'


def reply_mode():
    mode = os.getenv(PREFIX + 'REPLY_MODE', 'dialogue')
    return mode if mode in ('dialogue', 'commands') else None


class ChatError(ValueError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def gateway():
    """Read operator-owned configuration; never accept routing from browser input."""
    names = ('HOST', 'PORT', 'MODEL', 'KEY')
    if any(PREFIX + name in os.environ for name in names):
        host = os.getenv(PREFIX + 'HOST', DEFAULT_HOST)
        port = os.getenv(PREFIX + 'PORT', str(DEFAULT_PORT))
        model = os.getenv(PREFIX + 'MODEL', '')
        token = os.getenv(PREFIX + 'KEY', '')
    else:
        # Fallback for legacy NEON_EXPLAIN_HERMES_KEY configuration.
        host, port, model = 'neon-explain-hermes', '8642', 'hermes-agent'
        token = os.getenv('NEON_EXPLAIN_HERMES_KEY', '')
    if not re.fullmatch(r'[A-Za-z0-9._~-]{32,256}', token):
        return None
    if len(host) > 253 or not re.fullmatch(HOST_PATTERN, host):
        return None
    if not re.fullmatch(r'[0-9]{1,5}', port) or not 1 <= int(port) <= 65535:
        return None
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,199}', model):
        return None
    return host, int(port), model, token


def enabled(role):
    return role == 'admin' and not os.getenv('PUBLIC_URL', '').strip() and gateway() is not None and reply_mode() is not None


def history(payload):
    if not isinstance(payload, dict) or set(payload) != {'messages'}:
        raise ChatError(400, 'Expected messages only.')
    messages = payload['messages']
    if not isinstance(messages, list) or not 1 <= len(messages) <= MAX_HISTORY or len(messages) % 2 != 1:
        raise ChatError(400, 'Send up to ten complete turns and one user message.')
    total = 0
    for index, message in enumerate(messages):
        role = 'user' if index % 2 == 0 else 'assistant'
        if not isinstance(message, dict) or set(message) != {'role', 'content'} or message['role'] != role:
            raise ChatError(400, 'Invalid message sequence.')
        text = message['content']
        if not isinstance(text, str) or not text.strip():
            raise ChatError(400, 'Empty message.')
        try:
            size = len(text.encode('utf-8'))
        except UnicodeError as exc:
            raise ChatError(400, 'Invalid Unicode.') from exc
        if size > MAX_CONTENT:
            raise ChatError(400, 'Message exceeds 12,000 UTF-8 bytes.')
        total += size
    if total > MAX_HISTORY_BYTES:
        raise ChatError(400, 'Conversation context exceeds 40,000 UTF-8 bytes.')
    return messages


def check_gateway(notify=lambda stage: None):
    """Authenticated read-only probe from the app network; does not invoke a model."""
    config = gateway()
    if config is None or reply_mode() is None or os.getenv('PUBLIC_URL', '').strip():
        raise ChatError(503, 'Local agent chat is not configured.')
    host, port, model, token = config
    conn = http.client.HTTPConnection(host, port, timeout=8)
    deadline = None
    try:
        notify('DNS/TCP connection')
        conn.connect()
        deadline = SocketDeadline(conn.sock, 8)
        notify('sending model discovery request')
        conn.request('GET', '/v1/models', headers={'Authorization': 'Bearer ' + token})
        notify('waiting for response headers')
        response = conn.getresponse()
        if response.status != 200:
            raise ChatError(502, f'Gateway model discovery rejected (HTTP {response.status}).')
        notify('reading model discovery response')
        raw = response.read(MAX_RESPONSE + 1)
        deadline.check()
        if len(raw) > MAX_RESPONSE or model not in {item['id'] for item in decode(raw)['data']}:
            raise ChatError(502, 'Configured gateway model is unavailable.')
    except ChatError:
        raise
    except (OSError, http.client.HTTPException, ValueError, KeyError, IndexError, TypeError) as exc:
        raise ChatError(502, 'Gateway model discovery failed.') from exc
    finally:
        if deadline is not None:
            deadline.cancel()
        conn.close()


def reply(payload, *, owner=None, request_id=None, context=None, trace=None, journal=None, previous_id=None):
    trace = trace if trace is not None else ChatTrace()
    trace.step('validate')
    if request_id is not None and not chat_progress.valid_id(request_id):
        raise ChatError(400, 'Invalid request ID.')
    messages = history(payload)
    trace.step('configure')
    config = gateway()
    mode = reply_mode()
    if config is None or mode is None or os.getenv('PUBLIC_URL', '').strip():
        raise ChatError(503, 'Local agent chat is not configured.')
    trace.mode = mode
    original = messages[-1]['content']
    effective, previous = chat_followup.resolve(owner, previous_id, messages, context)
    if effective is None:
        trace.task_result = {'reported_outcome': None, 'status': 'clarification_required',
                             'probe': False, 'mutation_count': 0}
        return {'reply_kind': 'status', 'outcome': 'clarification_required',
                'reply': 'Open the intended explanation and restate the request. The previous target or task could not be verified.'}
    if effective != original:
        messages = [*messages[:-1], {'role': 'user', 'content': effective}]
    try:
        result = _run(messages, owner, request_id, context, trace, journal, previous, config, mode)
    except ChatError:
        if trace.task_result:
            chat_followup.remember(owner, request_id, original, effective, context, trace.task_result)
        raise
    chat_followup.remember(owner, request_id, original, effective, context, trace.task_result or {'status': 'replied'})
    return result


def _run(messages, owner, request_id, context, trace, journal, previous, config, mode):
    trace.step('admit')
    host, port, model, token = config
    control = chat_progress.TurnControl(journal)
    if not BUSY.acquire(blocking=False):
        raise ChatError(429, 'Another agent request is running.')
    conn = None
    deadline = None
    try:
        trace.step('prepare')
        if mode == 'commands':
            # Never feed client-supplied assistant prose back in command mode.
            messages = [m if m['role'] == 'user' else {'role': 'assistant', 'content': COMMAND_RECEIPT} for m in messages]
            if previous is not None:
                messages[-2] = {'role': 'assistant', 'content': 'Previous command status: ' + previous['status']}
        # Both reply modes carry an authenticated turn for privileged archive discovery.
        if journal is not None:
            journal.open(context)
        if request_id is not None:
            chat_progress.begin(owner, request_id, control)
        messages = gateway_messages(messages, context, journal.id if journal is not None and journal.active else None, previous)
        body = json.dumps({'model': model, 'stream': request_id is not None,
                           'messages': [{'role': 'system', 'content': chat_instructions(mode)}, *messages]}, ensure_ascii=False).encode()
        # Operator-configured host and fixed path; no redirects or ambient HTTP proxy.
        trace.step('connect')
        trace.target(host, port)
        conn = http.client.HTTPConnection(host, port, timeout=CONNECT_TIMEOUT)
        conn._create_connection = trace.connect
        conn.connect()
        idle, total = (IDLE_TIMEOUT, TOTAL_TIMEOUT) if request_id is not None else (TIMEOUT, TIMEOUT)
        # The watchdog, not a per-read timeout, governs the response lifetime.
        control.attach(conn.sock)
        conn.sock.settimeout(total)
        deadline = ActivityDeadline(conn.sock, idle, total)
        trace.step('send')
        conn.request('POST', '/v1/chat/completions', body=body,
                     headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + token})
        trace.step('headers')
        response = conn.getresponse()
        trace.gateway_status = response.status
        if response.status != 200:
            raise ChatError(502, 'Agent gateway rejected the request. Check gateway and credentials.')
        if request_id is not None and response.getheader('Content-Type', '').split(';', 1)[0].strip().lower() == 'text/event-stream':
            trace.transport = 'sse'
            trace.step('stream')
            def activity(kind):
                deadline.touch()
                trace.progress(kind)
                chat_progress.activity(owner, request_id, kind)
            content = chat_progress.completion(response, deadline, mode,
                lambda phase: chat_progress.update(owner, request_id, phase), activity)
        else:
            trace.transport = 'json'
            trace.step('json')
            # Legacy callers and gateways which return a complete JSON response.
            raw = response.read(MAX_RESPONSE + 1)
            if len(raw) > MAX_RESPONSE:
                raise ChatError(502, 'Agent response exceeds the bridge limit.')
            deadline.check()
            choice = decode(raw)['choices'][0]
            if choice.get('finish_reason') not in (None, 'stop'):
                raise ChatError(502, 'Agent did not finish the request.')
            message = choice['message']
            if not isinstance(message, dict) or 'content' not in message:
                raise ChatError(502, 'Invalid gateway completion.')
            content = message['content']
        deadline.check()
        if control.seal():
            return control.receipt(trace)
        trace.step('finalize')
        if mode == 'commands':
            if content is not None and not isinstance(content, str):
                raise ChatError(502, 'Invalid gateway completion.')
            proof = journal.finish() if journal is not None and journal.active else None
            result, trace.task_result = agent_outcome.outcome(agent_outcome.marker(content), proof)
            return result
        if not isinstance(content, str) or not content.strip():
            raise ChatError(502, 'Agent gateway returned no text reply.')
        encoded = content.encode('utf-8')
        if len(encoded) > MAX_REPLY:
            content = encoded[:MAX_REPLY - 32].decode('utf-8', errors='ignore') + '\n[Reply truncated]'
        if journal is not None and journal.active:
            journal.finish()
        return {'reply': content}
    except ChatError as exc:
        if control.seal():
            return control.receipt(trace)
        if trace.gateway_status is not None and trace.gateway_status != 200:
            code = {401: 'gateway_unauthorized', 403: 'gateway_forbidden', 429: 'gateway_rate_limited',
                    404: 'gateway_not_found'}.get(trace.gateway_status, 'gateway_http_error')
        else:
            code = 'gateway_invalid_completion'
        trace.fail(exc, code)
        raise
    except (OSError, http.client.HTTPException, ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
        if control.seal():
            return control.receipt(trace)
        reason = deadline.reason() if deadline is not None else None
        if reason:
            trace.fail(exc, 'idle_timeout' if reason == 'idle' else 'total_timeout')
            LOG.warning('Agent request deadline exceeded: %s.', reason)
            message = ('The agent has stopped reporting progress.' if reason == 'idle'
                       else 'The agent reached the maximum request duration.')
            raise ChatError(504, message + ' Some changes may have been saved; check the shared display before retrying.') from exc
        trace.fail(exc)
        raise ChatError(502, 'Agent connection or response failed. Check the shared display before retrying.') from exc
    finally:
        control.seal()
        if deadline is not None:
            deadline.cancel()
        if conn is not None:
            conn.close()
        if request_id is not None:
            chat_progress.end(owner, request_id)
        try:
            if journal is not None and journal.active:
                proof = journal.finish()
                trace.task_result = {'reported_outcome': None, 'status': 'transport_failed', **proof}
        except Exception as exc:
            LOG.warning('Chat turn journal close failed: %s', type(exc).__name__)
        finally:
            BUSY.release()
