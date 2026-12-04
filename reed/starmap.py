"""The library as a star map: a bright centre point, and every folder a star joined to it by a softly curved line.

Map coordinates have the centre point at (0, 0). Where each star sits (you drag them anywhere), and how the map
is panned and zoomed, are remembered in this computer's settings ("map/…"), not synced: the tablet lays out its
own sky. Everything is painted here in screen pixels (positions and sizes times the zoom), so text stays sharp
and its outline keeps coming from outline.text's ready-made pictures.
"""
import math

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont, QFontMetricsF, QIcon, QPainter, QPainterPath, QPen, QPixmap, \
    QRadialGradient
from PySide6.QtWidgets import QApplication, QColorDialog, QInputDialog, QWidget

from reed import outline, theme
from reed.board import read_mime
from reed.frames import Menu
from reed.store import FOLDER_COLORS

MIN_ZOOM, MAX_ZOOM = 0.35, 2.5
RING = 260                    # how far from the centre stars without a place of their own are put
STAR = 7.0                    # a star's core radius (px at zoom 1)
HIT = 22.0                    # how close (px at zoom 1) counts as pointing at a star
LABEL_GAP = 20.0              # from a star's centre down to the top of its name
HOVER_MS = 160


def _sparkle(r: float) -> QPainterPath:
    """A four-pointed star of light (long thin rays across, short ones on the diagonals), centred on 0, 0."""
    path = QPainterPath()
    pts = []
    for k in range(8):
        a = k * math.pi / 4
        reach = r * (2.6 if k % 2 == 0 else 1.25)
        pts.append(QPointF(math.cos(a) * reach, math.sin(a) * reach))
        b = a + math.pi / 8
        pts.append(QPointF(math.cos(b) * r * 0.28, math.sin(b) * r * 0.28))
    path.moveTo(pts[0])
    for pt in pts[1:]:
        path.lineTo(pt)
    path.closeSubpath()
    return path


def _swatch_icon(color: str) -> QIcon:
    pm = QPixmap(32, 32)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor(0, 0, 0), 1))
    p.setBrush(QColor(color))
    p.drawEllipse(QRectF(2, 2, 12, 12))
    p.end()
    return QIcon(pm)


