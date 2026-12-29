"""The icons a star can wear in its middle: simple white line drawings (24 × 24 grid, drawn for reed), and the
little grid you pick one from. Which star wears which is remembered on this computer (QSettings map/icons/<id>)."""
from functools import lru_cache

from PySide6.QtCore import QByteArray, QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QGridLayout, QLabel, QToolButton, QVBoxLayout, QWidget

from reed.frames import paint_box

# name: (what it's called, its lines)
ICONS = {
    "heart": ("Heart", '<path d="M12 20s-7.5-4.6-7.5-10.2A4.2 4.2 0 0 1 12 7.2a4.2 4.2 0 0 1 7.5 2.6C19.5 15.4 12 20 12 20z"/>'),
    "pulse": ("Pulse", '<path d="M3 12h4l2.2-5 4 10 2.3-5H21"/>'),
    "brain": ("Brain", '<path d="M12 5.5A3 3 0 0 0 6.3 6 3 3 0 0 0 4 10.6a3 3 0 0 0 .9 4.6A3.2 3.2 0 0 0 9 19a3 3 0 0 0 3-1.5z"/>'
                       '<path d="M12 5.5A3 3 0 0 1 17.7 6 3 3 0 0 1 20 10.6a3 3 0 0 1-.9 4.6A3.2 3.2 0 0 1 15 19a3 3 0 0 1-3-1.5z"/>'
                       '<path d="M7.5 10.5c1.2 0 2.2.7 2.2 1.8M16.5 10.5c-1.2 0-2.2.7-2.2 1.8"/>'),
    "lungs": ("Lungs", '<path d="M12 3v7.5M12 10.5c-.8 1-1.5 1.5-2.5 1.5M12 10.5c.8 1 1.5 1.5 2.5 1.5"/>'
                       '<path d="M9 6.5c-2.6 0-5 3.6-5 9.3 0 2 1 3.2 2.6 3.2S10 18 10 16.5V8c0-.8-.4-1.5-1-1.5z"/>'
                       '<path d="M15 6.5c2.6 0 5 3.6 5 9.3 0 2-1 3.2-2.6 3.2S14 18 14 16.5V8c0-.8.4-1.5 1-1.5z"/>'),
    "stomach": ("Stomach", '<path d="M9.5 3v4c0 2-3.5 3-3.5 7.5A6 6 0 0 0 12 20.5h2.5a4 4 0 0 0 0-8c-2.2 0-2.5-1.7-2.5-4V3"/>'),
    "kidney": ("Kidney", '<path d="M15 4c-4.5 0-9 3.5-9 9.2 0 4 2.6 6.8 5.6 6.8 2.4 0 3-1.9 2.4-3.4-.6-1.4-1.3-2.6.3-3.9C16.4 11.2 19 10.4 19 7.6 19 5.4 17.5 4 15 4z"/>'),
    "bone": ("Bone", '<g transform="rotate(-45 12 12)"><path d="M7.5 10.3h9M7.5 13.7h9"/>'
                     '<path d="M7.5 10.3a2.2 2.2 0 1 0-2.4-2.1 2.2 2.2 0 0 0-1 4 2.2 2.2 0 0 0 1 3.8 2.2 2.2 0 1 0 2.4 1.7"/>'
                     '<path d="M16.5 10.3a2.2 2.2 0 1 1 2.4-2.1 2.2 2.2 0 0 1 1 4 2.2 2.2 0 0 1-1 3.8 2.2 2.2 0 1 1-2.4 1.7"/></g>'),
    "tooth": ("Tooth", '<path d="M7.5 3.5c-2.2 0-3.5 1.8-3.5 4 0 3 1.5 4.2 2 7s1 6.5 2.5 6.5 1.5-5.5 3.5-5.5 2 5.5 3.5 5.5 2-3.7 2.5-6.5 2-4 2-7c0-2.2-1.3-4-3.5-4-2 0-2.8 1-4.5 1s-2.5-1-4.5-1z"/>'),
    "eye": ("Eye", '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="3"/>'),
    "baby": ("Baby", '<circle cx="12" cy="12.5" r="7.5"/><path d="M12 5c-1.2 1.4-.6 3 1 2.6"/>'
                     '<path d="M9.3 11.5h.01M14.7 11.5h.01"/><path d="M9.7 14.8a2.8 2.8 0 0 0 4.6 0"/>'),
    "mother": ("Mother", '<circle cx="10.5" cy="4.5" r="2"/><path d="M10.5 8c-2 0-3 2-3 4.2V21"/>'
                         '<path d="M10.5 8c1 0 1.6.9 1.6 2 2.6 0 4.4 1.6 4.4 3.6s-1.6 3.4-4.2 3.4L12 21"/>'),
    "rattle": ("Rattle", '<circle cx="9" cy="9" r="5"/><path d="M7 7.5h.01M11 8.5h.01M8.5 11h.01"/><path d="M12.6 12.6L19 19M17.4 20.6l3.2-3.2"/>'),
    "scalpel": ("Scalpel", '<path d="M3.5 20.5l6.5-6.5"/><path d="M10 14l8.6-8.6a1.9 1.9 0 0 1 2.7 2.7C19 12.6 14.7 15 10 14z"/>'),
    "bandage": ("Bandage", '<g transform="rotate(-45 12 12)"><rect x="2.5" y="8" width="19" height="8" rx="4"/>'
                           '<path d="M9.5 8v8M14.5 8v8M11.5 11h.01M12.5 13h.01"/></g>'),
    "stethoscope": ("Stethoscope", '<path d="M5 3h2M13 3h2M6 3v5a4 4 0 0 0 8 0V3"/><path d="M10 12v3a4 4 0 0 0 8 0v-2"/><circle cx="18" cy="11" r="2"/>'),
    "thermometer": ("Thermometer", '<path d="M14 14.5V5a2 2 0 0 0-4 0v9.5a4 4 0 1 0 4 0z"/><path d="M12 17.5v-6"/>'),
    "syringe": ("Syringe", '<g transform="rotate(-45 12 12)"><rect x="6.5" y="9.5" width="10" height="5" rx="1"/>'
                           '<path d="M3 12h3.5M3 10v4M16.5 12H21M9.5 9.5V11M12.5 9.5V11"/></g>'),
    "pill": ("Pill", '<g transform="rotate(-45 12 12)"><rect x="3.5" y="8.5" width="17" height="7" rx="3.5"/><path d="M12 8.5v7"/></g>'),
    "drop": ("Drop", '<path d="M12 3s-6 7-6 11.2a6 6 0 0 0 12 0C18 10 12 3 12 3z"/>'),
    "virus": ("Germ", '<circle cx="12" cy="12" r="5"/><path d="M12 3v4M12 17v4M3 12h4M17 12h4M5.6 5.6l2.9 2.9M15.5 15.5l2.9 2.9'
                      'M5.6 18.4l2.9-2.9M15.5 8.5l2.9-2.9"/><path d="M10.5 11h.01M13.5 13h.01"/>'),
    "dna": ("DNA", '<path d="M8 3c0 4.5 8 4.5 8 9s-8 4.5-8 9M16 3c0 4.5-8 4.5-8 9s8 4.5 8 9"/><path d="M9.4 6.2h5.2M9.4 17.8h5.2"/>'),
    "microscope": ("Microscope", '<path d="M5 21h14M9 18h6"/><path d="M8.5 3.5l4 2-3.2 6.4-4-2z"/><path d="M14.5 9.5a5 5 0 0 1-2.5 8.5"/>'),
    "flask": ("Flask", '<path d="M9 3h6M10 3v6l-5.2 9.2A2 2 0 0 0 6.6 21h10.8a2 2 0 0 0 1.8-2.8L14 9V3"/><path d="M7.3 15h9.4"/>'),
    "molecule": ("Molecule", '<circle cx="12" cy="6" r="2.5"/><circle cx="6" cy="17" r="2.5"/><circle cx="18" cy="17" r="2.5"/>'
                             '<path d="M10.8 8.2l-3.6 6.6M13.2 8.2l3.6 6.6M8.5 17h7"/>'),
    "cross": ("Medical cross", '<path d="M9.5 3.5h5v6h6v5h-6v6h-5v-6h-6v-5h6z"/>'),
    "skull": ("Skull", '<path d="M12 3a8 8 0 0 0-8 8c0 2.5 1 4 2.5 5v3a1 1 0 0 0 1 1h9a1 1 0 0 0 1-1v-3c1.5-1 2.5-2.5 2.5-5a8 8 0 0 0-8-8z"/>'
                       '<circle cx="9" cy="11.5" r="1.8"/><circle cx="15" cy="11.5" r="1.8"/><path d="M10 20v-2M14 20v-2M12 14.5l-.8 1.5h1.6z"/>'),
    "people": ("People", '<circle cx="9" cy="8" r="3.5"/><path d="M3 20a6 6 0 0 1 12 0"/><circle cx="17" cy="9" r="2.5"/><path d="M16 14.5a4.5 4.5 0 0 1 5 4.5"/>'),
    "globe": ("Globe", '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18"/>'),
    "scales": ("Scales", '<path d="M12 4v16M7.5 20h9M5 7.5h14M12 4v3.5"/><path d="M5 7.5l-2.8 6a2.8 2.8 0 0 0 5.6 0z"/><path d="M19 7.5l-2.8 6a2.8 2.8 0 0 0 5.6 0z"/>'),
    "chart": ("Chart", '<path d="M4 20h16M7 16.5v-5M12 16.5V6M17 16.5v-8"/>'),
    "book": ("Book", '<path d="M4.5 5a2 2 0 0 1 2-2h13v15h-13a2 2 0 0 0-2 2z"/><path d="M4.5 19a2 2 0 0 0 2 2h13v-3"/>'),
    "clipboard": ("Clipboard", '<rect x="5" y="4.5" width="14" height="16.5" rx="2"/><path d="M9 4.5V3h6v1.5M9 10h6M9 14h6M9 18h3"/>'),
    "cap": ("Graduation cap", '<path d="M2 9l10-5 10 5-10 5z"/><path d="M6 11v5c3 2 9 2 12 0v-5M22 9v6"/>'),
    "leaf": ("Leaf", '<path d="M5 19c0-9 6-14 15-14 0 9-5 15-14 15"/><path d="M5 19l8-8"/>'),
    "star": ("Star", '<path d="M12 3.5l2.6 5.4 5.9.8-4.3 4.1 1 5.9L12 16.9l-5.2 2.8 1-5.9-4.3-4.1 5.9-.8z"/>'),
}

