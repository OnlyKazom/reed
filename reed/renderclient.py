"""The window's side of the render worker: starts the process and relays messages as a Qt signal."""
import multiprocessing
import time

from PySide6.QtCore import QObject, QSocketNotifier, Signal

from reed import renderworker


class RenderClient(QObject):
    message = Signal(dict)
    restarted = Signal()      # the worker died (e.g. a broken PDF crashed MuPDF) and was started again

    def __init__(self, parent=None):
        super().__init__(parent)
        self._ctx = multiprocessing.get_context("spawn")    # never fork a Qt process
        self._proc = self._conn = self._notifier = None
        self._start()

    def _start(self):
        parent_conn, child_conn = self._ctx.Pipe(duplex=True)
        self._proc = self._ctx.Process(target=renderworker.main, args=(child_conn,), daemon=True)
        self._proc.start()
        child_conn.close()
        self._conn = parent_conn
        self._notifier = QSocketNotifier(parent_conn.fileno(), QSocketNotifier.Read, self)
        self._notifier.activated.connect(self._drain)

    def _restart(self):
        if self._notifier is not None:
            self._notifier.setEnabled(False)
            self._notifier.deleteLater()
        try:
            self._conn.close()
        except OSError:
            pass
        if self._proc.is_alive():
            self._proc.kill()
        self._start()
        self.restarted.emit()

    def send(self, msg: dict):
        try:
            self._conn.send(msg)
        except (BrokenPipeError, OSError, EOFError):
            self._restart()

    def _drain(self, *_):
        try:
            while self._conn.poll():
                self.message.emit(self._conn.recv())
        except (EOFError, OSError):
            self._restart()

    def wait(self, done, timeout: float) -> bool:
        """Process incoming messages until done() is true or timeout (s) passes. Returns done()."""
        deadline = time.monotonic() + timeout
        while not done():
            left = deadline - time.monotonic()
            if left <= 0:
                return False
            try:
                if self._conn.poll(left):
                    self.message.emit(self._conn.recv())
            except (EOFError, OSError):
                self._restart()
                return False
        return True

    def request(self, msg: dict, reply_op: str, timeout: float = 60.0):
        """Send msg and wait for the matching reply (same op + path). None on timeout."""
        box = []

        def catch(m):
            if m.get("op") == reply_op and m.get("path") == msg.get("path"):
                box.append(m)

        self.message.connect(catch)
        try:
            self.send(msg)
            self.wait(lambda: bool(box), timeout)
        finally:
            self.message.disconnect(catch)
        return box[0] if box else None

    def shutdown(self):
        try:
            self._conn.send({"op": "quit"})
        except (BrokenPipeError, OSError):
            pass
        self._proc.join(0.5)
        if self._proc.is_alive():
            self._proc.kill()
