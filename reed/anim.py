"""Small animation helpers shared by the library's widgets.

The library rebuilds its widgets after every change, so an animation that should outlive that
(a check mark appearing, a progress bar filling) keeps its state here, keyed by file path or group id.
"""
import math
import time

CHECK_IN_MS = 620        # a check mark drawing itself in
CHECK_OUT_MS = 260       # …and fading away when removed

_checks = {}             # path -> (start time, done)
bars = {}                # group id -> (fill shown, visibility shown) — where its progress bar last was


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
