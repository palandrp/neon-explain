"""Transport-level limits shared by the browser chat and MCP adapters."""
import re
import socket
import threading
import time
from .json_codec import decode


class BodyError(ValueError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class SocketDeadline:
    """Interrupt blocking socket I/O at a wall-clock deadline, not per read."""
    def __init__(self, sock, seconds, direction=socket.SHUT_RDWR):
        self.end = time.monotonic() + seconds
        self.sock = sock
        self.direction = direction
        self.timer = threading.Timer(seconds, self._interrupt)
        self.timer.daemon = True
        self.timer.start()

    def _interrupt(self):
        try:
            self.sock.shutdown(self.direction)
        except OSError:
            pass

    def check(self):
        if time.monotonic() >= self.end:
            raise TimeoutError('HTTP deadline exceeded.')

    def cancel(self):
        self.timer.cancel()


def read_json_body(headers, stream, limit):
    content_types = headers.get_all('Content-Type', [])
    if len(content_types) != 1 or content_types[0].split(';', 1)[0].strip().lower() != 'application/json':
        raise BodyError(415, 'JSON required.')
    if headers.get_all('Transfer-Encoding', []) or headers.get_all('Content-Encoding', []):
        raise BodyError(400, 'Encoded request bodies are not supported.')
    lengths = headers.get_all('Content-Length', [])
    if len(lengths) != 1 or not re.fullmatch(r'[0-9]{1,10}', lengths[0]):
        raise BodyError(400, 'Invalid content length.')
    size = int(lengths[0])
    if not 0 < size <= limit:
        raise BodyError(413, 'Request too large or empty.')
    try:
        raw = stream.read(size)
        if len(raw) != size:
            raise ValueError('Incomplete body.')
        return decode(raw)
    except (ValueError, UnicodeError, OSError) as exc:
        raise BodyError(400, 'Invalid or incomplete JSON.') from exc
