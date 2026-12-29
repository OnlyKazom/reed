"""Syncing with the home server while reed is open: when it opens or you come back to its window, a moment after
anything changes here (the library, the planner, check marks; reading positions once you leave the book), every
15 seconds while it's in front (to get what changed elsewhere), and once more when it closes. Also the "Sync"
window (log in to the server) and the library's sync button. The sync itself runs in a background thread (reed.syncclient)."""
import math
import os
import threading
import time

from PySide6.QtCore import QObject, QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import (QAbstractButton, QApplication, QDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
                               QToolTip, QVBoxLayout)

from reed import anim, theme
from reed.space import sparkle
from reed.syncclient import Client, find_servers
from reed.syncd import PORT


class SyncManager(QObject):
    started = Signal()
    finished = Signal(dict)
    _done = Signal(dict)
    _ask = Signal(list, list, object)

    def __init__(self, window, client=None, library_factory=None):
        super().__init__(window)
        self.window = window
        self.client = client or Client()
        self._library = library_factory
        self.busy = False
        self.last = None                                   # the last result
        self._seen = None                                  # files' times at the last sync
        self._done.connect(self._finish)
        self._ask.connect(self._question)
        self._soon = QTimer(self, singleShot=True, interval=1000)
        self._soon.timeout.connect(self.sync_now)
        self._watch = QTimer(self, interval=1000)          # something changed here: sync in a moment
        self._watch.timeout.connect(self._check)
        self._every = QTimer(self, interval=15_000)        # what changed on the other devices
        self._every.timeout.connect(self._tick)
        self._ended = 0.0                                  # when the last sync ended (monotonic)

    def start(self):
        self._watch.start()
        self._every.start()
        QApplication.instance().applicationStateChanged.connect(self._app_state)
        QTimer.singleShot(1500, self.sync_now)

    def _app_state(self, state):
        if state == Qt.ApplicationActive and time.monotonic() - self._ended > 5:
            self.sync_now()                                # back in reed's window

    def _tick(self):
        if QApplication.applicationState() == Qt.ApplicationActive:
            self.sync_now()

    def library(self):
        if self._library:
            return self._library()
        from reed.syncpc import PcLibrary
        return PcLibrary()

    def _reading(self):
        stack = getattr(self.window, "stack", None)
        return stack is not None and stack.currentWidget() is getattr(self.window, "reader", None)

    def _stamps(self, with_settings=False):
        lib = self.window.library.store.path
        paths = [lib, os.path.join(os.path.dirname(lib), "planner.json")]
        if with_settings:                                  # check marks, and positions (saved often while reading)
            paths.append(self.window.settings.fileName())
        out = []
        for p in paths:
            try:
                out.append(os.path.getmtime(p))
            except OSError:
                out.append(0)
        return out

    def _check(self):
        if not self.client.logged_in or self.busy or self._seen is None or self._soon.isActive():
            return
        now = self._stamps(with_settings=not self._reading())     # positions go once you leave the book
        if now != self._seen[:len(now)]:
            self._soon.start()

    # ---- one sync

    def sync_now(self):
        if not self.client.logged_in or self.busy:
            return
        self.busy = True
        self._soon.stop()
        self.started.emit()
        self.window.sync_flush()
        lib = self.library()
        threading.Thread(target=lambda: self._done.emit(self.client.sync_once(lib, self._decide)), daemon=True).start()

    def _finish(self, result):
        self.busy = False
        self._ended = time.monotonic()
        self.last = dict(result, at=time.time())
        if result["ok"] and result.get("changed"):
            self.window.sync_reload(result["moved"], result["trashed"])
        self._seen = self._stamps(with_settings=True)
        self.finished.emit(self.last)

    def sync_before_closing(self):
        """reed is closing: share what changed since the last sync (waits a few seconds at most)."""
        if not self.client.logged_in or self.busy or self._seen == self._stamps(with_settings=True):
            return
        self.window.sync_flush()
        t = threading.Thread(target=lambda: self.client.sync_once(self.library(), lambda *_: False), daemon=True)
        t.start()
        t.join(20)

    # ---- a lot would be deleted at once: ask (the sync thread waits)

    def _decide(self, delete_server, delete_here):
        box = {"yes": False, "done": threading.Event()}
        self._ask.emit(delete_server, delete_here, box)
        box["done"].wait(300)
        return box["yes"]

    def _question(self, delete_server, delete_here, box):
        lines = []
        if delete_here:
            lines.append(f"Remove {len(delete_here)} book(s) from this computer: " + ", ".join(delete_here[:8])
                         + (" …" if len(delete_here) > 8 else ""))
        if delete_server:
            lines.append(f"Remove {len(delete_server)} book(s) from the server and your other devices: "
                         + ", ".join(delete_server[:8]) + (" …" if len(delete_server) > 8 else ""))
        r = QMessageBox.question(self.window, "Delete these books?",
                                 "This sync would delete a lot at once:\n\n" + "\n\n".join(lines)
                                 + "\n\nDelete them? (No keeps everything everywhere.)")
        box["yes"] = r == QMessageBox.Yes
        box["done"].set()


