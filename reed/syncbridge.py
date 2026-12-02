"""While reed is open, the sync helper (reed.syncd) talks to it before and after a sync:
"flush" — save the reading position and everything else to disk; "reload" — read the library again.
Also the "Pair a tablet" dialog, which shows the code the tablet asks for, and the library's sync button."""
import json
import os
import secrets
import threading
import time

from PySide6.QtCore import QObject, QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QToolButton, QToolTip, QVBoxLayout, QWidget

from reed import icons, syncd, theme


class SyncBridge(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.server = QLocalServer(self)
        path = syncd.runtime_socket()
        probe = QLocalSocket()
        probe.connectToServer(path)
        if probe.waitForConnected(200):                    # another reed window already answers the helper
            probe.disconnectFromServer()
            return
        QLocalServer.removeServer(path)
        self.server.setSocketOptions(QLocalServer.UserAccessOption)
        self.server.listen(path)
        self.server.newConnection.connect(self._accept)

    def _accept(self):
        while self.server.hasPendingConnections():
            s = self.server.nextPendingConnection()
            s.readyRead.connect(lambda s=s: self._read(s))
            s.disconnected.connect(s.deleteLater)

    def _read(self, s):
        while s.canReadLine():
            try:
                msg = json.loads(bytes(s.readLine()).decode())
            except ValueError:
                continue
            if msg.get("op") == "flush":
                self.window.sync_flush()
            elif msg.get("op") == "reload":
                self.window.sync_reload(msg.get("moved", {}), msg.get("trashed", []))
            s.write(b'{"ok": true}\n')
            s.flush()


# ---------------------------------------------------------------------- pairing

def paired_devices():
    return syncd.read_json(os.path.join(syncd.data_dir(), "devices.json"), {})


def unpair(device_id):
    d = paired_devices()
    d.pop(device_id, None)
    syncd.write_json(os.path.join(syncd.data_dir(), "devices.json"), d)
    try:
        os.remove(os.path.join(syncd.data_dir(), f"base-{device_id}.json"))
    except OSError:
        pass


class PairDialog(QDialog):
    """Shows a 6-digit code (valid for 10 minutes) and the tablets already paired."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Sync with a tablet")
        self.setMinimumWidth(460)
        self.known = {k: v.get("paired") for k, v in paired_devices().items()}
        code = f"{secrets.randbelow(10 ** 6):06d}"
        syncd.write_json(os.path.join(syncd.data_dir(), "pairing.json"),
                         {"code": code, "expires": int(time.time() * 1000) + 10 * 60 * 1000})
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 18)
        lay.setSpacing(10)
        title = QLabel("Pair a tablet", objectName="panelTitle")
        lay.addWidget(title)
        lay.addWidget(QLabel("On the tablet, open reed → Settings → Sync with computer, pick this computer "
                             f"(“{syncd.Helper().me['name']}”) and type this code:", wordWrap=True))
        self.code = QLabel(" ".join(code[:3]) + "   " + " ".join(code[3:]), alignment=Qt.AlignCenter)
        self.code.setStyleSheet(f"font-size: 30pt; font-weight: 600; color: {theme.ACCENT.name()}; padding: 10px;")
        lay.addWidget(self.code)
        self.status = QLabel("Keep this window open while you type it. The code works once.", objectName="dim", wordWrap=True)
        lay.addWidget(self.status)
        self.list = QVBoxLayout()
        lay.addLayout(self.list)
        self._fill()
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(close)
        lay.addLayout(row)
        self.timer = QTimer(self, interval=1000)
        self.timer.timeout.connect(self._poll)
        self.timer.start()

    def _fill(self):
        while self.list.count():
            w = self.list.takeAt(0).widget()
            if w:
                w.deleteLater()
        devices = paired_devices()
        if devices:
            self.list.addWidget(QLabel("Paired:", objectName="dim"))
        for dev_id, d in devices.items():
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            h.addWidget(QLabel(d.get("name", "tablet")), 1)
            b = QPushButton("Unpair", objectName="ghost")
            b.clicked.connect(lambda _=False, i=dev_id: (unpair(i), self._fill()))
            h.addWidget(b)
            self.list.addWidget(row)

    def _poll(self):
        devices = paired_devices()
        new = [k for k, v in devices.items() if self.known.get(k) != v.get("paired")]    # new, or paired again
        if new:
            self.known = {k: v.get("paired") for k, v in devices.items()}
            name = devices[new[0]].get("name", "the tablet")
            self.status.setText(f"Paired with {name} ✓ — it syncs by itself from now on.")
            self.code.setText("✓")
            self._fill()

    def done(self, r):
        self.timer.stop()
        try:
            os.remove(os.path.join(syncd.data_dir(), "pairing.json"))       # an unused code stops working
        except OSError:
            pass
        super().done(r)


# ---------------------------------------------------------------------- the library's sync button

class SyncButton(QToolButton):
    """A click asks the tablet to sync now (reed on it listens while it's open); a right-click opens the sync
    settings. It turns while a sync runs: the helper tells the open app when one starts and ends."""
    nudged = Signal(object)                    # None, or why no tablet could be reached (from a background thread)
    IDLE_TIP = "Sync with the tablet now  (right-click: sync settings)"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setIconSize(QSize(20, 20))
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.state, self.angle = "idle", 0
        self._spin = QTimer(self, interval=30)
        self._spin.timeout.connect(self._turn)
        self._waiting = QTimer(self, singleShot=True, interval=30000)      # nudged, but no sync came: stop turning
        self._waiting.timeout.connect(lambda: self._set("idle", self.IDLE_TIP))
        self.clicked.connect(self.sync_now)
        self.nudged.connect(self._nudged)
        self._set("idle", self.IDLE_TIP)

    def contextMenuEvent(self, event):
        event.accept()
        self.open_settings()

    def open_settings(self):
        PairDialog(self.window()).exec()

    def sync_now(self):
        devices = paired_devices()
        if not devices:
            self.open_settings()                   # nothing to sync with yet: pair a tablet
            return
        if self.state == "syncing":
            return
        self._set("syncing", "Asking the tablet to sync…")
        server = syncd.Helper().me["id"]

        def ask():
            errors = [syncd.nudge(d, server) for d in devices.values()]
            self.nudged.emit(None if None in errors else errors[0])
        threading.Thread(target=ask, daemon=True).start()

    def _nudged(self, error):
        if error is None:
            self._waiting.start()                  # it's on its way: started() / finished() follow
            return
        self._set("error", f"Couldn't reach the tablet: {error}.\n"
                           "It syncs by itself whenever reed is open on it.  (Right-click: sync settings)")
        QToolTip.showText(self.mapToGlobal(QPoint(0, self.height())), self.toolTip(), self)

    def started(self):
        self._waiting.stop()
        self._set("syncing", "Syncing with the tablet…")

    def finished(self):
        self._waiting.stop()
        self._set("idle", f"Synced at {time.strftime('%H:%M')}. " + self.IDLE_TIP)

    def _set(self, state, tip):
        self.state = state
        self.setToolTip(tip)
        if state == "syncing":
            self._spin.start()
        else:
            self._spin.stop()
            self.angle = 0
        self._paint()

    def _turn(self):
        self.angle = (self.angle + 10) % 360
        self._paint()

    def _paint(self):
        plain = theme.ON_DARK if getattr(self, "on_dark", False) else theme.TEXT        # (white over a dark picture)
        color = {"syncing": plain.name(), "error": theme.DANGER.name()}.get(self.state, plain.name())
        base = icons.icon("sync", color)
        if not self.angle:
            self.setIcon(base)
            return
        dpr = self.devicePixelRatioF()
        n = round(20 * dpr)
        out = QPixmap(n, n)
        out.fill(Qt.transparent)
        p = QPainter(out)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.translate(n / 2, n / 2)
        p.rotate(self.angle)
        p.drawPixmap(-n // 2, -n // 2, base.pixmap(n, n))
        p.end()
        out.setDevicePixelRatio(dpr)
        self.setIcon(QIcon(out))
