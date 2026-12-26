"""The library as a star map: a bright centre point, and every folder a star joined to it by a softly curved line.

Map coordinates have the centre point at (0, 0). Where each star sits (you drag them anywhere), and how the map
is panned and zoomed, are remembered in this computer's settings ("map/…"). Star places, star icons and box places
are synced with the tablet (each stamped with when it changed, "map/when/…"; the newest wins: reed.syncpc); the
view (pan, zoom) and which stars are open stay this computer's own. Everything is painted here in screen pixels (positions and sizes times the zoom), so text stays sharp
and its outline keeps coming from outline.text's ready-made pictures.

Clicking a star opens it: its columns come out of it as boxes (reed.board.ColumnWidget, real widgets) and go back
in when it's clicked again. Each box's place is kept as an offset from its star ("map/boxes/<column id>"), so a
star carries its boxes along. Boxes are real, working widgets made at the map's zoom (FolderBoxes.scale) once
it's at rest; while they fly out or in, or while you zoom, the map paints pictures of them instead (smooth, and
scaled like everything else), and a moment after zooming stops they're remade at the new size. Widgets not in
use are parked far off the map, not hidden, so they stay laid out and ready.
"""
import json
import math
import time
from functools import lru_cache

from PySide6.QtCore import QEasingCurve, QPoint, QPointF, QRectF, QSize, QSizeF, Qt, QTimer, QUrl, QVariantAnimation
from PySide6.QtGui import QColor, QDesktopServices, QFont, QFontMetricsF, QIcon, QPainter, QPainterPath, QPen, QPixmap, \
    QPolygonF, QRadialGradient
from PySide6.QtWidgets import QApplication, QColorDialog, QInputDialog, QWidget

from reed import anim, outline, theme
from reed.board import ColumnWidget, FolderBoxes, InAppDrag, read_mime
from reed.frames import Menu, draw_exact
from reed.reader import is_done
from reed import staricons
from reed.space import sparkle
from reed.staricons import IconPicker
from reed.store import FOLDER_COLORS

MIN_ZOOM, MAX_ZOOM = 0.35, 2.5
RING = 330                    # how far from the centre stars without a place of their own are put
STAR = 15.0                   # a star's size (px at zoom 1): its middle disc (icon) is 1.3 times that across…
RAYS = STAR * 1.3             # …its rays reach 2.6 times this
HIT = 38.0                    # how close (px at zoom 1) counts as pointing at a star
LABEL_GAP = 46.0              # from a star's centre down to the top of its name
HOVER_MS = 160
BOX_FROM_STAR = 80            # from a star to its first box (px at zoom 1)
BOX_GAP = 24                  # between boxes in a row
BOX_RISE = 30                 # a box's top sits this far above its star
OPEN_MS, CLOSE_MS = 720, 480
# opening, as parts of the way (closing runs it backwards): the line grows out to the box, then runs round
# its outline both ways, then what's in it fades in
GROW, TRACE, FILL = (0.0, 0.34), (0.28, 0.74), (0.66, 1.0)
GAP = 22                      # kept clear between stars (with their names) and boxes (px at zoom 1)
SETTLE_MS = 220               # something that had to make room glides to its new place
PARK = QPoint(-40000, -40000)  # where box widgets wait while the map shows pictures of them
EDGE = 36                     # holding a dragged file this close to the map's edge moves the map…
EDGE_SPEED = 9                # …this many px per frame right at the edge (much less further in)


def _part(e: float, span) -> float:
    """How far along (0…1, eased) a part of the opening is when the whole is e along."""
    t = min(1.0, max(0.0, (e - span[0]) / (span[1] - span[0])))
    return 1 - (1 - t) ** 3


def _along(path: QPainterPath, f: float) -> QPolygonF:
    """The first f of path, as a line through points."""
    length = path.length()
    n = max(2, int(length * f / 4))
    return QPolygonF([path.pointAtPercent(path.percentAtLength(length * f * k / n)) for k in range(n + 1)])


@lru_cache(maxsize=64)
def _outline_points(w: float, h: float, radius: float):
    """Points round a w × h rounded rectangle at 0, 0 (about 3 px apart)."""
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, w, h), radius, radius)
    length = path.length()
    n = max(24, int(length / 3))
    return [path.pointAtPercent(path.percentAtLength(length * k / n)) for k in range(n)]


