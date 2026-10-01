"""Ask KWin (KDE Plasma) to blur whatever is behind the window.

Uses KWindowEffects from the system's KF6 KWindowSystem library. That library is
built against the system Qt, so this only works when PySide6 also uses the system
Qt (Arch package `pyside6`); with the pip wheel's bundled Qt we'd load two Qt
copies into one process, so we skip it and fall back to plain transparency.
"""
import ctypes

from PySide6.QtCore import QLibraryInfo
from PySide6.QtGui import QRegion, QWindow

_SYMBOL = "_ZN14KWindowEffects16enableBlurBehindEP7QWindowbRK7QRegion"   # enableBlurBehind(QWindow*, bool, const QRegion&)
_fn = None


def _uses_system_qt() -> bool:
    return QLibraryInfo.path(QLibraryInfo.LibrariesPath).startswith("/usr/lib")


def _load():
    global _fn
    if _fn is None:
        _fn = False
        if _uses_system_qt():
            try:
                fn = getattr(ctypes.CDLL("libKF6WindowSystem.so.6"), _SYMBOL)
                fn.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_void_p]
                fn.restype = None
                _fn = fn
            except (OSError, AttributeError):
                pass
    return _fn


def available() -> bool:
    return bool(_load())


def enable(window: QWindow, region: QRegion = None) -> bool:
    """Blur behind `window` (whole window if no region). Returns True if requested."""
    fn = _load()
    if not fn or window is None:
        return False
    import shiboken6
    region = region if region is not None else QRegion()
    fn(shiboken6.getCppPointer(window)[0], True, shiboken6.getCppPointer(region)[0])
    return True