# ---------------------------------------------------------------------- the Sync window

class SyncDialog(QDialog):
    """Logged in: who and where, and Log out. Not yet: finds the server and asks for the name and password
    (or, on a server without an account, creates it)."""
    _found = Signal(list)

    def __init__(self, manager, parent=None):
        super().__init__(parent)
        self.manager, self.client = manager, manager.client
        self.setWindowTitle("Sync")
        self.setMinimumWidth(440)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(24, 20, 24, 18)
        self.lay.setSpacing(10)
        self._found.connect(self._on_found)
        self.server = None
        self._build()

    def _clear(self):
        def drop(layout):
            while layout.count():
                item = layout.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
                elif item.layout():
                    drop(item.layout())
        drop(self.lay)

    def _buttons(self, *buttons):
        row = QHBoxLayout()
        row.addStretch(1)
        for b in buttons:
            row.addWidget(b)
        self.lay.addLayout(row)

    def _build(self):
        self._clear()
        self.lay.addWidget(QLabel("Sync with your home server", objectName="panelTitle"))
        if self.client.logged_in:
            self.lay.addWidget(QLabel(f"Logged in to {self.client.server_name} as {self.client.user}. reed syncs by "
                                      "itself while it's open: your other devices get the changes from the server, "
                                      "even when this computer is off.", wordWrap=True))
            last = self.manager.last
            if last:
                self.lay.addWidget(QLabel(f"{time.strftime('%H:%M', time.localtime(last['at']))} — {last['note']}",
                                          objectName="dim", wordWrap=True))
            out = QPushButton("Log out", objectName="ghost")
            out.clicked.connect(self._logout)
            close = QPushButton("Close")
            close.clicked.connect(self.accept)
            self._buttons(out, close)
            return
        self.where = QLabel("Looking for the server on your Wi-Fi…", objectName="dim", wordWrap=True)
        self.lay.addWidget(self.where)
        self.address = QLineEdit(placeholderText="The server's address, e.g. 192.168.1.20")
        self.address.hide()
        self.address.editingFinished.connect(self._typed_address)
        self.lay.addWidget(self.address)
        self.user = QLineEdit(placeholderText="Name")
        self.password = QLineEdit(placeholderText="Password", echoMode=QLineEdit.Password)
        self.again = QLineEdit(placeholderText="Password again", echoMode=QLineEdit.Password)
        self.again.hide()
        for w in (self.user, self.password, self.again):
            self.lay.addWidget(w)
            w.returnPressed.connect(self._go)
        self.status = QLabel("", objectName="dim", wordWrap=True)
        self.lay.addWidget(self.status)
        self.go = QPushButton("Log in")
        self.go.setEnabled(False)
        self.go.clicked.connect(self._go)
        cancel = QPushButton("Cancel", objectName="ghost")
        cancel.clicked.connect(self.reject)
        self._buttons(cancel, self.go)
        threading.Thread(target=lambda: self._found.emit(find_servers()), daemon=True).start()

    def _on_found(self, servers):
        if not servers:
            self.where.setText("No server found on this Wi-Fi. Is the server on? You can also type its address:")
            self.address.show()
            return
        self._use(servers[0])

    def _typed_address(self):
        host = self.address.text().strip()
        if not host:
            return
        from reed.syncclient import _hello
        r = _hello(host, PORT, 3)
        if r is None:
            self.status.setText(f"No reed server answers at {host}.")
            return
        c, h = r
        c.sock.close()
        self._use({"host": host, "port": PORT, "server": h["server"], "name": h.get("name", host), "account": h.get("account")})

    def _use(self, server):
        self.server = server
        self.address.hide()
        self.go.setEnabled(True)
        if server["account"]:
            self.where.setText(f"Server: {server['name']} ({server['host']}). Log in with your name and password.")
            self.go.setText("Log in")
        else:
            self.where.setText(f"Server: {server['name']} ({server['host']}). It has no account yet — choose a name "
                               "and a password. You'll log in with them on your other devices.")
            self.again.show()
            self.go.setText("Create account")
        self.user.setFocus()

    def _go(self):
        if not self.server or not self.go.isEnabled():
            return
        user, pw = self.user.text().strip(), self.password.text()
        create = not self.server["account"]
        if not user or not pw:
            self.status.setText("Type a name and a password.")
            return
        if create and pw != self.again.text():
            self.status.setText("The two passwords aren't the same.")
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            err = self.client.login(self.server["host"], self.server["port"], user, pw, create=create)
        finally:
            QApplication.restoreOverrideCursor()
        if err:
            self.status.setText(err)
            return
        self.manager.sync_now()
        self._build()

    def _logout(self):
        self.client.logout()
        self._build()


