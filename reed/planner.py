"""The planner: deadlines (in the library) and a to-do list for each folder.

Kept in ~/.local/share/reed/planner.json, apart from the library, so syncing the library never touches it:
    {"deadlines": [{"id", "title", "date": "YYYY-MM-DD", "done": bool, "done_at": ms}],
     "todos": {folder id: [{"id", "text", "done": bool, "done_at": ms}]}}      (to-dos in your order)

The panel sits above "Recently opened": deadlines while you're in the library (closest first, with
how many days are left), the folder's to-do list inside a folder (drag to reorder). Finished ones
stay reachable under "Completed".
"""
import json
import os
import time
import uuid

from PySide6.QtCore import QDate, QEvent, QObject, QPointF, QRect, QRectF, QSize, Qt, QStandardPaths, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (QAbstractItemView, QDateEdit, QDialog, QDialogButtonBox, QFrame, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QPushButton, QStyledItemDelegate, QToolButton,
                               QVBoxLayout, QWidget)

from reed import anim, frames, icons, theme
from reed.board import paint_check
from reed.frames import Menu

ID_ROLE = Qt.UserRole
RING_W = 34
SETTLE_MS = 650          # a just-ticked item stays put this long (the tick animates) before moving away


def now_ms() -> int:
    return int(time.time() * 1000)


class Planner(QObject):
    changed = Signal()

    def __init__(self, path=None):
        super().__init__()
        base = QStandardPaths.writableLocation(QStandardPaths.GenericDataLocation)
        self.path = path or os.path.join(base, "reed", "planner.json")
        self.data = {"deadlines": [], "todos": {}}
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict):
                self.data.update(d)
        except (OSError, ValueError):
            pass

    def reload(self):
        """Read the file again (a sync changed it)."""
        self.data = {"deadlines": [], "todos": {}}
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict):
                self.data.update(d)
        except (OSError, ValueError):
            pass
        self.changed.emit()

    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)
        self.changed.emit()

    # ---- deadlines

    def deadlines(self, done=False):
        items = [d for d in self.data["deadlines"] if bool(d.get("done")) == done]
        if done:
            return sorted(items, key=lambda d: -d.get("done_at", 0))
        return sorted(items, key=lambda d: (d["date"], d["title"].lower()))

    def add_deadline(self, title, date: str):
        self.data["deadlines"].append({"id": uuid.uuid4().hex[:10], "title": title, "date": date, "done": False})
        self.save()

    def _find(self, ident, fid=None):
        lst = self.data["deadlines"] if fid is None else self.data["todos"].get(fid, [])
        return next((x for x in lst if x["id"] == ident), None)

    def update_deadline(self, ident, title, date):
        d = self._find(ident)
        if d:
            d["title"], d["date"] = title, date
            self.save()

    # ---- to-dos

    def todos(self, fid, done=False):
        items = [t for t in self.data["todos"].get(fid, []) if bool(t.get("done")) == done]
        return sorted(items, key=lambda t: -t.get("done_at", 0)) if done else items

    def add_todo(self, fid, text):
        self.data["todos"].setdefault(fid, []).append({"id": uuid.uuid4().hex[:10], "text": text, "done": False})
        self.save()

    def rename_todo(self, fid, ident, text):
        t = self._find(ident, fid)
        if t:
            t["text"] = text
            self.save()

    def reorder_todos(self, fid, ids):
        """The open to-dos in this order (the finished ones keep their place after them)."""
        lst = self.data["todos"].get(fid, [])
        pos = {i: k for k, i in enumerate(ids)}
        self.data["todos"][fid] = sorted(lst, key=lambda t: (t.get("done", False), pos.get(t["id"], len(pos))))
        self.save()

    # ---- both

    def set_done(self, ident, done, fid=None):
        x = self._find(ident, fid)
        if x:
            x["done"] = done
            x["done_at"] = now_ms() if done else 0
            self.save()

    def delete(self, ident, fid=None):
        if fid is None:
            self.data["deadlines"] = [d for d in self.data["deadlines"] if d["id"] != ident]
        else:
            self.data["todos"][fid] = [t for t in self.data["todos"].get(fid, []) if t["id"] != ident]
        self.save()