class StarMap(QWidget):
    def __init__(self, view):
        super().__init__()
        self.view = view                    # the LibraryView: store, settings, dialogs
        self.store, self.settings = view.store, view.settings
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.pos_of = {}                    # folder id → QPointF on the map
        self.pan, self.zoom = self._load_view()
        self.hover = None                   # folder id under the pointer
        self.drop_target = None             # folder id something is being dropped on
        self.glow = {}                      # folder id → 0…1: how lit up it is (hover / drop)
        self._press = None                  # (where, star id or None, its place or the pan then)
        self._moved = False
        self._glow_timer = QTimer(self, interval=16)
        self._glow_timer.timeout.connect(self._step_glow)
        self._save_view_timer = QTimer(self, singleShot=True, interval=400)
        self._save_view_timer.timeout.connect(self._save_view)
        self.refresh()

    # ------------------------------------------------------------------ places

    def _load_view(self):
        try:
            x, y, z = (float(v) for v in str(self.settings.value("map/view", "")).split(","))
            return QPointF(x, y), min(MAX_ZOOM, max(MIN_ZOOM, z))
        except ValueError:
            return QPointF(0, 0), 1.0

    def _save_view(self):
        self.settings.setValue("map/view", f"{self.pan.x():.1f},{self.pan.y():.1f},{self.zoom:.4f}")

    def refresh(self):
        """The library changed: pick up new stars (each gets a free place), forget deleted ones."""
        folders = self.store.folders
        ids = {f["id"] for f in folders}
        for fid in list(self.pos_of):
            if fid not in ids:
                del self.pos_of[fid]
                self.settings.remove(f"map/stars/{fid}")
        for f in folders:
            if f["id"] in self.pos_of:
                continue
            try:
                x, y = (float(v) for v in str(self.settings.value(f"map/stars/{f['id']}", "")).split(","))
                self.pos_of[f["id"]] = QPointF(x, y)
            except ValueError:
                self.place(f["id"], self.free_spot())
        if self.hover not in ids:
            self.hover = None
        self.update()

    def place(self, fid, at: QPointF):
        self.pos_of[fid] = QPointF(at)
        self.settings.setValue(f"map/stars/{fid}", f"{at.x():.1f},{at.y():.1f}")

    def free_spot(self) -> QPointF:
        """A place round the centre as far as possible from the other stars (the first ring that has room)."""
        taken = list(self.pos_of.values())
        best, best_d = QPointF(0, -RING), -1.0
        for ring in (RING, RING * 1.5, RING * 2):
            for k in range(24):
                a = -math.pi / 2 + k * 2 * math.pi / 24
                pt = QPointF(math.cos(a) * ring, math.sin(a) * ring)
                d = min((math.hypot(pt.x() - q.x(), pt.y() - q.y()) for q in taken), default=1e9)
                if d > best_d + 1:
                    best, best_d = pt, d
            if best_d > 170:
                break
        return best

    # ------------------------------------------------------------------ map ↔ screen

    def origin(self) -> QPointF:
        """Where the centre point is on screen."""
        return QPointF(self.width() / 2, self.height() / 2) + self.pan

    def to_screen(self, pt: QPointF) -> QPointF:
        return self.origin() + pt * self.zoom

    def to_map(self, pt: QPointF) -> QPointF:
        return (QPointF(pt) - self.origin()) / self.zoom

    def label_rect(self, fid) -> QRectF:
        folder = self.store.folder(fid)
        c = self.to_screen(self.pos_of[fid])
        fm = QFontMetricsF(self.label_font())
        w = fm.horizontalAdvance(folder["name"]) + 8
        return QRectF(c.x() - w / 2, c.y() + LABEL_GAP * self.zoom, w, fm.height() + 4)

    def label_font(self) -> QFont:
        f = QFont(self.font())
        f.setPointSizeF(max(6.0, f.pointSizeF() * 1.15 * self.zoom))
        return f

    def star_at(self, pt: QPointF):
        """The folder id of the star (or its name) at screen point pt, nearest first."""
        best, best_d = None, HIT * max(self.zoom, 0.7)
        for fid, at in self.pos_of.items():
            c = self.to_screen(at)
            d = math.hypot(pt.x() - c.x(), pt.y() - c.y())
            if d < best_d or (best is None and self.label_rect(fid).contains(pt)):
                best, best_d = fid, min(d, best_d)
        return best

    # ------------------------------------------------------------------ painting

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        o, z = self.origin(), self.zoom
        line = QPen(QColor(255, 255, 255, 105), max(0.8, 1.4 * min(z, 1.2)), Qt.SolidLine, Qt.RoundCap)
        p.setPen(line)
        p.setBrush(Qt.NoBrush)
        for fid, at in self.pos_of.items():
            p.drawPath(self._curve(o, self.to_screen(at)))
        self._paint_centre(p, o, z)
        for fid, at in self.pos_of.items():
            folder = self.store.folder(fid)
            if folder is not None:
                self._paint_star(p, self.to_screen(at), folder, z * (1 + 0.25 * self.glow.get(fid, 0.0)),
                                 self.glow.get(fid, 0.0))
        p.setFont(self.label_font())
        for fid in self.pos_of:
            folder = self.store.folder(fid)
            if folder is not None:
                lit = self.glow.get(fid, 0.0)
                color = theme.TEXT if lit > 0.5 else QColor(236, 236, 240)
                outline.text(p, self.label_rect(fid), Qt.AlignHCenter | Qt.AlignTop, folder["name"], color)

    @staticmethod
    def _curve(a: QPointF, b: QPointF) -> QPainterPath:
        """From a to b, bowed a little to one side (always the same side, so the map turns like a spiral)."""
        d = b - a
        length = math.hypot(d.x(), d.y()) or 1.0
        bend = QPointF(-d.y(), d.x()) / length * length * 0.12
        path = QPainterPath(a)
        path.quadTo((a + b) / 2 + bend, b)
        return path

    @staticmethod
    def _paint_centre(p, o, z):
        p.setPen(Qt.NoPen)
        halo = QRadialGradient(o, 22 * z)
        halo.setColorAt(0, QColor(255, 255, 255, 90))
        halo.setColorAt(1, QColor(255, 255, 255, 0))
        p.setBrush(halo)
        p.drawEllipse(o, 22 * z, 22 * z)
        p.setBrush(QColor(255, 255, 255))
        p.drawEllipse(o, 5 * z, 5 * z)

    @staticmethod
    def _paint_star(p, c: QPointF, folder, z: float, lit: float):
        color = QColor(folder["color"])
        p.save()
        p.translate(c)
        p.setPen(Qt.NoPen)
        glow = QRadialGradient(QPointF(0, 0), STAR * 5 * z)          # the light around it, in its colour
        g = QColor(color)
        g.setAlphaF(0.42 + 0.25 * lit)
        glow.setColorAt(0, g)
        g.setAlphaF(0.12 + 0.08 * lit)
        glow.setColorAt(0.35, g)
        g.setAlphaF(0)
        glow.setColorAt(1, g)
        p.setBrush(glow)
        p.drawEllipse(QPointF(0, 0), STAR * 5 * z, STAR * 5 * z)
        rays = QRadialGradient(QPointF(0, 0), STAR * 2.6 * z)         # rays: white in the middle, its colour outward
        rays.setColorAt(0, QColor(255, 255, 255))
        rays.setColorAt(0.3, color.lighter(130))
        c2 = QColor(color)
        c2.setAlphaF(0.0)
        rays.setColorAt(1, c2)
        p.setBrush(rays)
        p.drawPath(_sparkle(STAR * z))
        p.setBrush(QColor(255, 255, 255))
        p.drawEllipse(QPointF(0, 0), STAR * 0.45 * z, STAR * 0.45 * z)
        p.restore()

    # ------------------------------------------------------------------ hover glow

    def _set_hover(self, fid):
        if fid != self.hover:
            self.hover = fid
            self.setCursor(Qt.PointingHandCursor if fid else Qt.ArrowCursor)
            self._glow_timer.start()

    def _step_glow(self):
        step = self._glow_timer.interval() / HOVER_MS
        busy = False
        for fid in set(self.glow) | {self.hover, self.drop_target} - {None}:
            want = 1.0 if fid in (self.hover, self.drop_target) else 0.0
            v = self.glow.get(fid, 0.0)
            v = min(want, v + step) if want > v else max(want, v - step)
            if v == 0.0:
                self.glow.pop(fid, None)
            else:
                self.glow[fid] = v
            busy = busy or v != want
        if not busy:
            self._glow_timer.stop()
        self.update()

    # ------------------------------------------------------------------ mouse

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return super().mousePressEvent(event)
        pt = event.position()
        fid = self.star_at(pt)
        self._press = (pt, fid, QPointF(self.pos_of[fid]) if fid else QPointF(self.pan))
        self._moved = False

    def mouseMoveEvent(self, event):
        pt = event.position()
        if self._press is None:
            self._set_hover(self.star_at(pt))
            return
        start, fid, was = self._press
        d = pt - start
        if not self._moved and math.hypot(d.x(), d.y()) < QApplication.startDragDistance():
            return
        if not self._moved:
            self._moved = True
            self.setCursor(Qt.ClosedHandCursor)
        if fid:                                        # carrying a star
            self.pos_of[fid] = was + d / self.zoom
        else:                                          # moving the whole map
            self.pan = was + d
        self.update()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton or self._press is None:
            return super().mouseReleaseEvent(event)
        _, fid, _ = self._press
        self._press = None
        if self._moved:
            if fid:
                self.place(fid, self.pos_of[fid])
            else:
                self._save_view()
            self.setCursor(Qt.ArrowCursor)
            self._set_hover(self.star_at(event.position()))
        elif fid:
            self.view.open_folder(fid)

    def leaveEvent(self, event):
        if self._press is None:
            self._set_hover(None)

    def wheelEvent(self, event):
        steps = event.angleDelta().y() / 120 or event.pixelDelta().y() / 40
        if not steps:
            return
        zoom = min(MAX_ZOOM, max(MIN_ZOOM, self.zoom * 1.15 ** steps))
        at = event.position()
        under = self.to_map(at)                        # keep the point under the pointer where it is
        self.zoom = zoom
        self.pan += at - self.to_screen(under)
        self._save_view_timer.start()
        self.update()

    # ------------------------------------------------------------------ menus

    def contextMenuEvent(self, event):
        pt = QPointF(event.pos())
        fid = self.star_at(pt)
        menu = Menu(self)
        if fid is None:
            at = self.to_map(pt)
            menu.addAction("Add star", lambda: self.add_star(at))
            menu.addAction("Import a folder from disk…", self.view.import_folder)
        else:
            folder = self.store.folder(fid)
            menu.addAction("Open", lambda: self.view.open_folder(fid))
            menu.addAction("Add column…", lambda: self.add_column(fid))
            menu.addAction("Rename…", lambda: self.rename(fid))
            colors = menu.addMenu("Colour")
            for c in FOLDER_COLORS:
                colors.addAction(_swatch_icon(c), "", lambda c=c: self.store.update_folder(fid, color=c))
            colors.addAction("Other colour…", lambda: self.pick_colour(fid))
            menu.addAction("Add files…", lambda: self.view.add_files(fid))
            menu.addAction("Show in file manager", lambda: QDesktopServices.openUrl(
                QUrl.fromLocalFile(self.store.folder_dir(folder))))
            menu.addSeparator()
            menu.addAction("Delete star…", lambda: self.view.delete_folder(fid))
        menu.exec(event.globalPos())

    def _ask(self, title, label, text=""):
        value, ok = QInputDialog.getText(self, title, label, text=text)
        return value.strip() if ok else None

    def add_star(self, at: QPointF = None):
        """A new folder, as a star at `at` on the map (or wherever there's room)."""
        name = self._ask("Add star", "Name:")
        if not name:
            return
        color = FOLDER_COLORS[len(self.store.folders) % len(FOLDER_COLORS)]
        spot = at if at is not None else self.free_spot()
        fid = self.store.add_folder(name, color)["id"]
        self.place(fid, spot)
        self.refresh()

    def add_column(self, fid):
        title = self._ask("Add column", "Column name:")
        if title is not None:
            self.store.add_column(fid, title)

    def rename(self, fid):
        folder = self.store.folder(fid)
        name = self._ask("Rename", "Name:", folder["name"])
        if name and name != folder["name"]:
            self.store.update_folder(fid, name=name)

    def pick_colour(self, fid):
        color = QColorDialog.getColor(QColor(self.store.folder(fid)["color"]), self, "Star colour")
        if color.isValid():
            self.store.update_folder(fid, color=color.name())

    # ------------------------------------------------------------------ dropping files onto a star

    def _set_drop_target(self, fid):
        if fid != self.drop_target:
            self.drop_target = fid
            self._glow_timer.start()

    def drag_off(self):
        self._set_drop_target(None)

    def drag_over(self, payload, pos) -> bool:
        """In-window drags (InAppDrag): light up the star a file would land in (False: nothing lands here)."""
        if payload is None or payload["kind"] not in ("file", "files"):
            self.drag_off()
            return False
        fid = self.star_at(QPointF(pos))
        self._set_drop_target(fid)
        return fid is not None

    def drop_action(self, payload, pos):
        """What a drop at pos does, as a callable to run once the drag is over (None: nothing lands)."""
        self.drag_off()
        if payload is None or payload["kind"] not in ("file", "files"):
            return None
        fid = self.star_at(QPointF(pos))
        if fid is None:
            return None
        paths = payload["paths"] if payload["kind"] == "files" else [payload["path"]]
        return lambda: self.store.place_files(fid, paths)

    # system drags: files from a file manager, or our own items brought back from outside the window

    def dragEnterEvent(self, event):
        payload = read_mime(event.mimeData())
        if payload and payload["kind"] in ("file", "files"):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if not self.drag_over(read_mime(event.mimeData()), event.position().toPoint()):
            event.ignore()
            return
        event.setDropAction(Qt.CopyAction)
        event.accept()

    def dragLeaveEvent(self, event):
        self.drag_off()

    def dropEvent(self, event):
        action = self.drop_action(read_mime(event.mimeData()), event.position().toPoint())
        if action is None:
            event.ignore()
            return
        event.setDropAction(Qt.CopyAction)
        event.accept()
        QTimer.singleShot(0, action)          # after the drop: the store change refreshes the library
