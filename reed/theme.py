"""Colors and the application stylesheet.

The window glass is a fixed dark blue-grey, and blue marks what's selected or active. A
second colour, picked in Settings, goes on the frames: library columns and panels, menus
and the reader's floating panels. set_secondary() swaps it everywhere at once.
The font is the system's (Plasma's font settings), so Arabic and Latin text match the desktop.
"""
import os

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

ACCENT = QColor("#8ab4ff")
TEXT = QColor("#eef0f6")
TEXT_DIM = QColor("#a3a8b8")
BACKDROP = QColor(16, 18, 26)        # alpha is applied from settings
PANEL_SOLID = "#1e212d"
HOVER = "rgba(255, 255, 255, 0.08)"
PRESSED = "rgba(255, 255, 255, 0.14)"
BORDER = "rgba(255, 255, 255, 0.09)"

# (name, colour) offered as swatches in Settings
SECONDARIES = [
    ("Amber", "#f0a35e"),
    ("Peach", "#f4b08a"),
    ("Terracotta", "#df7b5b"),
    ("Coral", "#ee8579"),
    ("Rose", "#e3909e"),
    ("Plum", "#c58fb6"),
    ("Honey", "#e3c06b"),
    ("Sage", "#a7bb8c"),
]
DEFAULT_SECONDARY = SECONDARIES[0][1]

# These follow the second colour; set_secondary() changes them in place.
SECONDARY = QColor(DEFAULT_SECONDARY)
PANEL = ""            # the reader's floating panels
MENU = ""             # popup menus

_PANEL_BASE = QColor(24, 26, 36)
_MENU_BASE = QColor(30, 33, 45)
ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    return QColor(round(a.red() + (b.red() - a.red()) * t),
                  round(a.green() + (b.green() - a.green()) * t),
                  round(a.blue() + (b.blue() - a.blue()) * t))


def _rgba(c: QColor, alpha: float) -> str:
    return f"rgba({c.red()}, {c.green()}, {c.blue()}, {alpha})"


def accent_rgba(alpha: float) -> str:
    return _rgba(ACCENT, alpha)


def secondary_rgba(alpha: float) -> str:
    return _rgba(SECONDARY, alpha)


def default_opacity() -> float:
    """Backdrop opacity: lighter when KWin blurs what's behind, so the frost shows."""
    from reed import blur
    return 0.68 if blur.available() else 0.82


def set_secondary(color) -> None:
    """Use this as the frame colour, and restyle the running app."""
    global PANEL, MENU
    c = QColor(color)
    if not c.isValid():
        c = QColor(DEFAULT_SECONDARY)
    SECONDARY.setRgb(c.red(), c.green(), c.blue())
    PANEL = _rgba(_mix(_PANEL_BASE, SECONDARY, 0.18), 0.95)
    MENU = _mix(_MENU_BASE, SECONDARY, 0.14).name()
    app = QApplication.instance()
    if app is not None and app.property("reedThemed"):
        app.setStyleSheet(stylesheet())
        for w in app.allWidgets():
            w.update()


def apply(app: QApplication, secondary=None) -> None:
    app.setStyle("Fusion")
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(PANEL_SOLID))
    pal.setColor(QPalette.WindowText, TEXT)
    pal.setColor(QPalette.Base, QColor("#171922"))
    pal.setColor(QPalette.AlternateBase, QColor("#1d2030"))
    pal.setColor(QPalette.Text, TEXT)
    pal.setColor(QPalette.Button, QColor("#272a38"))
    pal.setColor(QPalette.ButtonText, TEXT)
    pal.setColor(QPalette.Highlight, ACCENT)
    pal.setColor(QPalette.HighlightedText, QColor("#0d1020"))
    pal.setColor(QPalette.ToolTipBase, QColor(PANEL_SOLID))
    pal.setColor(QPalette.ToolTipText, TEXT)
    pal.setColor(QPalette.PlaceholderText, TEXT_DIM)
    pal.setColor(QPalette.Disabled, QPalette.Text, TEXT_DIM)
    pal.setColor(QPalette.Disabled, QPalette.ButtonText, TEXT_DIM)
    app.setPalette(pal)
    app.setProperty("reedThemed", True)
    set_secondary(secondary or DEFAULT_SECONDARY)


