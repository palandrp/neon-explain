"""Bounded model discovery for deployment startup."""
import os
import subprocess
import sys

PROBE_TIMEOUT = 12


def stage(name):
    print(f'Chat Gateway: {name}...', flush=True)


def probe():
    if os.getenv('PUBLIC_URL', '').strip():
        print('Chat Gateway: disabled (public access mode).', flush=True)
        return 0
    stage('loading probe configuration')
    from . import chat
    from .chat_diagnostics import classify

    if chat.gateway() is None or chat.reply_mode() is None:
        print('Chat Gateway: unavailable (configuration missing or invalid).', file=sys.stderr, flush=True)
        return 1
    try:
        chat.check_gateway(notify=stage)
    except chat.ChatError as exc:
        detail = classify(exc.__cause__) if exc.__cause__ is not None else str(exc)
        print(f'Chat Gateway: unavailable ({detail}).', file=sys.stderr, flush=True)
        return 1
    print('Chat Gateway: ready (authenticated model discovery).', flush=True)
    return 0


def run_worker(command):
    try:
        result = subprocess.run(command, stdin=subprocess.DEVNULL, timeout=PROBE_TIMEOUT)
    except subprocess.TimeoutExpired:
        print(f'Chat Gateway: unavailable (probe deadline exceeded: {PROBE_TIMEOUT}s).', file=sys.stderr, flush=True)
        return 1
    except OSError:
        print('Chat Gateway: unavailable (probe launch failed).', file=sys.stderr, flush=True)
        return 1
    if result.returncode not in (0, 1):
        print(f'Chat Gateway: unavailable (probe exited {result.returncode}).', file=sys.stderr, flush=True)
        return 1
    return result.returncode


def main():
    return run_worker([sys.executable, '-u', '-m', 'neon_explain.chat_readiness', '--probe'])


if __name__ == '__main__':
    sys.exit(probe() if sys.argv[1:] == ['--probe'] else main())