_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="{width}" '
        'stroke-linecap="round" stroke-linejoin="round">{body}</svg>')


@lru_cache(maxsize=256)
def pixmap(name: str, px: int, dpr: float = 1.0, color: str = "#ffffff") -> QPixmap:
    """The icon, px × px (logical), white line drawing."""
    n = max(1, round(px * dpr))
    pm = QPixmap(n, n)
    pm.fill(Qt.transparent)
    if name in ICONS:
        width = 1.7 if px >= 20 else 2.0
        r = QSvgRenderer(QByteArray(_SVG.format(color=color, width=width, body=ICONS[name][1]).encode()))
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        r.render(p)
        p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


class IconPicker(QWidget):
    """A small popup grid of the icons (and "None"): click one to choose it."""
    picked = Signal(str)          # the icon's name, "" for none

    def __init__(self, current: str = "", parent=None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setProperty("night", True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 14)
        lay.setSpacing(8)
        lay.addWidget(QLabel("Icon for this star", objectName="panelTitle"))
        grid = QGridLayout()
        grid.setSpacing(4)
        for k, name in enumerate([""] + list(ICONS)):
            b = QToolButton()
            b.setIconSize(QSize(26, 26))
            b.setFixedSize(42, 42)
            b.setCursor(Qt.PointingHandCursor)
            b.setFocusPolicy(Qt.NoFocus)
            b.setCheckable(True)
            b.setChecked(name == current)
            if name:
                b.setIcon(QIcon(pixmap(name, 26, self.devicePixelRatioF())))
                b.setToolTip(ICONS[name][0])
            else:
                b.setText("—")
                b.setToolTip("No icon")
            b.clicked.connect(lambda _=False, n=name: self._pick(n))
            grid.addWidget(b, k // 7, k % 7)
        lay.addLayout(grid)

    def _pick(self, name):
        self.picked.emit(name)
        self.close()

    def popup(self, at: QPoint):
        self.adjustSize()
        screen = self.screen().availableGeometry() if self.screen() else None
        x, y = at.x(), at.y()
        if screen is not None:
            x = min(x, screen.right() - self.width() - 4)
            y = min(y, screen.bottom() - self.height() - 4)
        self.move(x, y)
        self.show()

    def paintEvent(self, event):
        paint_box(QPainter(self), QRectF(self.rect()))


def paint(p: QPainter, name: str, center, px: float, color: QColor = None):
    """Draw the icon centred on center, px across (in the painter's units)."""
    dev = p.device()
    dpr = dev.devicePixelRatioF() if dev is not None else 1.0
    size = max(4, round(px))
    pm = pixmap(name, size, dpr, (color or QColor("white")).name())
    p.drawPixmap(round(center.x() - size / 2), round(center.y() - size / 2), pm)