def stylesheet() -> str:
    return f"""
QWidget {{ color: {TEXT.name()}; }}
QToolTip {{
    background: {PANEL_SOLID}; color: {TEXT.name()};
    border: 1px solid {BORDER}; border-radius: 6px; padding: 5px 8px;
}}

/* Round icon buttons */
QToolButton {{
    background: transparent; border: none; border-radius: 10px; padding: 6px;
}}
QToolButton:hover {{ background: {HOVER}; }}
QToolButton:pressed {{ background: {PRESSED}; }}
QToolButton:checked {{ background: {accent_rgba(0.22)}; }}
QToolButton::menu-indicator {{ image: none; width: 0; }}

QToolButton#menuButton {{
    background: rgba(30, 33, 45, 0.55); border: 1px solid {secondary_rgba(0.55)}; border-radius: 19px;
}}
QToolButton#menuButton:hover {{ background: rgba(45, 49, 66, 0.92); }}
QToolButton#menuButton:checked {{ background: {secondary_rgba(0.35)}; }}

/* Floating overlay panels (reader toolbar, contents, find bar, help) */
QFrame#overlayPanel {{
    background: {PANEL}; border: 1px solid {secondary_rgba(0.6)}; border-radius: 14px;
}}
QLabel#docTitle {{ font-weight: 600; padding: 0 6px; }}
QLabel#dim {{ color: {TEXT_DIM.name()}; }}
QLabel#heading {{ font-size: 20pt; font-weight: 600; }}
QLabel#emptyHint {{ color: {TEXT_DIM.name()}; font-size: 12pt; }}
QLabel#helpHeading {{ font-weight: 600; font-size: 12pt; color: {SECONDARY.name()}; padding-bottom: 4px; }}
QFrame#dropIndicator {{ background: {ACCENT.name()}; border-radius: 2px; }}

QLineEdit {{
    background: rgba(255, 255, 255, 0.06); border: 1px solid {BORDER};
    border-radius: 9px; padding: 6px 10px; selection-background-color: {ACCENT.name()};
}}
QLineEdit:focus {{ border: 1px solid {accent_rgba(0.7)}; background: rgba(255, 255, 255, 0.09); }}
QLineEdit#pageField {{ padding: 4px 4px; }}

/* Breadcrumb */
QPushButton#crumb {{
    background: transparent; border: none; border-radius: 8px; padding: 5px 9px;
    font-size: 11pt; color: {TEXT_DIM.name()};
}}
QPushButton#crumb:hover {{ background: {HOVER}; color: {TEXT.name()}; }}
QPushButton#crumb[current="true"] {{ color: {TEXT.name()}; font-weight: 600; }}
QPushButton#crumb[dropTarget="true"] {{ background: {accent_rgba(0.3)}; }}

QPushButton {{
    background: rgba(255, 255, 255, 0.07); border: 1px solid {BORDER};
    border-radius: 9px; padding: 6px 14px;
}}
QPushButton:hover {{ background: rgba(255, 255, 255, 0.12); }}
QPushButton:default {{ background: {accent_rgba(0.35)}; border-color: {accent_rgba(0.6)}; }}

/* Library frames */
QFrame#boardColumn {{
    background: {secondary_rgba(0.06)}; border: 1px solid {secondary_rgba(0.45)}; border-radius: 14px;
}}
QFrame#sidePanel {{
    background: {secondary_rgba(0.06)}; border: 1px solid {secondary_rgba(0.45)}; border-radius: 16px;
}}
QPushButton#ghost {{
    background: transparent; border: none; border-radius: 8px; padding: 6px 10px; color: {TEXT_DIM.name()};
}}
QPushButton#ghost:hover {{ background: {HOVER}; color: {TEXT.name()}; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}

QProgressBar {{ background: rgba(255, 255, 255, 0.12); border: none; border-radius: 2px; min-height: 4px; max-height: 4px; }}
QProgressBar::chunk {{ background: {ACCENT.name()}; border-radius: 2px; }}

QListView, QTreeWidget {{ background: transparent; border: none; outline: none; }}
QTreeWidget::item {{ padding: 5px 4px; border-radius: 6px; }}
QTreeWidget::item:hover {{ background: {HOVER}; }}
QTreeWidget::item:selected {{ background: {accent_rgba(0.25)}; color: {TEXT.name()}; }}
QTreeWidget::branch, QTreeWidget::branch:selected, QTreeWidget::branch:hover {{ background: transparent; }}
QTreeWidget::branch:has-children:closed {{ image: url({ASSETS}/chevron-right.svg); }}
QTreeWidget::branch:has-children:open {{ image: url({ASSETS}/chevron-down.svg); }}

QMenu {{
    background: {MENU}; border: 1px solid {secondary_rgba(0.55)}; border-radius: 10px; padding: 6px;
}}
QMenu::item {{ padding: 6px 22px 6px 12px; border-radius: 6px; }}
QMenu::item:selected {{ background: {accent_rgba(0.25)}; }}
QMenu::item:disabled {{ color: {TEXT_DIM.name()}; }}
QMenu::separator {{ height: 1px; background: {secondary_rgba(0.3)}; margin: 5px 8px; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 4px 2px; }}
QScrollBar::handle:vertical {{
    background: rgba(255, 255, 255, 0.22); border-radius: 3px; min-height: 36px;
}}
QScrollBar::handle:vertical:hover {{ background: rgba(255, 255, 255, 0.38); }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px 4px; }}
QScrollBar::handle:horizontal {{
    background: rgba(255, 255, 255, 0.22); border-radius: 3px; min-width: 36px;
}}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QSlider::groove:horizontal {{ height: 4px; background: rgba(255,255,255,0.15); border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT.name()}; border-radius: 2px; }}
QSlider::handle:horizontal {{
    background: {TEXT.name()}; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px;
}}

QDialog, QMessageBox, QInputDialog, QFileDialog {{ background: {PANEL_SOLID}; }}
"""
