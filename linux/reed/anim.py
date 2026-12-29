"""Small animation helpers shared by the library's widgets.

The library rebuilds its widgets after every change, so an animation that should outlive that
(a check mark appearing, a progress bar filling) keeps its state here, keyed by file path or group id.

Also here: how often things move. Qt's animations and reed's own timers run at the screen's refresh rate
(smooth(); Qt's own rate is a fixed 60 a second, which looks jerky on a 144 or 180 Hz screen).
"""
import ctypes
import math
import time

from PySide6.QtCore import QTimer

FRAME = 16               # ms: speeds "per frame" are for frames this long, however often the screen refreshes
tick_ms = FRAME          # how often things actually move (smooth() sets it)

CHECK_IN_MS = 620        # a check mark drawing itself in
CHECK_OUT_MS = 260       # …and fading away when removed

_checks = {}             # path -> (start time, done)
bars = {}                # group id -> (fill shown, visibility shown) — where its progress bar last was


def smooth(app):
    """Move things as often as the fastest screen refreshes. Qt has no public way to say so to its animations;
    if a future Qt no longer has this private one, they simply stay at 60 a second."""
    global tick_ms
    tick_ms = min(FRAME, max(5, int(1000 / max(60.0, *(s.refreshRate() for s in app.screens())))))
    try:
        qt = ctypes.CDLL("libQt6Core.so.6")
        clock, set_interval = qt._ZN13QUnifiedTimer8instanceEv, qt._ZN13QUnifiedTimer17setTimingIntervalEi
        clock.restype, clock.argtypes = ctypes.c_void_p, []
        set_interval.restype, set_interval.argtypes = None, [ctypes.c_void_p, ctypes.c_int]
        set_interval(clock(), tick_ms)
    except (OSError, AttributeError):
        pass


class FrameTimer(QTimer):
    """Calls step(frames) while it runs: frames = the time since the last call, in frames of FRAME ms."""

    def __init__(self, parent, step):
        super().__init__(parent, interval=tick_ms)
        self._step, self._last = step, 0.0
        self.timeout.connect(self._tick)

    def start(self):
        self._last = now_ms()
        super().start()

    def _tick(self):
        now = now_ms()
        frames, self._last = min((now - self._last) / FRAME, 3.0), now
        self._step(frames)


def now_ms() -> float:
    return time.monotonic() * 1000


def out_cubic(t: float) -> float:
    t = min(max(t, 0.0), 1.0)
    return 1 - (1 - t) ** 3


def out_back(t: float, s: float = 1.9) -> float:
    """Overshoots a little and settles: a playful 'pop'."""
    t = min(max(t, 0.0), 1.0) - 1
    return 1 + t * t * ((s + 1) * t + s)


def lerp(a, b, t):
    return a + (b - a) * t


def check_toggled(path: str, done: bool):
    _checks[path] = (now_ms(), done)


def check_progress(path: str):
    """(0..1, done) while a check mark animation is running for path, else None."""
    entry = _checks.get(path)
    if entry is None:
        return None
    start, done = entry
    t = (now_ms() - start) / (CHECK_IN_MS if done else CHECK_OUT_MS)
    if t >= 1:
        del _checks[path]
        return None
    return t, done


def polyline_part(points, fraction):
    """The first `fraction` of a polyline (for strokes that draw themselves)."""
    lengths = [math.dist(a, b) for a, b in zip(points, points[1:])]
    left = sum(lengths) * min(max(fraction, 0.0), 1.0)
    out = [points[0]]
    for (a, b), seg in zip(zip(points, points[1:]), lengths):
        if left <= 0:
            break
        k = min(1.0, left / seg) if seg else 1.0
        out.append((a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k))
        left -= seg
    return out
