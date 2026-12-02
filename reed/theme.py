"""Colors and the application stylesheet.

Black and white: the window glass is a neutral black; bars, panels, columns and menus are glossy black
(reed.frames paints them: a soft shine across the top and a thin light edge), and whatever is hovered,
selected or active is marked in white. Folders keep the colours you gave them, shown deeper (folderstyle).
The font is the system's (Plasma's font settings), so Arabic and Latin text match the desktop.
"""
import os

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

TEXT = QColor("#f2f2f2")
TEXT_DIM = QColor("#9c9c9c")
DANGER = QColor("#ff8a8a")              # the few things that warn keep a soft red (late deadlines, close)
BACKDROP = QColor(10, 10, 11)           # alpha is applied from settings
PANEL_SOLID = "#161617"
MENU = "#141415"
HOVER = "rgba(255, 255, 255, 0.08)"
PRESSED = "rgba(255, 255, 255, 0.14)"
BORDER = "rgba(255, 255, 255, 0.09)"
ACCENT = QColor("#ffffff")              # marks what's hovered, selected or active
GLOSS_TOP = QColor(38, 38, 41)          # glossy black: a little lighter at the top…
GLOSS_BOTTOM = QColor(8, 8, 9)          # …and deep below
ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")


def accent(alpha: float) -> QColor:
    c = QColor(ACCENT)
    c.setAlphaF(alpha)
    return c


def accent_rgba(alpha: float) -> str:
    return f"rgba({ACCENT.red()}, {ACCENT.green()}, {ACCENT.blue()}, {alpha})"


def text_selection(night: bool) -> QColor:
    """Selected text in a document: a light grey multiplied into white paper (a dark one screened into night
    pages), so the text under it keeps its own colour."""
    return QColor(78, 78, 82) if night else QColor(196, 196, 198)


def default_opacity() -> float:
    """Backdrop opacity: lighter when KWin blurs what's behind, so the frost shows."""
    from reed import blur
    return 0.68 if blur.available() else 0.82


def apply(app: QApplication) -> None:
    app.setStyle("Fusion")
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(PANEL_SOLID))
    pal.setColor(QPalette.WindowText, TEXT)
    pal.setColor(QPalette.Base, QColor("#121213"))
    pal.setColor(QPalette.AlternateBase, QColor("#1a1a1c"))
    pal.setColor(QPalette.Text, TEXT)
    pal.setColor(QPalette.Button, QColor("#222224"))
    pal.setColor(QPalette.ButtonText, TEXT)
    pal.setColor(QPalette.ToolTipBase, QColor(PANEL_SOLID))
    pal.setColor(QPalette.ToolTipText, TEXT)
    pal.setColor(QPalette.PlaceholderText, TEXT_DIM)
    pal.setColor(QPalette.Highlight, ACCENT)
    pal.setColor(QPalette.HighlightedText, QColor("#000000"))
    pal.setColor(QPalette.Disabled, QPalette.Text, TEXT_DIM)
    pal.setColor(QPalette.Disabled, QPalette.ButtonText, TEXT_DIM)
    app.setPalette(pal)
    app.setStyleSheet(stylesheet())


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
QToolButton:hover {{ background: {accent_rgba(0.12)}; }}
QToolButton:pressed {{ background: {accent_rgba(0.2)}; }}
QToolButton:checked {{ background: {accent_rgba(0.24)}; }}
QToolButton::menu-indicator {{ image: none; width: 0; }}

/* the window's own buttons at the end of the reader's toolbar: round, and close turns a soft red */
QToolButton#winButton, QToolButton#winClose {{ border-radius: 15px; }}
QToolButton#winClose:hover {{ background: rgba(226, 80, 92, 0.88); }}
QToolButton#winClose:pressed {{ background: rgba(196, 58, 70, 0.95); }}

QLabel#docTitle {{ font-weight: 600; padding: 0 6px; }}
QLabel#dim {{ color: {TEXT_DIM.name()}; }}
QLabel#heading {{ font-size: 20pt; font-weight: 600; }}
QLabel#panelTitle {{ font-weight: 600; font-size: 11pt; color: {ACCENT.name()}; }}
QLabel#emptyHint {{ color: {TEXT_DIM.name()}; font-size: 12pt; }}
QLabel#helpHeading {{ font-weight: 600; font-size: 12pt; color: {ACCENT.name()}; padding-bottom: 4px; }}
QFrame#dropIndicator {{ background: {ACCENT.name()}; border-radius: 2px; }}

QLineEdit {{
    background: rgba(255, 255, 255, 0.06); border: 1px solid {BORDER};
    border-radius: 9px; padding: 6px 10px;
    selection-background-color: {ACCENT.name()}; selection-color: #000000;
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
    background: {MENU}; selection-background-color: {ACCENT.name()}; selection-color: #000000; outline: none;
}}
QCalendarWidget QWidget#qt_calendar_navigationbar {{ background: {MENU}; }}

/* Breadcrumb */
QPushButton#crumb {{
    background: transparent; border: none; border-radius: 8px; padding: 5px 9px;
    font-size: 11pt; color: {TEXT_DIM.name()};
}}
QPushButton#crumb:hover {{ background: {accent_rgba(0.12)}; color: {TEXT.name()}; }}
QPushButton#crumb[current="true"] {{ color: {ACCENT.name()}; font-weight: 600; }}
QPushButton#crumb[dropTarget="true"] {{ background: {accent_rgba(0.3)}; }}

QPushButton {{
    background: {accent_rgba(0.07)}; border: 1px solid {accent_rgba(0.16)};
    border-radius: 9px; padding: 6px 14px;
}}
QPushButton:hover {{ background: {accent_rgba(0.13)}; }}
QPushButton:default {{ background: {accent_rgba(0.18)}; border-color: {accent_rgba(0.4)}; }}

QPushButton#ghost {{
    background: transparent; border: none; border-radius: 8px; padding: 6px 10px; color: {TEXT_DIM.name()};
}}
QPushButton#ghost:hover {{ background: {accent_rgba(0.12)}; color: {TEXT.name()}; }}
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
    background: {MENU}; border: 1px solid {accent_rgba(0.16)}; border-radius: 10px; padding: 6px;
}}
QMenu[reedMenu="true"] {{ background: transparent; border: none; }}
QMenu::item {{ padding: 6px 22px 6px 12px; border-radius: 6px; }}
QMenu::item:selected {{ background: {accent_rgba(0.16)}; }}
QMenu::item:disabled {{ color: {TEXT_DIM.name()}; }}
QMenu::separator {{ height: 1px; background: {accent_rgba(0.14)}; margin: 5px 8px; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 4px 2px; }}
QScrollBar::handle:vertical {{
    background: rgba(255, 255, 255, 0.22); border-radius: 3px; min-height: 36px;
}}
QScrollBar::handle:vertical:hover {{ background: {accent_rgba(0.6)}; }}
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