def days_left(date: str):
    """(text, urgency) — urgency: late, soon (≤ 2 days), week, later."""
    d = QDate.fromString(date, "yyyy-MM-dd")
    n = QDate.currentDate().daysTo(d)
    if n < 0:
        return (f"{-n} day{'s' * (-n != 1)} late", "late")
    if n == 0:
        return ("today", "soon")
    if n == 1:
        return ("tomorrow", "soon")
    return (f"in {n} days", "soon" if n <= 2 else ("week" if n <= 7 else "later"))


# ---------------------------------------------------------------------- the rows

class RowDelegate(QStyledItemDelegate):
    """Draws a row: the ring you tick, the text, and for a deadline its date and the days left."""

    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel

    def sizeHint(self, option, index):
        return QSize(100, 48 if self.panel.fid is None else 38)

    def paint(self, p, option, index):
        item = self.panel.item_data(index.data(ID_ROLE))
        if item is None:
            return
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(option.rect).adjusted(2, 1, -2, -1)
        hover = bool(option.state & self.panel.STATE_HOVER)
        if hover:
            p.setPen(Qt.NoPen)
            p.setBrush(theme.ink(option.widget.viewport(), rect=option.rect, alpha=0.08))
            p.drawRoundedRect(r, 8, 8)
        done = bool(item.get("done"))
        ring = QRectF(r.left(), r.top(), RING_W, r.height())
        if not done and not anim.check_progress("plan:" + item["id"]):
            p.setPen(QPen(theme.ink(option.widget.viewport(), rect=option.rect, alpha=0.85 if hover else 0.55), 1.4))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(ring.center(), 7, 7)
        if paint_check(p, ring, done, False, "plan:" + item["id"], theme.ink(option.widget.viewport(), rect=option.rect)):
            QTimer.singleShot(16, self.panel.list.viewport().update)
        text_r = QRectF(ring.right() + 2, r.top(), r.width() - RING_W - 8, r.height())
        font = QFont(option.font)
        font.setStrikeOut(done)
        p.setFont(font)
        fm = QFontMetrics(font)
        if self.panel.fid is None:                        # deadline: title + date, days left on the right
            label, urgency = days_left(item["date"])
            if done:
                label, urgency = "done", "later"
            small = QFont(option.font)
            small.setPointSizeF(small.pointSizeF() * 0.86)
            sfm = QFontMetrics(small)
            lw = sfm.horizontalAdvance(label) + 14
            title_w = text_r.width() - lw - 6
            p.setPen(theme.dim(option.widget.viewport(), option.rect) if done else theme.text(option.widget.viewport(), option.rect))
            p.drawText(QRectF(text_r.left(), text_r.top() + 4, title_w, text_r.height() / 2), Qt.AlignLeft | Qt.AlignVCenter,
                       fm.elidedText(item["title"], Qt.ElideRight, int(title_w)))
            p.setFont(small)
            p.setPen(theme.dim(option.widget.viewport(), option.rect))
            date = QDate.fromString(item["date"], "yyyy-MM-dd").toString("ddd d MMM")
            p.drawText(QRectF(text_r.left(), text_r.center().y(), title_w, text_r.height() / 2 - 4), Qt.AlignLeft | Qt.AlignVCenter, date)
            pill = QRectF(text_r.right() - lw, r.center().y() - 11, lw, 22)
            colors = {"late": (theme.DANGER, 0.22), "soon": (theme.ink(option.widget.viewport(), rect=option.rect), 0.3), "week": (theme.ink(option.widget.viewport(), rect=option.rect), 0.14),
                      "later": (theme.dim(option.widget.viewport(), option.rect), 0.0)}
            fg, bg_a = colors[urgency]
            if bg_a:
                bg = QColor(fg)
                bg.setAlphaF(bg_a)
                p.setPen(Qt.NoPen)
                p.setBrush(bg)
                p.drawRoundedRect(pill, 11, 11)
            f2 = QFont(small)
            f2.setBold(urgency in ("late", "soon"))
            p.setFont(f2)
            p.setPen(QColor(fg).lighter(115) if urgency != "later" else theme.dim(option.widget.viewport(), option.rect))
            p.drawText(pill, Qt.AlignCenter, label)
        else:                                              # to-do: just its text
            p.setPen(theme.dim(option.widget.viewport(), option.rect) if done else theme.text(option.widget.viewport(), option.rect))
            p.drawText(text_r, Qt.AlignLeft | Qt.AlignVCenter, fm.elidedText(item["text"], Qt.ElideRight, int(text_r.width())))
        p.restore()

    # inline renaming of a to-do (double-click)
    def createEditor(self, parent, option, index):
        e = QLineEdit(parent)
        e.setFrame(False)
        return e

    def setEditorData(self, editor, index):
        item = self.panel.item_data(index.data(ID_ROLE))
        editor.setText(item.get("text", "") if item else "")

    def setModelData(self, editor, model, index):
        text = editor.text().strip()
        if text:
            self.panel.planner.rename_todo(self.panel.fid, index.data(ID_ROLE), text)

    def updateEditorGeometry(self, editor, option, index):
        editor.setGeometry(option.rect.adjusted(RING_W + 2, 4, -4, -4))


