"""Game controller support (an Xbox-style pad, e.g. the GameSir G7), only while reed is the active window.

The left stick moves the real mouse pointer and A / X are its left / right buttons: reed's pad speaks through a
virtual mouse + keyboard (/dev/uinput, allowed for the desktop user by Steam's udev rules), so every menu,
dialog, drag and hover works exactly as with a mouse. The rest:

    B          Esc (back: closes a menu / find / contents, leaves the reader)
    Y          on-screen keyboard (reed.screenkeys); with no text field focused, opens search / find first
    D-pad      arrow keys (reader: ← → turn pages, ↑ ↓ scroll; menus: move, then A picks)
    LB / RB    Page Up / Page Down
    Right stick  reader: scroll · library: move the map · anywhere else: mouse wheel
    LT / RT    zoom out / in
    Start      full screen      View (⧉)  the F1 help

While the on-screen keyboard is open the pad drives it instead (see screenkeys.HINT_TEXT).
Needs python-evdev (the Arch package); without it, or without a pad, this does nothing.
"""
import math
import os
import time

from PySide6.QtCore import QFileSystemWatcher, QObject, QPointF, QSocketNotifier, Qt, QTimer
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import QApplication, QMenu

from reed import anim
from reed.screenkeys import ScreenKeys, editable

try:
    import evdev
    from evdev import ecodes as E
except ImportError:                       # no python-evdev: no controller
    evdev = None

NAME = "reed controller"                  # our virtual mouse (never mistaken for a pad)
DEAD = 0.14                               # stick dead zone (fraction of full tilt)
POINTER_SPEED = 1100                      # px/s at full tilt (eased in: small tilts are slow, for aiming)
SCROLL_SPEED = 2200                       # px/s at full tilt
ZOOM_RATE = 2.2                           # × per second with a trigger fully in
NAV_REPEAT = 0.16                         # s between lit-key moves while a stick is held (on-screen keyboard)
PX_PER_NOTCH = 60                         # wheel: how many px of stick travel make one 120-unit notch

if evdev:
    BUTTONS = {E.BTN_A: "a", E.BTN_B: "b", E.BTN_X: "x", E.BTN_Y: "y", E.BTN_TL: "lb", E.BTN_TR: "rb",
               E.BTN_START: "start", E.BTN_SELECT: "select"}
    KEYS = {"b": E.KEY_ESC, "lb": E.KEY_PAGEUP, "rb": E.KEY_PAGEDOWN}
    HAT = {(E.ABS_HAT0X, -1): E.KEY_LEFT, (E.ABS_HAT0X, 1): E.KEY_RIGHT,
           (E.ABS_HAT0Y, -1): E.KEY_UP, (E.ABS_HAT0Y, 1): E.KEY_DOWN}
    STICKS = (E.ABS_X, E.ABS_Y, E.ABS_RX, E.ABS_RY)
    TRIGGERS = (E.ABS_Z, E.ABS_RZ)

    class _Output(evdev.UInput):
        """The virtual mouse + keys. reed only writes to it, so skip evdev's wait to open it for reading:
        its /dev/input node isn't readable by the user, and that wait froze startup for 2 s."""

        def _find_device(self, fd):
            return None


def is_pad(dev) -> bool:
    caps = dev.capabilities()
    return dev.name != NAME and E.BTN_SOUTH in caps.get(E.EV_KEY, []) and \
        any(a == E.ABS_X for a, _ in caps.get(E.EV_ABS, []))


def _curve(x: float, y: float, power: float):
    """A stick's tilt with the dead zone cut out, eased by power, as a vector of length 0…1."""
    m = math.hypot(x, y)
    if m < DEAD:
        return 0.0, 0.0
    s = min(1.0, (m - DEAD) / (1 - DEAD)) ** power / m
    return x * s, y * s


