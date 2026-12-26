"""The window's side of the render worker: starts the process and relays messages as a Qt signal.

A thread reads the worker's replies, so the window never waits while a page's picture (tens of MB) comes in and
is turned into a QImage; the messages themselves are handled in the window's own thread, in order.
"""
import multiprocessing
import queue
import threading
import time

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QImage

from reed import renderworker


class RenderClient(QObject):
    message = Signal(dict)
    restarted = Signal()      # the worker died (e.g. a broken PDF crashed MuPDF) and was started again
    _arrived = Signal()       # (from the reading thread) there's something in the queue

    def __init__(self, parent=None):
        super().__init__(parent)
        self._ctx = multiprocessing.get_context("spawn")    # never fork a Qt process
        self._closing = False
        self._arrived.connect(self._drain)
        self._start()

    def _start(self):
        self._conn, child_conn = self._ctx.Pipe(duplex=True)
        self._proc = self._ctx.Process(target=renderworker.main, args=(child_conn,), daemon=True)
        self._proc.start()
        child_conn.close()
        self._queue = queue.SimpleQueue()                   # messages read, not handled yet; None: the worker is gone
        self._reader = threading.Thread(target=self._read, args=(self._conn, self._queue), daemon=True)
        self._reader.start()

    def _read(self, conn, received):
        try:
            while True:
                try:
                    msg = conn.recv()
                    if msg.get("picture"):
                        data = conn.recv_bytes()
                        msg["image"] = QImage(data, msg["w"], msg["h"], msg["stride"],
                                              QImage.Format_RGB888).convertToFormat(QImage.Format_RGB32)
                except (EOFError, OSError):
                    msg = None
                received.put(msg)
                self._arrived.emit()
                if msg is None:
                    return
        except RuntimeError:                                # the window (and this object) is already gone
            pass

    def _restart(self):
        if self._closing:
            return
        if self._proc.is_alive():
            self._proc.kill()
        self._reader.join(1.0)                              # (it ends when the worker does)
        self._conn.close()
        self._start()
        self.restarted.emit()

    def send(self, msg: dict):
        try:
            self._conn.send(msg)
        except (BrokenPipeError, OSError, EOFError):
            self._restart()

    def _drain(self):
        while True:
            try:
                msg = self._queue.get_nowait()
            except queue.Empty:
                return
            if msg is None:
                self._restart()
                return
            self.message.emit(msg)

    def wait(self, done, timeout: float) -> bool:
        """Process incoming messages until done() is true or timeout (s) passes. Returns done()."""
        deadline = time.monotonic() + timeout
        while not done():
            left = deadline - time.monotonic()
            if left <= 0:
                return False
            try:
                msg = self._queue.get(timeout=left)
            except queue.Empty:
                return False
            if msg is None:
                self._restart()
                return False
            self.message.emit(msg)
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
        self._closing = True
        try:
            self._conn.send({"op": "quit"})
        except (BrokenPipeError, OSError):
            pass
        self._proc.join(0.5)
        if self._proc.is_alive():
            self._proc.kill()
