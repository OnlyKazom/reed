"""Colors and the application stylesheet.

The window glass is a fixed dark blue-grey. A second colour, picked in Settings, frames and
tints the library columns and panels, menus and the reader's floating panels, and marks what's
hovered, selected or active (selected text too). set_secondary() swaps it everywhere at once.
The font is the system's (Plasma's font settings), so Arabic and Latin text match the desktop.
"""
import os

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

TEXT = QColor("#eef0f6")
TEXT_DIM = QColor("#a3a8b8")
DANGER = QColor("#ff8a8a")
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
ACCENT = SECONDARY    # the same colour marks selected / active things
PANEL = ""            # the reader's floating panels
MENU = ""             # popup menus
_PANEL_COLOR = QColor()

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


def panel_color() -> QColor:
    return QColor(_PANEL_COLOR)


def secondary_rgba(alpha: float) -> str:
    return _rgba(SECONDARY, alpha)


def secondary(alpha: float) -> QColor:
    c = QColor(SECONDARY)
    c.setAlphaF(alpha)
    return c


def on_secondary() -> QColor:
    """Text colour that reads well on a solid patch of the second colour."""
    return QColor("#1b140f") if SECONDARY.lightnessF() > 0.5 else QColor("#ffffff")


def text_selection(night: bool) -> QColor:
    """Selected text in a document: a soft tint of the second colour. It is multiplied into white
    paper (screened into night pages), so the text under it keeps its own colour."""
    h, s, l, _ = QColor(SECONDARY).getHslF()
    if night:
        return QColor.fromHslF(h, s * 0.75, min(l, 0.22))
    return QColor.fromHslF(h, s * 0.9, min(max(l, 0.81), 0.88))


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
    _PANEL_COLOR.setRgb(_mix(_PANEL_BASE, SECONDARY, 0.30).rgb())
    _PANEL_COLOR.setAlphaF(0.95)
    PANEL = _rgba(_PANEL_COLOR, 0.95)
    MENU = _mix(_MENU_BASE, SECONDARY, 0.24).name()
    app = QApplication.instance()
    if app is not None and app.property("reedThemed"):
        pal = app.palette()
        pal.setColor(QPalette.Highlight, SECONDARY)
        pal.setColor(QPalette.HighlightedText, on_secondary())
        app.setPalette(pal)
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
QToolButton:hover {{ background: {secondary_rgba(0.2)}; }}
QToolButton:pressed {{ background: {secondary_rgba(0.32)}; }}
QToolButton:checked {{ background: {secondary_rgba(0.38)}; }}
QToolButton::menu-indicator {{ image: none; width: 0; }}

/* the window's own buttons at the end of the reader's toolbar: round, and close turns a soft red */
QToolButton#winButton, QToolButton#winClose {{ border-radius: 15px; }}
QToolButton#winClose:hover {{ background: rgba(226, 80, 92, 0.88); }}
QToolButton#winClose:pressed {{ background: rgba(196, 58, 70, 0.95); }}

QLabel#docTitle {{ font-weight: 600; padding: 0 6px; }}
QLabel#dim {{ color: {TEXT_DIM.name()}; }}
QLabel#heading {{ font-size: 20pt; font-weight: 600; }}
QLabel#panelTitle {{ font-weight: 600; font-size: 11pt; color: {SECONDARY.name()}; }}
QLabel#emptyHint {{ color: {TEXT_DIM.name()}; font-size: 12pt; }}
QLabel#helpHeading {{ font-weight: 600; font-size: 12pt; color: {SECONDARY.name()}; padding-bottom: 4px; }}
QFrame#dropIndicator {{ background: {ACCENT.name()}; border-radius: 2px; }}