class Gamepad(QObject):
    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.keys = ScreenKeys(win.backdrop)
        self.dev = self.out = self._notifier = None
        self.axis = {}                                  # code → value, −1…1 (sticks) or 0…1 (triggers)
        self._ranges = {}
        self._hat = {}
        self._dpad_last = False                         # a menu was moved through with the d-pad (A picks, not clicks)
        self._carry = [0.0] * 6                          # sub-pixel leftovers: pointer x y, scroll x y, wheel x y
        self._nav_at = 0.0
        self._last = time.monotonic()
        self._tick = QTimer(self, interval=anim.tick_ms)
        self._tick.timeout.connect(self._step)
        QGuiApplication.instance().applicationStateChanged.connect(lambda _: self._active() or self._let_go())
        QApplication.instance().focusChanged.connect(self._focus_changed)

    # ------------------------------------------------------------------ finding the pad

    def watch(self):
        """Use a pad plugged in now, or later."""
        if evdev is None:
            return
        self._watch = QFileSystemWatcher(["/dev/input"], self)
        self._rescan = QTimer(self, singleShot=True, interval=700)  # (its permissions arrive a moment after the node)
        self._rescan.timeout.connect(self.find)
        self._watch.directoryChanged.connect(lambda _: self.dev is None and self._rescan.start())
        self.find()

    def find(self):
        if self.dev is not None or evdev is None:
            return
        for path in evdev.list_devices():
            try:
                dev = evdev.InputDevice(path)
            except OSError:
                continue
            if is_pad(dev):
                return self.attach(dev)
            dev.close()

    def attach(self, dev, out=None):
        """Use dev (a pad) and out (where the pointer and keys go: a UInput, made here unless given)."""
        if out is None:
            try:
                out = _Output({E.EV_KEY: [E.BTN_LEFT, E.BTN_RIGHT, E.BTN_MIDDLE, E.KEY_ESC, E.KEY_ENTER,
                                               E.KEY_UP, E.KEY_DOWN, E.KEY_LEFT, E.KEY_RIGHT, E.KEY_PAGEUP, E.KEY_PAGEDOWN],
                                    E.EV_REL: [E.REL_X, E.REL_Y, E.REL_WHEEL, E.REL_HWHEEL,
                                               E.REL_WHEEL_HI_RES, E.REL_HWHEEL_HI_RES]}, name=NAME)
            except OSError:                             # no permission for /dev/uinput
                dev.close()
                return
        self.dev, self.out = dev, out
        for code, info in dev.capabilities().get(E.EV_ABS, []):
            self._ranges[code] = (info.min, info.max)
        if hasattr(dev, "fd"):
            self._notifier = QSocketNotifier(dev.fd, QSocketNotifier.Read, self)
            self._notifier.activated.connect(self._read)

    def _detach(self):
        self._let_go()
        if self._notifier is not None:
            self._notifier.setEnabled(False)
            self._notifier.deleteLater()
        for d in (self.dev, self.out):
            try:
                d.close()
            except OSError:
                pass
        self.dev = self.out = self._notifier = None
        self.axis.clear()

    def _read(self):
        try:
            events = list(self.dev.read())
        except BlockingIOError:
            return
        except OSError:                                 # unplugged
            return self._detach()
        for ev in events:
            self.handle(ev.type, ev.code, ev.value)

    # ------------------------------------------------------------------ what the pad does

    def _active(self) -> bool:
        return QGuiApplication.applicationState() == Qt.ApplicationActive

    def handle(self, kind, code, value):
        if not self._active():
            return
        if kind == E.EV_KEY and code in BUTTONS:
            self._button(BUTTONS[code], value != 0)
        elif kind == E.EV_ABS and code in (E.ABS_HAT0X, E.ABS_HAT0Y):
            self._dpad(code, value)
        elif kind == E.EV_ABS and code in STICKS + TRIGGERS:
            lo, hi = self._ranges.get(code, (-32768, 32767))
            self.axis[code] = (value - lo) / (hi - lo) if code in TRIGGERS else (2 * (value - lo) / (hi - lo) - 1)
            if not self._tick.isActive():
                self._last = time.monotonic()
                self._tick.start()

    def _button(self, name, down):
        if self.keys.isVisible():
            return self._keyboard_button(name, down)
        if name == "a":
            popup = QApplication.activePopupWidget()
            if isinstance(popup, QMenu) and self._dpad_last:    # moved through a menu with the d-pad: pick that
                self._emit(E.KEY_ENTER, down)
            else:
                self._emit(E.BTN_LEFT, down)
        elif name == "x":
            self._emit(E.BTN_RIGHT, down)
        elif name in KEYS:
            self._emit(KEYS[name], down)
        elif not down:
            return
        elif name == "y":
            self.open_keyboard()
        elif name == "start":
            self.win.toggle_fullscreen()
        elif name == "select":
            self.win.help.toggle()

    def _dpad(self, code, value):
        old = self._hat.get(code, 0)
        if value == old:
            return
        self._hat[code] = value
        if self.keys.isVisible():
            if value:
                self.keys.move_by(value if code == E.ABS_HAT0X else 0, value if code == E.ABS_HAT0Y else 0)
            return
        if old:
            self._emit(HAT[code, old], False)
        if value:
            self._dpad_last = True
            self._emit(HAT[code, value], True)

    def _emit(self, code, down):
        self.out.write(E.EV_KEY, code, 1 if down else 0)
        self.out.syn()

    def _let_go(self):
        """reed lost the focus (or the pad went): release whatever is held down."""
        if self.out is not None:
            for code in (E.BTN_LEFT, E.BTN_RIGHT, E.KEY_ESC, E.KEY_ENTER, E.KEY_PAGEUP, E.KEY_PAGEDOWN, *HAT.values()):
                self.out.write(E.EV_KEY, code, 0)
            self.out.syn()
        self._hat.clear()
        self.axis.clear()

    # ------------------------------------------------------------------ the on-screen keyboard

    def open_keyboard(self):
        if not editable(QApplication.focusWidget()):
            view = self.win.stack.currentWidget()
            if view is self.win.library:
                self.win.library.focus_search()
            elif view is self.win.reader:
                self.win.reader.show_find()
            else:
                return
        self.keys.open()

    def _keyboard_button(self, name, down):
        if not down:
            return
        if name == "a":
            self.keys.press()
        elif name == "b":
            self.keys.backspace()
        elif name == "x":
            self.keys.type(" ")
        elif name == "start":
            self.keys.enter()
        elif name == "y":
            self.keys.hide()

    def _focus_changed(self, old, new):
        if self.keys.isVisible() and not editable(new):
            self.keys.hide()                             # the field went (typed Enter, dialog closed…)

    # ------------------------------------------------------------------ sticks and triggers, every frame

    def _step(self):
        now = time.monotonic()
        dt, self._last = min(now - self._last, 0.05), now
        a = self.axis.get
        lx, ly = _curve(a(E.ABS_X, 0), a(E.ABS_Y, 0), 2.2)
        rx, ry = _curve(a(E.ABS_RX, 0), a(E.ABS_RY, 0), 1.6)
        lt, rt = (max(0.0, (a(t, 0) - 0.08) / 0.92) for t in TRIGGERS)
        if not (lx or ly or rx or ry or lt or rt):
            self._tick.stop()
            self._nav_at = 0.0
            return
        if self.keys.isVisible():
            self._keyboard_stick(lx, ly, now)
        elif lx or ly:
            self._dpad_last = False
            dx, dy = self._whole(0, lx * POINTER_SPEED * dt), self._whole(1, ly * POINTER_SPEED * dt)
            if dx or dy:
                self.out.write(E.EV_REL, E.REL_X, dx)
                self.out.write(E.EV_REL, E.REL_Y, dy)
                self.out.syn()
        if rx or ry:
            self._scroll(rx * SCROLL_SPEED * dt, ry * SCROLL_SPEED * dt)
        if lt or rt:
            self._zoom(ZOOM_RATE ** ((rt - lt) * dt))

    def _whole(self, k, v) -> int:
        """v px, keeping the part under a pixel for next time."""
        v += self._carry[k]
        n = int(v)
        self._carry[k] = v - n
        return n

    def _keyboard_stick(self, x, y, now):
        if max(abs(x), abs(y)) < 0.4 or now < self._nav_at:
            return
        self._nav_at = now + NAV_REPEAT
        if abs(x) > abs(y):
            self.keys.move_by(1 if x > 0 else -1, 0)
        else:
            self.keys.move_by(0, 1 if y > 0 else -1)

    def _under_pointer(self):
        return QApplication.widgetAt(QCursor.pos())

    def _scroll(self, dx, dy):
        w = self._under_pointer()
        view = self.win.stack.currentWidget()
        lib, reader = self.win.library, self.win.reader
        if view is reader and (w is None or w is reader.canvas or reader.canvas.isAncestorOf(w)):
            return reader.canvas.nudge(self._whole(2, dx), self._whole(3, dy))
        if view is lib and lib.pages.currentWidget() is lib.map and (w is None or w is lib.map or lib.map.isAncestorOf(w)):
            return lib.map.pan_by(QPointF(dx, dy))
        hx, hy = self._whole(4, dx / PX_PER_NOTCH * 120), self._whole(5, -dy / PX_PER_NOTCH * 120)  # a real wheel
        for code, v in ((E.REL_HWHEEL_HI_RES, hx), (E.REL_WHEEL_HI_RES, hy)):
            if v:
                self.out.write(E.EV_REL, code, v)
        if hx or hy:
            self.out.syn()

    def _zoom(self, factor):
        view = self.win.stack.currentWidget()
        lib, reader = self.win.library, self.win.reader
        if view is reader:
            target = reader.canvas.viewport()
        elif view is lib and lib.pages.currentWidget() is lib.map:
            target = lib.map
        else:
            return
        at = QPointF(target.mapFromGlobal(QCursor.pos()))
        if not target.rect().contains(at.toPoint()):
            at = QPointF(target.width() / 2, target.height() / 2)
        (reader.canvas if view is reader else lib.map).zoom_by(factor, at)


def start(win):
    """Controller support for the window (off under tests, where the window is off-screen)."""
    if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
        return None
    pad = Gamepad(win)
    pad.watch()
    return pad
