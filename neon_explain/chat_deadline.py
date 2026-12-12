"""A renewable inactivity deadline with a nonrenewable total request budget."""
import socket
import threading
import time


class ActivityDeadline:
    """Interrupt even a blocking/slow-drip read; only explicit progress renews.

    One watchdog per request, not one Timer per streamed token. Expired and
    cancelled watchdogs cannot be revived by a late event.
    """
    def __init__(self, sock, idle_seconds, total_seconds):
        if not 0 < idle_seconds <= total_seconds:
            raise ValueError('Invalid agent deadlines.')
        self.sock = sock
        self.idle_seconds = idle_seconds
        now = time.monotonic()
        self.idle_end = now + idle_seconds
        self.total_end = now + total_seconds
        self._condition = threading.Condition()
        self._cancelled = False
        self._expired = None
        self._thread = threading.Thread(target=self._watch, daemon=True)
        self._thread.start()

    def _reason(self, now):
        # Absolute budget wins when both have expired.
        if self._expired:
            return self._expired
        if now >= self.total_end:
            return 'total'
        if now >= self.idle_end:
            return 'idle'
        return None

    def reason(self):
        with self._condition:
            return self._reason(time.monotonic())

    def check(self):
        if self.reason():
            raise TimeoutError('Agent deadline exceeded.')

    def touch(self):
        with self._condition:
            now = time.monotonic()
            if self._cancelled or self._reason(now):
                raise TimeoutError('Agent deadline exceeded.')
            self.idle_end = min(now + self.idle_seconds, self.total_end)
            self._condition.notify()

    def _watch(self):
        with self._condition:
            while not self._cancelled:
                now = time.monotonic()
                reason = self._reason(now)
                if reason:
                    self._expired = reason
                    try:
                        self.sock.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                    return
                self._condition.wait(min(self.idle_end, self.total_end) - now)

    def cancel(self):
        with self._condition:
            self._cancelled = True
            self._condition.notify()
        self._thread.join()
