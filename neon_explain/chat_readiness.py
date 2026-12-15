"""Read-only gateway readiness check for deployment startup."""
import os
import sys
from . import chat
from .chat_diagnostics import classify


def main():
    if os.getenv('PUBLIC_URL', '').strip():
        print('Chat Gateway: disabled (public access mode).')
        return 0
    if chat.gateway() is None or chat.reply_mode() is None:
        print('Chat Gateway: unavailable (configuration missing or invalid).', file=sys.stderr)
        return 1
    try:
        chat.check_gateway()
    except chat.ChatError as exc:
        # ChatError messages in check_gateway are fixed strings or an HTTP status.
        detail = classify(exc.__cause__) if exc.__cause__ is not None else str(exc)
        print(f'Chat Gateway: unavailable ({detail}).', file=sys.stderr)
        return 1
    print('Chat Gateway: ready (authenticated model discovery).')
    return 0


if __name__ == '__main__':
    sys.exit(main())