class PlanList(QListWidget):
    """The list: click the ring to tick; to-dos can be dragged into any order."""

    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.ClickFocus)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.viewport().setAutoFillBackground(False)
        self.setStyleSheet("QListWidget::item:selected, QListWidget::item:hover { background: transparent; }")

    def mousePressEvent(self, event):
        item = self.itemAt(event.position().toPoint())
        if item is not None and event.button() == Qt.LeftButton and event.position().x() < RING_W + 4:
            self.panel.toggle(item.data(ID_ROLE))
            return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        item = self.itemAt(event.position().toPoint())
        if item is not None and event.position().x() >= RING_W + 4:
            self.panel.edit(item)
            return
        super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event):
        item = self.itemAt(event.pos())
        if item is not None:
            self.panel.menu(item, event.globalPos())

    def dropEvent(self, event):
        super().dropEvent(event)
        self.panel.order_changed()


class PlannerPanel(QFrame):
    STATE_HOVER = None                               # set at import (QStyle.State_MouseOver)

    def __init__(self, view, planner):
        super().__init__()
        self.view, self.planner = view, planner
        self.fid = None
        self.showing_done = False
        self._pending = {}

        self.title = QLabel("Deadlines", objectName="panelTitle")
        self.subtitle = QLabel("", objectName="dim")
        self.add_btn = QToolButton()
        self.add_btn.setIcon(icons.icon("plus"))
        self.add_btn.setProperty("iconName", "plus")          # (redrawn white inside dark glass)
        self.add_btn.setCursor(Qt.PointingHandCursor)
        self.add_btn.setFocusPolicy(Qt.NoFocus)
        self.add_btn.clicked.connect(self.start_adding)
        self.list = PlanList(self)
        self.list.setItemDelegate(RowDelegate(self))
        self.empty = QLabel("", objectName="dim", alignment=Qt.AlignCenter)
        self.empty.setWordWrap(True)

        # adding: a name (and for a deadline its date), Enter to add
        self.adder = QWidget()
        al = QHBoxLayout(self.adder)
        al.setContentsMargins(0, 0, 0, 0)
        al.setSpacing(6)
        self.add_text = QLineEdit()
        self.add_text.returnPressed.connect(self.commit_add)
        self.add_text.installEventFilter(self)
        self.add_date = QDateEdit(calendarPopup=True)
        self.add_date.setDisplayFormat("d MMM")
        self.add_date.setFixedWidth(84)
        self.add_date.installEventFilter(self)
        al.addWidget(self.add_text, 1)
        al.addWidget(self.add_date)

        self.done_btn = QPushButton("", objectName="ghost")
        self.done_btn.setCursor(Qt.PointingHandCursor)
        self.done_btn.setFocusPolicy(Qt.NoFocus)
        self.done_btn.clicked.connect(self.toggle_done_view)

        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        tl = QVBoxLayout()
        tl.setSpacing(0)
        tl.addWidget(self.title)
        tl.addWidget(self.subtitle)
        head.addLayout(tl, 1)
        head.addWidget(self.add_btn, 0, Qt.AlignTop)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 14, 10, 8)
        lay.setSpacing(4)
        lay.addLayout(head)
        lay.addSpacing(4)
        lay.addWidget(self.list, 1)
        lay.addWidget(self.empty, 1)
        lay.addWidget(self.adder)
        lay.addWidget(self.done_btn, 0, Qt.AlignLeft)

        planner.changed.connect(self.refresh_soon)
        self._refresh_timer = QTimer(self, singleShot=True)
        self._refresh_timer.timeout.connect(self.refresh)
        self._midnight = QTimer(self, interval=10 * 60 * 1000)       # "in 3 days" moves on with the date
        self._midnight.timeout.connect(self.list.viewport().update)
        self._midnight.start()
        self.set_folder(None)

    def paintEvent(self, event):
        frames.paint(self, "side")

    # ---- what it shows

    def set_folder(self, fid):
        self.fid = fid
        self.showing_done = False
        self.adder.setVisible(fid is not None)              # to-dos: the add line is always there
        self.add_date.setVisible(fid is None)
        self.refresh()

    def items(self):
        if self.fid is None:
            return self.planner.deadlines(self.showing_done)
        return self.planner.todos(self.fid, self.showing_done)

    def item_data(self, ident):
        return self.planner._find(ident, self.fid)

    def refresh_soon(self, delay=0):
        self._refresh_timer.start(delay)

    def refresh(self):
        folder = self.view.store.folder(self.fid) if self.fid else None
        if self.fid is not None and folder is None:
            self.fid = None
        deadlines = self.fid is None
        if self.showing_done:
            self.title.setText("Completed deadlines" if deadlines else "Completed to-dos")
        else:
            self.title.setText("Deadlines" if deadlines else "To-do")
        self.subtitle.setText("Closest first" if deadlines and not self.showing_done else (folder["name"] if folder else ""))
        self.add_btn.setVisible(not self.showing_done)
        self.add_btn.setToolTip("Add a deadline" if deadlines else "Add a to-do")
        self.add_text.setPlaceholderText("What's due?" if deadlines else "Add a to-do…")
        if self.showing_done:
            self.adder.hide()
        elif not deadlines:
            self.adder.show()
        self.list.setDragDropMode(QAbstractItemView.InternalMove if (not deadlines and not self.showing_done)
                                  else QAbstractItemView.NoDragDrop)
        self.list.clear()
        items = self.items()
        for x in items:
            it = QListWidgetItem()
            it.setData(ID_ROLE, x["id"])
            it.setToolTip(x.get("title") or x.get("text", ""))
            flags = Qt.ItemIsEnabled | Qt.ItemIsSelectable
            if not deadlines and not self.showing_done:
                flags |= Qt.ItemIsDragEnabled | Qt.ItemIsEditable
            it.setFlags(flags)
            self.list.addItem(it)
        self.list.setVisible(bool(items))
        self.empty.setVisible(not items)
        if self.showing_done:
            self.empty.setText("Nothing completed yet.")
        else:
            self.empty.setText("No deadlines yet.\nAdd one with + above." if deadlines else "Nothing to do here yet.\nAdd one below.")
        n_done = len(self.planner.deadlines(True) if deadlines else self.planner.todos(self.fid, True))
        self.done_btn.setText("← Back" if self.showing_done else f"Completed ({n_done})")
        self.done_btn.setVisible(self.showing_done or n_done > 0)

    # ---- actions

    def start_adding(self):
        if self.showing_done:
            self.toggle_done_view()
        if self.fid is None:
            self.add_date.setDate(QDate.currentDate().addDays(7))
            self.adder.show()
        self.add_text.setFocus()

    def commit_add(self):
        text = self.add_text.text().strip()
        if not text:
            return
        if self.fid is None:
            self.planner.add_deadline(text, self.add_date.date().toString("yyyy-MM-dd"))
            self.adder.hide()
        else:
            self.planner.add_todo(self.fid, text)
        self.add_text.clear()

    def eventFilter(self, obj, event):
        if event.type() == QEvent.KeyPress and event.key() == Qt.Key_Escape and obj in (self.add_text, self.add_date):
            self.add_text.clear()
            if self.fid is None:
                self.adder.hide()
            self.view.setFocus()
            return True
        if event.type() == QEvent.KeyPress and event.key() in (Qt.Key_Return, Qt.Key_Enter) and obj is self.add_date:
            self.commit_add()
            return True
        return super().eventFilter(obj, event)

    def toggle(self, ident):
        x = self.item_data(ident)
        if x is None:
            return
        done = not x.get("done")
        anim.check_toggled("plan:" + ident, done)
        x["done"] = done                                  # draw it ticked now…
        self.list.viewport().update()
        token = object()
        self._pending[ident] = token                      # (ticked and unticked quickly: the last click wins)
        fid = self.fid

        def settle():
            if self._pending.get(ident) is token:
                del self._pending[ident]
                self.planner.set_done(ident, done, fid)
        QTimer.singleShot(SETTLE_MS if done else 220, settle)     # …and move it away once the tick has drawn itself

    def toggle_done_view(self):
        self.showing_done = not self.showing_done
        self.refresh()

    def order_changed(self):
        ids = [self.list.item(i).data(ID_ROLE) for i in range(self.list.count())]
        self.planner.reorder_todos(self.fid, ids)

    def edit(self, item):
        ident = item.data(ID_ROLE)
        if self.fid is not None:
            if not self.showing_done:
                self.list.editItem(item)
            return
        d = self.item_data(ident)
        dlg = DeadlineDialog(self, d["title"], d["date"])
        if dlg.exec() == QDialog.Accepted and dlg.title_text():
            self.planner.update_deadline(ident, dlg.title_text(), dlg.date_text())

    def menu(self, item, pos):
        ident = item.data(ID_ROLE)
        x = self.item_data(ident)
        m = Menu(self)
        m.addAction("Edit…" if self.fid is None else "Rename", lambda: self.edit(item))
        m.addAction("Mark as not done" if x.get("done") else "Mark as done", lambda: self.toggle(ident))
        m.addSeparator()
        m.addAction("Delete", lambda: self.planner.delete(ident, self.fid))
        m.exec(pos)


class DeadlineDialog(QDialog):
    def __init__(self, parent, title, date):
        super().__init__(parent)
        self.setWindowTitle("Deadline")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 14)
        self.title = QLineEdit(title)
        self.date = QDateEdit(QDate.fromString(date, "yyyy-MM-dd"), calendarPopup=True)
        self.date.setDisplayFormat("ddd d MMMM yyyy")
        lay.addWidget(QLabel("What's due", objectName="dim"))
        lay.addWidget(self.title)
        lay.addSpacing(6)
        lay.addWidget(QLabel("When", objectName="dim"))
        lay.addWidget(self.date)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.setMinimumWidth(360)

    def title_text(self):
        return self.title.text().strip()

    def date_text(self):
        return self.date.date().toString("yyyy-MM-dd")


from PySide6.QtWidgets import QStyle  # noqa: E402  (for the hover state flag)
PlannerPanel.STATE_HOVER = QStyle.State_MouseOver