# ---------------------------------------------------------------------- the library's sync button

class SyncButton(QAbstractButton):
    """The sync star (top right of the library). A click syncs now (or, when not logged in yet, opens the Sync
    window) and turns it once all the way round; holding it, or a right-click, opens the Sync window. It turns
    while a sync runs and comes to rest on a quarter turn; red when one failed."""
    IDLE_TIP = "Sync now  ·  hold (or right-click) for sync settings"
    HOLD_MS = 550
    WHIRL_MS = 1000                                # a click turns it once all the way round, this long
    SIZE = 64
    STAR = 8.5

    def __init__(self, parent=None):
        super().__init__(parent)
        self.manager = None                        # set by the main window
        self.setFixedSize(self.SIZE, self.SIZE)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.state, self.angle = "idle", 0
        self._whirl = None                         # (when, from what angle) while a click's full turn runs
        self._spin = QTimer(self, interval=30)
        self._spin.timeout.connect(self._turn)
        self._hold = QTimer(self, singleShot=True, interval=self.HOLD_MS)
        self._hold.timeout.connect(self._held)
        self._pressed_at = None                    # when the press began (for the ring that fills while held)
        self._ring = QTimer(self, interval=16)
        self._ring.timeout.connect(self.update)
        self._was_held = False
        self.clicked.connect(self.sync_now)
        self._set("idle", self.IDLE_TIP)

    def attach(self, manager):
        self.manager = manager
        manager.started.connect(self.started)
        manager.finished.connect(self.finished)

    # click / hold

    def mousePressEvent(self, event):
        self._was_held = False
        if event.button() == Qt.LeftButton:
            self._pressed_at = time.monotonic()
            self._hold.start()
            self._ring.start()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        self._stop_hold()
        if self._was_held:                         # it was a hold, not a click: no sync
            self._was_held = False
            self.setDown(False)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _stop_hold(self):
        self._hold.stop()
        self._ring.stop()
        self._pressed_at = None
        self.update()

    def _held(self):
        self._stop_hold()
        self._was_held = True
        self.setDown(False)
        self.open_settings()

    def contextMenuEvent(self, event):
        event.accept()
        self.open_settings()

    def enterEvent(self, event):
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.update()
        super().leaveEvent(event)

    def open_settings(self):
        if self.manager:
            SyncDialog(self.manager, self.window()).exec()

    def sync_now(self):
        if not self.manager:
            return
        if not self.manager.client.logged_in:
            self.open_settings()                   # nowhere to sync with yet: log in to the server
            return
        self._whirl = (time.monotonic(), self.angle)
        self._spin.start()
        self.manager.sync_now()

    def started(self):
        self._set("syncing", "Syncing…")

    def finished(self, result):
        if result["ok"]:
            self._set("idle", f"Synced at {time.strftime('%H:%M')} — {result['note']}. " + self.IDLE_TIP)
            return
        self._set("error", f"{result['note']}\n(Hold or right-click: sync settings)")
        if self.underMouse():
            QToolTip.showText(self.mapToGlobal(QPoint(0, self.height())), self.toolTip(), self)

    def _set(self, state, tip):
        self.state = state
        self.setToolTip(tip)
        if state == "syncing":
            self._spin.start()                     # (once done, it turns on to the next quarter turn and rests)
        self.update()

    def _turn(self):
        if self._whirl is not None:                # a click: one full turn, slowing to the end
            t0, a0 = self._whirl
            t = (time.monotonic() - t0) * 1000 / self.WHIRL_MS
            self.angle = a0 + 360 * anim.out_cubic(min(1.0, t))
            if t >= 1:
                self._whirl = None
            self.update()
            return
        rest = self.angle % 90                     # (a quarter turn on, the star looks just the same)
        if self.state != "syncing" and rest == 0:
            self.angle = 0
            self._spin.stop()
        else:
            self.angle += 4 if self.state == "syncing" else min(4, 90 - rest)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.translate(self.width() / 2, self.height() / 2)
        p.setPen(Qt.NoPen)
        color = QColor(theme.DANGER) if self.state == "error" else QColor(200, 220, 255)
        lit = 1.0 if self.underMouse() or self.isDown() else 0.0
        if self.state == "syncing":
            lit = 0.5 + 0.5 * math.sin(math.radians(self.angle * 2))       # it breathes while it works
        r = self.STAR
        glow = QRadialGradient(QPointF(0, 0), r * 3.6)
        g = QColor(color)
        g.setAlphaF(0.5 + 0.3 * lit)
        glow.setColorAt(0, g)
        g.setAlphaF(0.1 + 0.08 * lit)
        glow.setColorAt(0.4, g)
        g.setAlphaF(0)
        glow.setColorAt(1, g)
        p.setBrush(glow)
        p.drawEllipse(QPointF(0, 0), r * 3.6, r * 3.6)
        p.save()
        p.rotate(self.angle)
        rays = QRadialGradient(QPointF(0, 0), r * 2.6)
        rays.setColorAt(0, QColor(255, 255, 255))
        rays.setColorAt(0.3, color.lighter(115))
        c2 = QColor(color)
        c2.setAlphaF(0)
        rays.setColorAt(1, c2)
        p.setBrush(rays)
        p.drawPath(sparkle(r))
        p.restore()
        p.setBrush(QColor(255, 255, 255))
        p.drawEllipse(QPointF(0, 0), r * 0.45, r * 0.45)
        if self._pressed_at is not None:           # held: a thin ring fills round it; full = the Sync window
            t = min(1.0, (time.monotonic() - self._pressed_at) * 1000 / self.HOLD_MS)
            if t > 0.15:
                p.setPen(QPen(QColor(255, 255, 255, 220), 1.6, Qt.SolidLine, Qt.RoundCap))
                p.setBrush(Qt.NoBrush)
                ring = r * 3.2
                p.drawArc(QRectF(-ring, -ring, 2 * ring, 2 * ring), 90 * 16, round(-360 * 16 * (t - 0.15) / 0.85))
