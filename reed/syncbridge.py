"""Syncing with the home server while reed is open: when it opens or you come back to its window, a moment after
anything changes here (the library, the planner, check marks; reading positions once you leave the book), every
15 seconds while it's in front (to get what changed elsewhere), and once more when it closes. Also the "Sync"
window (log in to the server) and the library's sync button. The sync itself runs in a background thread (reed.syncclient)."""
import os
import threading
import time

from PySide6.QtCore import QObject, QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
                               QToolButton, QToolTip, QVBoxLayout)

from reed import icons, theme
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

class SyncButton(QToolButton):
    """A click syncs now (or, when not logged in yet, opens the Sync window); a right-click opens the Sync window.
    It turns while a sync runs."""
    IDLE_TIP = "Sync now  (right-click: sync settings)"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.manager = None                        # set by the main window
        self.setIconSize(QSize(20, 20))
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.state, self.angle = "idle", 0
        self._spin = QTimer(self, interval=30)
        self._spin.timeout.connect(self._turn)
        self.clicked.connect(self.sync_now)
        self._set("idle", self.IDLE_TIP)

    def attach(self, manager):
        self.manager = manager
        manager.started.connect(self.started)
        manager.finished.connect(self.finished)

    def contextMenuEvent(self, event):
        event.accept()
        self.open_settings()

    def open_settings(self):
        if self.manager:
            SyncDialog(self.manager, self.window()).exec()

    def sync_now(self):
        if not self.manager:
            return
        if not self.manager.client.logged_in:
            self.open_settings()                   # nowhere to sync with yet: log in to the server
            return
        self.manager.sync_now()

    def started(self):
        self._set("syncing", "Syncing…")

    def finished(self, result):
        if result["ok"]:
            self._set("idle", f"Synced at {time.strftime('%H:%M')} — {result['note']}. " + self.IDLE_TIP)
            return
        self._set("error", f"{result['note']}\n(Right-click: sync settings)")
        if self.underMouse():
            QToolTip.showText(self.mapToGlobal(QPoint(0, self.height())), self.toolTip(), self)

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