QLineEdit {{
    background: rgba(255, 255, 255, 0.06); border: 1px solid {BORDER};
    border-radius: 9px; padding: 6px 10px;
    selection-background-color: {SECONDARY.name()}; selection-color: {on_secondary().name()};
}}
QLineEdit:focus {{ border: 1px solid {accent_rgba(0.7)}; background: rgba(255, 255, 255, 0.09); }}
QLineEdit#pageField {{ padding: 4px 4px; }}
QDateEdit {{
    background: rgba(255, 255, 255, 0.06); border: 1px solid {BORDER}; border-radius: 9px; padding: 5px 8px;
}}
QDateEdit:focus {{ border: 1px solid {accent_rgba(0.7)}; }}
QDateEdit::drop-down {{ width: 0; border: none; }}
QCalendarWidget QWidget {{ alternate-background-color: {MENU}; }}
QCalendarWidget QToolButton {{ color: {TEXT.name()}; padding: 4px 8px; }}
QCalendarWidget QAbstractItemView {{
    background: {MENU}; selection-background-color: {SECONDARY.name()}; selection-color: #1b140f; outline: none;
}}
QCalendarWidget QWidget#qt_calendar_navigationbar {{ background: {MENU}; }}

/* Breadcrumb */
QPushButton#crumb {{
    background: transparent; border: none; border-radius: 8px; padding: 5px 9px;
    font-size: 11pt; color: {TEXT_DIM.name()};
}}
QPushButton#crumb:hover {{ background: {secondary_rgba(0.2)}; color: {TEXT.name()}; }}
QPushButton#crumb[current="true"] {{ color: {SECONDARY.name()}; font-weight: 600; }}
QPushButton#crumb[dropTarget="true"] {{ background: {accent_rgba(0.3)}; }}

QPushButton {{
    background: {secondary_rgba(0.14)}; border: 1px solid {_mix(_PANEL_BASE, SECONDARY, 0.6).name()};
    border-radius: 9px; padding: 6px 14px;
}}
QPushButton:hover {{ background: {secondary_rgba(0.26)}; }}
QPushButton:default {{ background: {accent_rgba(0.35)}; border-color: {accent_rgba(0.6)}; }}

QPushButton#ghost {{
    background: transparent; border: none; border-radius: 8px; padding: 6px 10px; color: {TEXT_DIM.name()};
}}
QPushButton#ghost:hover {{ background: {secondary_rgba(0.2)}; color: {TEXT.name()}; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}

QProgressBar {{ background: rgba(255, 255, 255, 0.12); border: none; border-radius: 2px; min-height: 4px; max-height: 4px; }}
QProgressBar::chunk {{ background: {ACCENT.name()}; border-radius: 2px; }}

QListView, QTreeWidget {{ background: transparent; border: none; outline: none; }}
QTreeWidget::item {{ padding: 5px 4px; border-radius: 6px; }}
/* the contents list paints its own hover band across the whole row (reader.ContentsTree) */
QTreeWidget::item:hover {{ background: transparent; }}
QTreeWidget::branch, QTreeWidget::branch:selected, QTreeWidget::branch:hover {{ background: transparent; }}
QTreeWidget::branch:has-children:closed {{ image: url({ASSETS}/chevron-right.svg); }}
QTreeWidget::branch:has-children:open {{ image: url({ASSETS}/chevron-down.svg); }}

QMenu {{
    background: {MENU}; border: 2px solid {_mix(QColor(MENU), SECONDARY, 0.85).name()}; border-radius: 10px; padding: 6px;
}}
QMenu[reedMenu="true"] {{ background: transparent; border: none; }}
QMenu::item {{ padding: 6px 22px 6px 12px; border-radius: 6px; }}
QMenu::item:selected {{ background: {secondary_rgba(0.38)}; }}
QMenu::item:disabled {{ color: {TEXT_DIM.name()}; }}
QMenu::separator {{ height: 1px; background: {secondary_rgba(0.45)}; margin: 5px 8px; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 4px 2px; }}
QScrollBar::handle:vertical {{
    background: rgba(255, 255, 255, 0.22); border-radius: 3px; min-height: 36px;
}}
QScrollBar::handle:vertical:hover {{ background: {secondary_rgba(0.75)}; }}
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