def _trace(rect: QRectF, radius: float, start: QPointF, f: float):
    """The outline of rect drawn f of the way round, from start both ways: (one way, the other way)."""
    pts = [pt + rect.topLeft() for pt in _outline_points(round(rect.width(), 1), round(rect.height(), 1), round(radius, 1))]
    i = min(range(len(pts)), key=lambda k: (pts[k] - start).manhattanLength())
    pts = pts[i:] + pts[:i]
    m = int(f * len(pts) / 2)
    return QPolygonF([start] + pts[:m + 1]), QPolygonF([start] + [pts[0]] + pts[::-1][:m])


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
        self.right_inset = 0                # px on the right covered by the pinned Recently opened list
        self.pan, self.zoom = self._load_view()
        self.hover = None                   # folder id under the pointer
        self.drop_target = None             # folder id something is being dropped on
        self.glow = {}                      # folder id → 0…1: how lit up it is (hover / drop)
        self._press = None                  # (where, star id or None, its place or the pan then)
        self._moved = False
        self._moving = False                # the map or a star is being moved: pictures of the boxes, not the widgets
        self._still_timer = QTimer(self, singleShot=True, interval=150)     # (a controller's stick has no release)
        self._still_timer.timeout.connect(lambda: self._set_moving(False))
        self._glow_timer = anim.FrameTimer(self, self._step_glow)
        self._save_view_timer = QTimer(self, singleShot=True, interval=400)
        self._save_view_timer.timeout.connect(self._save_view)
        self.boards = {}                    # folder id → FolderBoxes, for every star that's open (or closing)
        self.opened = set()                 # the stars meant to be open (remembered: "map/open")
        self.openness = {}                  # folder id → 0…1: how far its boxes are out
        self._anims = {}                    # folder id → the animation opening / closing it
        self.offsets = {}                   # column id → its box's top left, from its star (map units)
        self.pictures = {}                  # column id → (picture of its box, at what scale)
        self._sig = {}                      # folder id → what its boxes show (rebuilt only when that changes)
        self._sys_box = None                # the box a file from another app is being dragged over
        self._edge_v = QPointF()
        self._edge_timer = anim.FrameTimer(self, self._edge_step)
        self._rescale_timer = QTimer(self, singleShot=True, interval=180)     # zooming stopped: boxes to this size
        self._rescale_timer.timeout.connect(self._rescale)
        self._settle = None                 # (animation, {thing: (from, to)}) while things glide apart
        self._regrab = QTimer(self, singleShot=True, interval=200)      # pictures again, with new thumbnails
        self._regrab.timeout.connect(self._regrab_pictures)
        view.thumbs.ready.connect(lambda _: self._regrab.start() if self._showing_pictures() else None)
        was_open = str(self.settings.value("map/open", "") or "").split(",")    # (refresh saves what's open now)
        self.refresh()
        for fid in was_open:
            if fid and self.store.folder(fid) is not None:
                self.open_star(fid, animate=False)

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
                for key in (f"map/stars/{fid}", f"map/icons/{fid}", f"map/when/star/{fid}", f"map/when/icon/{fid}"):
                    self.settings.remove(key)
        for f in folders:
            if f["id"] in self.pos_of:
                continue
            try:
                x, y = (float(v) for v in str(self.settings.value(f"map/stars/{f['id']}", "")).split(","))
                self.pos_of[f["id"]] = QPointF(x, y)
            except ValueError:
                self.place(f["id"], self.free_spot())
        self._apply(self._clear_spot([("star", f["id"]) for f in folders]))     # (none on top of another)
        if self.hover not in ids:
            self.hover = None
        self._refresh_boxes()
        self.update()

    def place(self, fid, at: QPointF):
        self.pos_of[fid] = QPointF(at)
        self.settings.setValue(f"map/stars/{fid}", f"{at.x():.1f},{at.y():.1f}")
        self._stamp(f"star/{fid}")

    def _stamp(self, key):
        """When a place or icon changed here (sync keeps the newest: reed.syncpc)."""
        self.settings.setValue(f"map/when/{key}", int(time.time() * 1000))

    def reload_places(self):
        """A sync brought places from the other device: stars and boxes go where it says."""
        changed = False
        for fid in list(self.pos_of):
            try:
                x, y = (float(v) for v in str(self.settings.value(f"map/stars/{fid}", "")).split(","))
            except ValueError:
                continue
            if abs(self.pos_of[fid].x() - x) > 0.06 or abs(self.pos_of[fid].y() - y) > 0.06:
                self.pos_of[fid] = QPointF(x, y)
                changed = True
        for cid in list(self.offsets):
            try:
                dx, dy = (float(v) for v in str(self.settings.value(f"map/boxes/{cid}", "")).split(","))
            except ValueError:
                continue
            if abs(self.offsets[cid].x() - dx) > 0.06 or abs(self.offsets[cid].y() - dy) > 0.06:
                self.offsets[cid] = QPointF(dx, dy)
                changed = True
        if changed:
            self._finish_settle()
            self._place_live()
        self.update()                                   # (icons are read when painting)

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
            if best_d > 230:
                break
        return best

    # ------------------------------------------------------------------ opening a star: its boxes

    def _anim_on(self) -> bool:
        return self.settings.value("animations", True, type=bool) and self.isVisible()

    def _save_open(self):
        self.settings.setValue("map/open", ",".join(sorted(self.opened)))

    def toggle(self, fid):
        if fid in self.opened:
            self.close_star(fid)
        else:
            self.open_star(fid)

    def open_star(self, fid, animate=True):
        if fid in self.opened or self.store.folder(fid) is None:
            return
        self.opened.add(fid)
        self._save_open()
        if fid not in self.boards:
            b = FolderBoxes(self, fid, lambda p: is_done(self.settings, p), self.view.thumbs, self.settings)
            b.scale = self.zoom
            b.openRequested.connect(self.view.openRequested)
            b.renameRequested.connect(self.view.rename_file)
            b.doneToggled.connect(self.view.toggle_done)
            b.deleted.connect(self.view._report_trash_failures)
            self.boards[fid] = b
            self._build(fid)
        self._animate(fid, 1.0, animate)

    def close_star(self, fid, animate=True):
        if fid not in self.opened:
            return
        self.opened.discard(fid)
        self._save_open()
        self._animate(fid, 0.0, animate)

    def _build(self, fid):
        """(Re)make a star's boxes, parked until the map shows them."""
        b = self.boards[fid]
        before = {c.col_id for c in b.columns}
        b.rebuild()
        for col in b.columns:
            col.move(PARK)
            col.show()
            self.pictures.pop(col.col_id, None)
        for gone in before - {c.col_id for c in b.columns}:
            self.offsets.pop(gone, None)
            self.settings.remove(f"map/boxes/{gone}")
            self.settings.remove(f"map/when/box/{gone}")
        self._sig[fid] = self._signature(fid)
        fresh = self._place_new_boxes(fid)
        if not before:                                  # just opened: its boxes find room among what's there
            self._apply(self._clear_spot([("box", c.col_id) for c in b.columns]))
        else:                                           # changed: new boxes find room, the rest push others aside
            self._apply(self._clear_spot([("box", c) for c in fresh]))
            moves = {}
            for c in b.columns:                         # (one at a time: they push each other too)
                if c.col_id not in fresh:
                    for thing, d in self._make_room([("box", c.col_id)]).items():
                        moves[thing] = moves.get(thing, QPointF()) + d
            self._settle_moves(moves)

    def _signature(self, fid):
        folder = self.store.folder(fid)
        done = "".join("1" if is_done(self.settings, p) else "0" for p in self.store.files(folder))
        return json.dumps(folder, sort_keys=True) + done

    def _refresh_boxes(self):
        if any(b._dragging for b in self.boards.values()):
            QTimer.singleShot(250, self._refresh_boxes)     # never rebuild a box something is being dragged from
            return
        for fid in list(self.boards):
            if self.store.folder(fid) is None:              # deleted (here or on the tablet)
                self.opened.discard(fid)
                self._drop_board(fid)
            elif self._signature(fid) != self._sig.get(fid):
                self._build(fid)
        self._save_open()
        self._sync_widgets()

    def _drop_board(self, fid):
        b = self.boards.pop(fid, None)
        if b is not None:
            for col in b.columns:
                self.pictures.pop(col.col_id, None)
            b.clear()
            b.deleteLater()
        a = self._anims.pop(fid, None)
        if a is not None:
            a.stop()
        self.openness.pop(fid, None)
        self._sig.pop(fid, None)

    def _place_new_boxes(self, fid):
        """Boxes without a place yet: where they were last time, or in a row going out from the star, away from
        the centre point. Returns their column ids."""
        star = self.pos_of.get(fid, QPointF())
        right = star.x() >= 0
        x = BOX_FROM_STAR if right else -BOX_FROM_STAR
        fresh = []
        for col in self.boards[fid].columns:
            w = col.base_w
            if col.col_id not in self.offsets:
                fresh.append(col.col_id)
                try:
                    dx, dy = (float(v) for v in str(self.settings.value(f"map/boxes/{col.col_id}", "")).split(","))
                    self.offsets[col.col_id] = QPointF(dx, dy)
                except ValueError:
                    self.offsets[col.col_id] = QPointF(x if right else x - w, -BOX_RISE)
            x = x + w + BOX_GAP if right else x - w - BOX_GAP
        return fresh

    def _animate(self, fid, to, animate):
        old = self._anims.pop(fid, None)
        if old is not None:
            old.stop()
        start = self.openness.get(fid, 0.0)
        if not animate or not self._anim_on() or start == to:
            self.openness[fid] = to
            self._anim_done(fid)
            return
        a = QVariantAnimation(self, startValue=start, endValue=to,
                              duration=round((OPEN_MS if to else CLOSE_MS) * abs(to - start)))
        a.setEasingCurve(QEasingCurve.Linear)                 # (each part eases on its own: _part)
        a.valueChanged.connect(lambda v, fid=fid: self._set_openness(fid, v))
        a.finished.connect(lambda fid=fid: self._anim_done(fid))
        self._anims[fid] = a
        self._sync_widgets()                              # pictures of the boxes are drawn, not the widgets
        a.start()

    def _set_openness(self, fid, v):
        self.openness[fid] = v
        self.update()

    def _anim_done(self, fid):
        self._anims.pop(fid, None)
        if fid not in self.opened:
            self._drop_board(fid)
        self._sync_widgets()

    def live(self, fid) -> bool:
        """Are fid's boxes the real widgets right now (fully out, not moving, made for this zoom)?"""
        b = self.boards.get(fid)
        return (b is not None and not self._moving and fid in self.opened and fid not in self._anims
                and self.openness.get(fid) == 1.0 and b.scale == self.zoom)

    def _set_moving(self, on: bool):
        """While the map moves, pictures of the boxes move with it (repainting every row of every box each frame
        made it lag); the working widgets come back when it stops."""
        self._still_timer.stop()
        if on != self._moving:
            self._moving = on
            self._sync_widgets()

    def _showing_pictures(self) -> bool:
        return any(not self.live(fid) for fid in self.boards)

    def box_topleft(self, col) -> QPointF:
        return self.to_screen(self.pos_of[col.board.fid] + self.offsets[col.col_id])

    def _sync_widgets(self):
        """Put each box's widget in its place (live) or park it and keep a picture of it (not live)."""
        for fid, b in self.boards.items():
            on = self.live(fid)
            for col in b.columns:
                if on:
                    col.move(self.box_topleft(col).toPoint())
                    col.raise_()
                elif col.pos() != PARK:
                    self.pictures.pop(col.col_id, None)      # (what it shows may have changed since)
                    col.move(PARK)
        self._fill_pictures()
        self.update()

    def _fill_pictures(self):
        """Pictures for the boxes that need one now: those in view (the rest get theirs when they come into view)."""
        view = QRectF(self.rect())
        for fid, b in self.boards.items():
            if not self.live(fid):
                for col in b.columns:
                    if col.col_id not in self.pictures and self.box_rect(col).intersects(view):
                        self._picture(col)

    def _place_live(self, fid=None):
        for f, b in self.boards.items():
            if (fid is None or f == fid) and self.live(f):
                for col in b.columns:
                    col.move(self.box_topleft(col).toPoint())
        self._fill_pictures()

    def _picture(self, col):
        col.adjustSize()
        dpr = self.devicePixelRatioF()
        pm = QPixmap(QSize(math.ceil(col.width() * dpr), math.ceil(col.height() * dpr)))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.transparent)
        col.render(pm, QPoint(), renderFlags=QWidget.RenderFlag.DrawChildren)
        self.pictures[col.col_id] = pm

    def _regrab_pictures(self):
        for fid, b in self.boards.items():
            if not self.live(fid):
                for col in b.columns:
                    self.pictures.pop(col.col_id, None)
        self._fill_pictures()
        self.update()

    def _rescale(self):
        """Zooming has stopped: the boxes are made again at this size, and work again."""
        if any(b._dragging for b in self.boards.values()):
            self._rescale_timer.start()                 # (never under a drag from one of them)
            return
        for b in self.boards.values():
            if b.scale != self.zoom:
                b.set_scale(self.zoom)
                for col in b.columns:
                    self.pictures.pop(col.col_id, None)
        self._sync_widgets()

    def box_rect(self, col) -> QRectF:
        """Where a box is on screen."""
        return QRectF(self.box_topleft(col), QSizeF(col.size()) * (self.zoom / col.board.scale))

    def _anchor(self, r: QRectF, star: QPointF):
        """Where a star's line meets its box, and which way that side faces: the side facing the star, at a spot
        between its middle and the point nearest the star (kept off the rounded corners)."""
        c = r.center()
        d = star - c
        inset = 20 * self.zoom

        def spot(lo, hi, at, mid):
            lo, hi = lo + inset, hi - inset
            return mid if lo >= hi else mid + (min(max(at, lo), hi) - mid) * 0.6
        if abs(d.x()) * r.height() >= abs(d.y()) * r.width():      # star off to the left or right
            side = -1.0 if d.x() < 0 else 1.0
            return QPointF(r.right() if side > 0 else r.left(), spot(r.top(), r.bottom(), star.y(), c.y())), \
                QPointF(side, 0.0)
        side = -1.0 if d.y() < 0 else 1.0                           # above or below
        return QPointF(spot(r.left(), r.right(), star.x(), c.x()), r.bottom() if side > 0 else r.top()), \
            QPointF(0.0, side)

    def box_at(self, pt: QPointF):
        """The box (live or a picture) at screen point pt, topmost first."""
        w = self.childAt(pt.toPoint())
        while w is not None and w is not self and not isinstance(w, ColumnWidget):
            w = w.parentWidget()
        if isinstance(w, ColumnWidget):
            return w
        for b in reversed(list(self.boards.values())):
            if not self.live(b.fid):
                for col in reversed(b.columns):
                    if self.box_rect(col).contains(pt):
                        return col
        return None

    def move_box(self, col, d: QPointF):
        """Dragging a box by its name."""
        self.offsets[col.col_id] = self.offsets[col.col_id] + d / self.zoom
        col.move(self.box_topleft(col).toPoint())
        self.update()

    def box_dropped(self, col):
        self._save_box(col.col_id)
        self._settle_moves(self._clear_spot([("box", col.col_id)]))

    def _save_box(self, col_id):
        off = self.offsets[col_id]
        self.settings.setValue(f"map/boxes/{col_id}", f"{off.x():.1f},{off.y():.1f}")
        self._stamp(f"box/{col_id}")

    # ------------------------------------------------------------------ keeping things apart
    # Stars (with their names), open boxes and the centre point never overlap. Whatever you just put somewhere
    # finds the nearest free spot (_clear_spot); a box that grew pushes what it now covers aside (_make_room).
    # Things: ("star", folder id), ("box", column id), ("centre", None); rects in map units.

    def star_body(self, fid) -> QRectF:
        """What a star takes up on the map: its rays and its name under them."""
        c = self.pos_of[fid]
        r = RAYS * 2.6
        f = QFont(self.font())
        f.setPointSizeF(f.pointSizeF() * 1.4)
        fm = QFontMetricsF(f)
        w = max(2 * r, fm.horizontalAdvance(self.store.folder(fid)["name"]) + 8)
        return QRectF(c.x() - w / 2, c.y() - r, w, r + LABEL_GAP + fm.height() + 4)

    def _columns(self) -> dict:
        """Column id → its box, for the stars that are open (closing ones are on their way out)."""
        return {c.col_id: c for fid in self.opened if fid in self.boards for c in self.boards[fid].columns
                if c.col_id in self.offsets}

    def _rect(self, thing, cols) -> QRectF:
        kind, key = thing
        if kind == "star":
            return self.star_body(key)
        if kind == "box":
            col = cols[key]
            return QRectF(self.pos_of[col.board.fid] + self.offsets[key], QSizeF(col.size()) / col.board.scale)
        return QRectF(-14, -14, 28, 28)

    def _things(self, cols) -> list:
        return ([("centre", None)] + [("star", f) for f in self.pos_of if self.store.folder(f) is not None]
                + [("box", c) for c in cols])

    @staticmethod
    def _nearest_free(rect: QRectF, others) -> QPointF:
        """The top left nearest rect's own where it overlaps none of others (GAP clear of each)."""
        w, h = rect.width(), rect.height()
        obs = [(o.left() - GAP, o.top() - GAP, o.right() + GAP, o.bottom() + GAP) for o in others]

        def free(x, y):
            return all(x >= r or x + w <= l or y >= b or y + h <= t for l, t, r, b in obs)

        x0, y0 = rect.left(), rect.top()
        if free(x0, y0):
            return QPointF(x0, y0)
        xs = {x0} | {r for l, t, r, b in obs} | {l - w for l, t, r, b in obs}
        ys = {y0} | {b for l, t, r, b in obs} | {t - h for l, t, r, b in obs}
        for _, x, y in sorted(((x - x0) ** 2 + (y - y0) ** 2, x, y) for x in xs for y in ys):
            if free(x, y):
                return QPointF(x, y)
        return QPointF(x0, y0)

    def _move(self, thing, d: QPointF, cols):
        """Move a thing by d (a star alone: its open boxes stay where they are)."""
        kind, key = thing
        if kind == "box":
            self.offsets[key] = self.offsets[key] + d
        elif kind == "star":
            self.pos_of[key] = self.pos_of[key] + d
            for c in cols.values():
                if c.board.fid == key:
                    self.offsets[c.col_id] = self.offsets[c.col_id] - d

    def _clear_spot(self, movers) -> dict:
        """Each of movers (in turn) goes to the nearest spot clear of everything else. Returns {thing: d}."""
        cols = self._columns()
        moves = {}
        for thing in movers:
            if thing[0] == "box" and thing[1] not in cols:
                continue
            rect = self._rect(thing, cols)
            others = [self._rect(t, cols) for t in self._things(cols) if t != thing]
            d = self._nearest_free(rect, others) - rect.topLeft()
            if not d.isNull():
                self._move(thing, d, cols)
                moves[thing] = moves.get(thing, QPointF()) + d
        return moves

    def _make_room(self, fixed) -> dict:
        """What fixed things now cover moves aside, each to its nearest free spot. Returns {thing: d}."""
        cols = self._columns()
        moves = {}
        for f in fixed:
            if f[0] == "box" and f[1] not in cols:
                continue
            area = self._rect(f, cols).adjusted(-GAP + 1, -GAP + 1, GAP - 1, GAP - 1)
            for thing in self._things(cols):
                if thing == f or thing in fixed or thing[0] == "centre" or not area.intersects(self._rect(thing, cols)):
                    continue
                for d in self._clear_spot([thing]).values():
                    moves[thing] = moves.get(thing, QPointF()) + d
        return moves

    def star_dropped(self, fid):
        """A star let go: it moves clear of what it landed on, and so do its boxes (they came along)."""
        cols = self._columns()
        own = [("box", c) for c, col in cols.items() if col.board.fid == fid]
        rect = self.star_body(fid)
        others = [self._rect(t, cols) for t in self._things(cols) if t != ("star", fid) and t not in own]
        d = self._nearest_free(rect, others) - rect.topLeft()
        moves = {}
        if not d.isNull():                                  # (its boxes come along this time)
            self.pos_of[fid] = self.pos_of[fid] + d
            moves[("star", fid)] = d
        for thing, d2 in self._clear_spot(own).items():
            moves[thing] = d2
        self._settle_moves(moves, star_carries=fid)

    def box_resized(self, col):
        """A box got bigger or smaller (files came, a done bar opened, its edge was dragged): make room round it."""
        if col.col_id in self._columns():
            self._settle_moves(self._make_room([("box", col.col_id)]))

    def _apply(self, moves):
        """Moves already made: remember them (no animation)."""
        for kind, key in moves:
            if kind == "star":
                self.place(key, self.pos_of[key])
            elif kind == "box":
                self._save_box(key)

    def _settle_moves(self, moves, star_carries=None):
        """Things already moved (moves: {thing: d}): show them gliding there from where they were."""
        if not moves:
            return
        self._finish_settle()
        self._apply(moves)
        if not self._anim_on():
            self._place_live()
            self.update()
            return
        # (a star that moved alone left its boxes where they were: their offsets changed the other way)
        cols = self._columns()
        start = {}
        for thing, d in moves.items():
            kind, key = thing
            if kind == "star":
                start[thing] = (self.pos_of[key] - d, self.pos_of[key])
                if key != star_carries:
                    for c in cols.values():
                        if c.board.fid == key and ("box", c.col_id) not in moves:
                            start[("box", c.col_id)] = (self.offsets[c.col_id] + d, self.offsets[c.col_id])
            else:
                start[thing] = (self.offsets[key] - d, self.offsets[key])
        a = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=SETTLE_MS)
        a.setEasingCurve(QEasingCurve.OutCubic)
        a.valueChanged.connect(self._settle_step)
        a.finished.connect(self._finish_settle)
        self._settle = (a, start)
        self._settle_step(0.0)
        a.start()

    def _settle_step(self, t):
        if self._settle is None:
            return
        for (kind, key), (a, b) in self._settle[1].items():
            (self.pos_of if kind == "star" else self.offsets)[key] = a + (b - a) * t
        self._place_live()
        self.update()

    def _finish_settle(self):
        if self._settle is not None:
            a, _ = self._settle
            self._settle_step(1.0)
            self._settle = None
            a.stop()

    def center_on(self, fid):
        """Bring a star (and the start of its boxes) into view."""
        at = self.pos_of.get(fid)
        if at is not None:
            want = QPointF((self.width() - self.right_inset) * (0.25 if at.x() >= 0 else 0.75), self.height() * 0.3)
            self.pan += want - self.to_screen(at)
            self._place_live()
            self._save_view()
            self.update()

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
        f.setPointSizeF(max(6.0, f.pointSizeF() * 1.4 * self.zoom))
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
        o, z, dpr = self.origin(), self.zoom, self.devicePixelRatioF()
        line = QPen(QColor(255, 255, 255, 105), max(0.8, 1.4 * min(z, 1.2)), Qt.SolidLine, Qt.RoundCap)
        p.setPen(line)
        p.setBrush(Qt.NoBrush)
        for fid, at in self.pos_of.items():
            p.drawPath(self._curve(o, self.to_screen(at), self._bend(fid)))
        for fid, b in self.boards.items():                  # from an open star to each of its boxes (growing out)
            star = self.to_screen(self.pos_of[fid])
            grow = _part(self.openness.get(fid, 0.0), GROW)
            for col in b.columns:
                curve = self._branch(star, *self._anchor(self.box_rect(col), star))
                if grow >= 1.0:
                    p.drawPath(curve)
                elif grow > 0.0:
                    p.drawPolyline(_along(curve, grow))
        self._paint_centre(p, o, z)
        for fid, at in self.pos_of.items():
            folder = self.store.folder(fid)
            if folder is not None:
                self._paint_star(p, self.to_screen(at), folder, z * (1 + 0.25 * self.glow.get(fid, 0.0)),
                                 self.glow.get(fid, 0.0), self.icon_of(fid))
        p.setFont(self.label_font())
        for fid in self.pos_of:
            folder = self.store.folder(fid)
            if folder is not None:
                lit = self.glow.get(fid, 0.0)
                color = theme.TEXT if lit > 0.5 else QColor(236, 236, 240)
                outline.text(p, self.label_rect(fid), Qt.AlignHCenter | Qt.AlignTop, folder["name"], color)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        edge = QPen(QColor(255, 255, 255, 150), max(0.8, 1.2 * z), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        for fid, b in self.boards.items():                  # boxes that aren't live widgets right now
            if self.live(fid):
                continue
            e = self.openness.get(fid, 0.0)
            trace, fill = _part(e, TRACE), _part(e, FILL)
            star = self.to_screen(self.pos_of[fid])
            for col in b.columns:
                r = self.box_rect(col)
                if 0.0 < trace and fill < 1.0:              # the outline being drawn round it
                    p.setPen(edge)
                    p.setBrush(Qt.NoBrush)
                    one, other = _trace(r.adjusted(z, z, -z, -z), 12 * z, self._anchor(r, star)[0], trace)
                    p.drawPolyline(one)
                    p.drawPolyline(other)
                picture = self.pictures.get(col.col_id)
                if picture is not None and fill > 0.0:      # then what's in it
                    p.setOpacity(fill)
                    if b.scale == z:                        # just where, and as sharp as, the widget itself
                        at = r.topLeft().toPoint() * dpr
                        draw_exact(p, picture, dpr, at.x(), at.y())
                    else:
                        p.drawPixmap(r, picture, QRectF(picture.rect()))
                    p.setOpacity(1.0)

    def _bend(self, fid) -> float:
        """How far (and which way) the line from the centre to a star bows: away from the star nearest to it round
        the centre, the more the closer that one is, so the lines fan apart (and re-bend as stars are dragged)."""
        me = self.pos_of[fid]
        if me.isNull():
            return 0.0
        mine = math.atan2(me.y(), me.x())
        nearest = None
        for other, at in self.pos_of.items():
            if other != fid and not at.isNull():
                d = math.remainder(math.atan2(at.y(), at.x()) - mine, math.tau)
                if nearest is None or abs(d) < abs(nearest[0]):
                    nearest = (d, str(other))
        if nearest is None:
            return 0.08
        d, other = nearest
        away = -1.0 if d > 0 or (d == 0 and str(fid) < other) else 1.0
        return away * (0.04 + 0.14 * max(0.0, 1 - abs(d) / (math.pi / 2)))

    @staticmethod
    def _curve(a: QPointF, b: QPointF, bow: float) -> QPainterPath:
        """From a to b, bowed to one side by bow (a part of its length; + bows toward the clockwise side)."""
        d = b - a
        bend = QPointF(-d.y(), d.x()) * bow
        path = QPainterPath(a)
        path.quadTo((a + b) / 2 + bend, b)
        return path

    @staticmethod
    def _branch(a: QPointF, b: QPointF, facing: QPointF) -> QPainterPath:
        """From a star at a to its box's side at b: leaves heading for the box and lands square on that side, so
        it bends whichever way the box lies (and re-bends as the box moves)."""
        d = b - a
        length = math.hypot(d.x(), d.y()) or 1.0
        path = QPainterPath(a)
        path.cubicTo(a + d * 0.3, b + facing * length * 0.45, b)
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
    def _paint_star(p, c: QPointF, folder, z: float, lit: float, icon: str = ""):
        """A four-ray star of light in the folder's colour; its icon (if it has one) in a disc in the middle."""
        color = QColor(folder["color"])
        p.save()
        p.translate(c)
        p.setPen(Qt.NoPen)
        glow = QRadialGradient(QPointF(0, 0), STAR * 4.2 * z)        # the light around it, in its colour
        g = QColor(color)
        g.setAlphaF(0.42 + 0.25 * lit)
        glow.setColorAt(0, g)
        g.setAlphaF(0.12 + 0.08 * lit)
        glow.setColorAt(0.4, g)
        g.setAlphaF(0)
        glow.setColorAt(1, g)
        p.setBrush(glow)
        p.drawEllipse(QPointF(0, 0), STAR * 4.2 * z, STAR * 4.2 * z)
        rays = QRadialGradient(QPointF(0, 0), RAYS * 2.6 * z)         # rays: white in the middle, its colour outward
        rays.setColorAt(0, QColor(255, 255, 255))
        rays.setColorAt(0.35, color.lighter(130))
        c2 = QColor(color)
        c2.setAlphaF(0.0)
        rays.setColorAt(1, c2)
        p.setBrush(rays)
        p.drawPath(sparkle(RAYS * z))
        if icon:
            disc = QRadialGradient(QPointF(-0.3, -0.4) * STAR * z, STAR * 1.6 * z)
            disc.setColorAt(0, color.darker(120))
            disc.setColorAt(1, color.darker(230))
            p.setBrush(disc)
            p.setPen(QPen(color.lighter(140), max(0.8, 1.3 * z)))
            p.drawEllipse(QPointF(0, 0), STAR * 1.3 * z, STAR * 1.3 * z)
            p.restore()
            staricons.paint(p, icon, c, STAR * 1.6 * z)
            return
        p.setBrush(QColor(255, 255, 255))
        p.drawEllipse(QPointF(0, 0), STAR * 0.42 * z, STAR * 0.42 * z)
        p.restore()

    # ------------------------------------------------------------------ hover glow

    def _start_glow(self):
        if not self._glow_timer.isActive():
            self._glow_timer.start()

    def _set_hover(self, fid):
        if fid != self.hover:
            self.hover = fid
            self.setCursor(Qt.PointingHandCursor if fid else Qt.ArrowCursor)
            self._start_glow()

    def _step_glow(self, frames):
        step = frames * anim.FRAME / HOVER_MS
        busy = False
        for fid in (set(self.glow) | {self.hover, self.drop_target}) & set(self.pos_of):
            want = 1.0 if fid in (self.hover, self.drop_target) else 0.0
            v = self.glow.get(fid, 0.0)
            v = min(want, v + step) if want > v else max(want, v - step)
            if v == 0.0:
                self.glow.pop(fid, None)
            else:
                self.glow[fid] = v
            busy = busy or v != want
            c, r = self.to_screen(self.pos_of[fid]), STAR * 4.2 * 1.25 * self.zoom + 2      # (just its light and name)
            self.update((QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r) | self.label_rect(fid)).toAlignedRect())
        if not busy:
            self._glow_timer.stop()

    # ------------------------------------------------------------------ mouse

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return super().mousePressEvent(event)
        self._finish_settle()
        pt = event.position()
        box = self.box_at(pt)
        fid = None if box is not None else self.star_at(pt)    # (a box over a star: the box)
        self._press = (pt, fid, QPointF(self.pos_of[fid]) if fid else QPointF(self.pan), box)
        self._moved = False

    def mouseMoveEvent(self, event):
        pt = event.position()
        if self._press is None:
            self._set_hover(None if self.box_at(pt) is not None else self.star_at(pt))
            return
        start, fid, was, _ = self._press
        d = pt - start
        if not self._moved and math.hypot(d.x(), d.y()) < QApplication.startDragDistance():
            return
        if not self._moved:
            self._moved = True
            self._set_moving(True)
            self.setCursor(Qt.ClosedHandCursor)
        if fid:                                        # carrying a star (and its boxes)
            self.pos_of[fid] = was + d / self.zoom
            self._place_live(fid)
        else:                                          # moving the whole map
            self.pan = was + d
            self._place_live()
        self.update()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton or self._press is None:
            return super().mouseReleaseEvent(event)
        _, fid, _, _ = self._press
        self._press = None
        if self._moved:
            self._set_moving(False)
            if fid:
                self.place(fid, self.pos_of[fid])
                self.star_dropped(fid)
            else:
                self._save_view()
            self.setCursor(Qt.ArrowCursor)
            self._set_hover(self.star_at(event.position()))
        elif fid:
            self.toggle(fid)

    def leaveEvent(self, event):
        if self._press is None:
            self._set_hover(None)

    def wheelEvent(self, event):
        at = event.position()                           # (over a box too: its widgets pass the wheel up to here)
        steps = event.angleDelta().y() / 120 or event.pixelDelta().y() / 40
        if steps:
            self._zoom_around(self.zoom * 1.15 ** steps, at)

    def pan_by(self, d: QPointF):
        """Move the view by d screen px (a game controller's stick, a little every frame)."""
        self.pan = self.pan - d                         # (a new point: a drag may hold the old one)
        if InAppDrag.current is None:                   # (what's being dragged needs the real boxes to land in)
            self._set_moving(True)
            self._still_timer.start()
        self._place_live()
        self.update()
        self._save_view_timer.start()

    def zoom_by(self, factor: float, at: QPointF = None):
        """Zoom smoothly (a controller's trigger, a little every frame: no snapping to 100 %)."""
        self._zoom_around(self.zoom * factor, QPointF(self.width() / 2, self.height() / 2) if at is None else at, snap=False)

    def _zoom_around(self, zoom, at: QPointF, snap=True):
        """Zoom to zoom, keeping the point under at where it is."""
        zoom = min(MAX_ZOOM, max(MIN_ZOOM, zoom))
        if snap and abs(zoom - 1.0) < 0.03:
            zoom = 1.0                                  # (100 % exactly: the sharpest)
        under = self.to_map(at)
        self.zoom = zoom
        self.pan += at - self.to_screen(under)
        self._sync_widgets()                            # pictures while zooming…
        self._rescale_timer.start()                     # …working boxes at this size once it stops
        self._save_view_timer.start()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place_live()

    # ------------------------------------------------------------------ menus

    def contextMenuEvent(self, event):
        pt = QPointF(event.pos())
        fid = self.star_at(pt)
        menu = Menu(self)
        if fid is None:
            at = self.to_map(pt)
            menu.addAction("Add star", lambda: self.add_star(at))
            menu.addAction("Import a folder from disk…", self.view.import_folder)
            menu.addSeparator()
            menu.addAction("Search…  (Ctrl+F)", self.view.focus_search)
            menu.addAction("Open a file…  (Ctrl+O)", self.view.open_file_dialog)
            menu.addMenu(self.view._settings_menu(menu))
        else:
            folder = self.store.folder(fid)
            menu.addAction("Hide its columns" if fid in self.opened else "Show its columns", lambda: self.toggle(fid))
            menu.addAction("Add column…", lambda: self.add_column(fid))
            menu.addAction("Rename…", lambda: self.rename(fid))
            menu.addAction("Icon…", lambda at=event.globalPos(): self.pick_icon(fid, at))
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

    def icon_of(self, fid) -> str:
        return str(self.settings.value(f"map/icons/{fid}", "") or "")

    def pick_icon(self, fid, at):
        picker = IconPicker(self.icon_of(fid), self)
        picker.picked.connect(lambda name: self.set_icon(fid, name))
        picker.popup(at)

    def set_icon(self, fid, name):
        if name:
            self.settings.setValue(f"map/icons/{fid}", name)
        else:
            self.settings.remove(f"map/icons/{fid}")
        self._stamp(f"icon/{fid}")
        self.update()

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
        self._apply(self._clear_spot([("star", fid)]))      # (not on top of something)
        self.update()

    def add_column(self, fid):
        title = self._ask("Add column", "Column name:")
        if title is not None:
            self.store.add_column(fid, title)
            self.open_star(fid)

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
            self._start_glow()

    def drag_off(self):
        self._set_drop_target(None)
        self.edge_pan(None)
        if self._sys_box is not None:
            self._sys_box.drag_off()
            self._sys_box = None

    def _over_box(self, pos):
        """Files from another app go to the map itself: pass them on to the box under the pointer."""
        col = self.box_at(QPointF(pos))
        col = col if col is not None and self.live(col.board.fid) else None
        if col is not self._sys_box and self._sys_box is not None:
            self._sys_box.drag_off()
        self._sys_box = col
        return col

    def drag_over(self, payload, pos) -> bool:
        """Drags over the map: light up the star a file would land in (False: nothing lands here)."""
        col = self._over_box(pos)
        if col is not None:
            self._set_drop_target(None)
            return col.drag_over(payload, col.mapFrom(self, QPoint(pos)))
        if payload is None or payload["kind"] not in ("file", "files"):
            self.drag_off()
            return False
        self.edge_pan(QPointF(pos))
        fid = self.star_at(QPointF(pos))
        self._set_drop_target(fid)
        return fid is not None

    def drop_action(self, payload, pos):
        """What a drop at pos does, as a callable to run once the drag is over (None: nothing lands)."""
        col = self._over_box(pos)
        if col is not None:
            self._sys_box = None
            return col.drop_action(payload, col.mapFrom(self, QPoint(pos)))
        self.drag_off()
        if payload is None or payload["kind"] not in ("file", "files"):
            return None
        fid = self.star_at(QPointF(pos))
        if fid is None:
            return None
        paths = payload["paths"] if payload["kind"] == "files" else [payload["path"]]
        return lambda: self.store.place_files(fid, paths)

    def edge_pan(self, pos):
        """A drag held near the map's edge (pos, in the map; None: it went away): the map moves that way,
        slowly at first, faster the closer to the edge, so aiming near it doesn't race the map away."""
        if pos is None:
            self._edge_v = QPointF()
            self._edge_timer.stop()
            return

        def speed(inside):
            return 0.0 if inside >= EDGE else min(1.0, (EDGE - inside) / EDGE) ** 2 * EDGE_SPEED

        self._edge_v = QPointF(speed(self.width() - pos.x()) - speed(pos.x()),
                               speed(self.height() - pos.y()) - speed(pos.y()))
        if self._edge_v.isNull():
            self._edge_timer.stop()
        elif not self._edge_timer.isActive():
            self._edge_timer.start()

    def _edge_step(self, frames):
        if self._edge_v.isNull():
            self._edge_timer.stop()
            return
        self.pan -= self._edge_v * frames
        self._place_live()
        self.update()
        self._save_view_timer.start()
        drag = InAppDrag.current
        if drag is not None:                    # what's under the pointer now
            drag._move(drag.local)

    # system drags: files from a file manager, or our own items brought back from outside the window

    def dragEnterEvent(self, event):
        payload = read_mime(event.mimeData())
        if payload and payload["kind"] in ("file", "files", "group"):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        payload = read_mime(event.mimeData())
        if not self.drag_over(payload, event.position().toPoint()):
            event.ignore()
            return
        event.setDropAction(Qt.MoveAction if payload.get("folder") else Qt.CopyAction)
        event.accept()

    def dragLeaveEvent(self, event):
        self.drag_off()

    def dropEvent(self, event):
        payload = read_mime(event.mimeData())
        action = self.drop_action(payload, event.position().toPoint())
        if action is None:
            event.ignore()
            return
        event.setDropAction(Qt.MoveAction if payload.get("folder") else Qt.CopyAction)
        event.accept()
        host = next((b for b in self.boards.values() if b._dragging), None)
        if host is not None:
            host._deferred = action           # one of our own drags: its box must stay until the drag is over
        else:
            QTimer.singleShot(0, action)      # after the drop: the store change refreshes the library
