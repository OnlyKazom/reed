"""Colors and the application stylesheet.

Sketchbook: ink on paper, after the quiet hand-drawn look of Tsukumizu's manga. The window is plain paper
(or a picture you choose, washed over with paper); bars, panels, columns and menus are sheets of paper with
slightly uneven ink outlines (reed.frames draws them); what's checked or dropped onto gets grey screentone
dots, what's hovered a light pencil wash. Folders keep their colours as soft washes inside ink lines
(folderstyle). The font is the system's (Plasma's font settings), so Arabic and Latin text match the desktop.
"""
import os

from PySide6.QtGui import QBrush, QColor, QPainter, QPalette, QPixmap
from PySide6.QtWidgets import QApplication

PAPER = QColor("#f3efe6")               # the window
SHEET = QColor("#fbf9f4")               # bars, panels, menus
INK = QColor("#3a3733")                 # lines, icons, what's selected
TEXT = QColor("#33312e")
TEXT_DIM = QColor("#8a847a")
DANGER = QColor("#b9473f")              # red ink: late deadlines, the close button
BACKDROP = PAPER
PANEL_SOLID = SHEET.name()
MENU = SHEET.name()
HOVER = "rgba(58, 55, 51, 0.07)"
PRESSED = "rgba(58, 55, 51, 0.13)"
BORDER = "rgba(58, 55, 51, 0.22)"
ACCENT = INK                            # marks what's hovered, selected or active
panel_opacity = 0.88                   # how solid bars, panels, columns and menus are (Settings → Panel transparency)
ON_DARK = QColor("#ffffff")             # text and icons over a dark part of a background picture
ON_DARK_DIM = QColor("#e4dfd6")
ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")


def set_panel_opacity(value: float) -> None:
    global panel_opacity
    panel_opacity = max(0.3, min(1.0, value))


def on_glass_dark(w, rect=None) -> bool:
    """Is w (or rect, in w's coordinates) inside a glass panel, over a dark part of the background picture?
    Then what's painted there is white. Decided right where it's painted: a file name over a dark patch turns
    white even when the rest of its panel is light."""
    panel = w
    while panel is not None and not panel.property("glass"):
        panel = panel.parentWidget()
    if panel is None:
        return False
    backdrop = getattr(w.window(), "backdrop", None)
    if backdrop is None or not backdrop.has_picture() or not backdrop.isAncestorOf(w):
        return False
    from PySide6.QtCore import QRect
    r = rect if rect is not None else w.rect()
    return backdrop.luminance(QRect(w.mapTo(backdrop, r.topLeft()), r.size())) < 0.45


def text(w, rect=None) -> QColor:
    """Text colour for something painted in w: ink, or white over dark glass."""
    return ON_DARK if on_glass_dark(w, rect) else TEXT


def dim(w, rect=None) -> QColor:
    return ON_DARK_DIM if on_glass_dark(w, rect) else TEXT_DIM


def ink(w, alpha: float = 1.0, rect=None) -> QColor:
    """Ink for lines, marks and hovers painted in w (white over dark glass), at alpha."""
    c = QColor(ON_DARK if on_glass_dark(w, rect) else INK)
    c.setAlphaF(alpha)
    return c


def accent(alpha: float) -> QColor:
    c = QColor(ACCENT)
    c.setAlphaF(alpha)
    return c


def accent_white(alpha: float) -> QColor:
    return QColor(255, 255, 255, round(255 * alpha))


def accent_rgba(alpha: float) -> str:
    return f"rgba({ACCENT.red()}, {ACCENT.green()}, {ACCENT.blue()}, {alpha})"


def tone(alpha: float = 1.0) -> QBrush:
    """Screentone: a brush of small grey dots, like the printed tones in a manga."""
    pm = QPixmap(os.path.join(ASSETS, "tone@2x.png"))
    pm.setDevicePixelRatio(2)
    if alpha < 1:
        faded = QPixmap(pm.size())
        faded.setDevicePixelRatio(2)
        faded.fill(QColor(0, 0, 0, 0))
        p = QPainter(faded)
        p.setOpacity(alpha)
        p.drawPixmap(0, 0, pm)
        p.end()
        pm = faded
    return QBrush(pm)


def text_selection(night: bool) -> QColor:
    """Selected text in a document: a warm pencil grey multiplied into white paper (a dark one screened into
    night pages), so the text under it keeps its own colour."""
    return QColor(78, 74, 68) if night else QColor(212, 205, 192)


def apply(app: QApplication) -> None:
    app.setStyle("Fusion")
    pal = QPalette()
    pal.setColor(QPalette.Window, PAPER)
    pal.setColor(QPalette.WindowText, TEXT)
    pal.setColor(QPalette.Base, SHEET)
    pal.setColor(QPalette.AlternateBase, PAPER)
    pal.setColor(QPalette.Text, TEXT)
    pal.setColor(QPalette.Button, SHEET)
    pal.setColor(QPalette.ButtonText, TEXT)
    pal.setColor(QPalette.ToolTipBase, SHEET)
    pal.setColor(QPalette.ToolTipText, TEXT)
    pal.setColor(QPalette.PlaceholderText, TEXT_DIM)
    pal.setColor(QPalette.Highlight, INK)
    pal.setColor(QPalette.HighlightedText, SHEET)
    pal.setColor(QPalette.Disabled, QPalette.Text, TEXT_DIM)
    pal.setColor(QPalette.Disabled, QPalette.ButtonText, TEXT_DIM)
    app.setPalette(pal)
    app.setStyleSheet(stylesheet())


def stylesheet() -> str:
    return f"""
QWidget {{ color: {TEXT.name()}; }}
QToolTip {{        /* (reed.tooltip shows its own; this is just in case one slips through) */
    background: #2f2c29; color: {PAPER.name()}; border: none; padding: 5px 9px;
}}

/* Round icon buttons */
QToolButton {{
    background: transparent; border: none; border-radius: 10px; padding: 6px;
}}
QToolButton:hover {{ background: {accent_rgba(0.08)}; }}
QToolButton:pressed {{ background: {accent_rgba(0.14)}; }}
QToolButton:checked {{ background-color: {accent_rgba(0.05)}; background-image: url({ASSETS}/tone.png); }}
QToolButton::menu-indicator {{ image: none; width: 0; }}

/* the window's own buttons at the end of the reader's toolbar: round, and close turns a soft red */
QToolButton#winButton, QToolButton#winClose {{ border-radius: 15px; }}
QToolButton#winClose:hover {{ background: rgba(185, 71, 63, 0.85); }}
QToolButton#winClose:pressed {{ background: rgba(160, 56, 50, 0.95); }}

QLabel#docTitle {{ font-weight: 600; padding: 0 6px; }}
QLabel#dim {{ color: {TEXT_DIM.name()}; }}
QLabel#heading {{ font-size: 20pt; font-weight: 600; }}
QLabel#panelTitle {{ font-weight: 600; font-size: 11pt; color: {ACCENT.name()}; }}
QLabel#emptyHint {{ color: {TEXT_DIM.name()}; font-size: 12pt; }}
QLabel#helpHeading {{ font-weight: 600; font-size: 12pt; color: {ACCENT.name()}; padding-bottom: 4px; }}
QFrame#dropIndicator {{ background: {ACCENT.name()}; border-radius: 2px; }}

QLineEdit {{
    background: rgba(58, 55, 51, 0.06); border: 1px solid {BORDER};
    border-radius: 9px; padding: 6px 10px;
    selection-background-color: {ACCENT.name()}; selection-color: {SHEET.name()};
}}
QLineEdit:focus {{ border: 1px solid {accent_rgba(0.7)}; background: rgba(58, 55, 51, 0.09); }}
QLineEdit#pageField {{ padding: 4px 4px; }}
/* in a glass panel, over a dark part of the background picture (LibraryView.retint sets glassDark on each) */
QLabel[glassDark="true"], QLabel#panelTitle[glassDark="true"] {{ color: {ON_DARK.name()}; }}
QLabel#dim[glassDark="true"], QLabel#emptyHint[glassDark="true"] {{ color: {ON_DARK_DIM.name()}; }}
QPushButton[glassDark="true"] {{ color: {ON_DARK.name()}; background: rgba(255, 255, 255, 0.10); border-color: rgba(255, 255, 255, 0.3); }}
QPushButton#ghost[glassDark="true"] {{ color: {ON_DARK_DIM.name()}; background: transparent; }}
QPushButton#ghost[glassDark="true"]:hover {{ color: {ON_DARK.name()}; background: rgba(255, 255, 255, 0.12); }}
QLineEdit[glassDark="true"] {{ color: {ON_DARK.name()}; background: rgba(255, 255, 255, 0.12); border: 1px solid rgba(255, 255, 255, 0.3); }}
QToolButton[glassDark="true"]:hover {{ background: rgba(255, 255, 255, 0.14); }}
QTreeWidget[glassDark="true"] {{ color: {ON_DARK.name()}; }}
QMenu[glassDark="true"]::item {{ color: {ON_DARK.name()}; }}
QMenu[glassDark="true"]::item:selected {{ background: rgba(255, 255, 255, 0.16); }}
QMenu[glassDark="true"]::item:disabled {{ color: {ON_DARK_DIM.name()}; }}
QMenu[glassDark="true"]::separator {{ background: rgba(255, 255, 255, 0.25); }}
QSlider[glassDark="true"]::groove:horizontal {{ background: rgba(255, 255, 255, 0.25); }}
QSlider[glassDark="true"]::sub-page:horizontal {{ background: {ON_DARK.name()}; }}
QLineEdit[onDark="true"] {{ color: {ON_DARK.name()}; background: rgba(255, 255, 255, 0.14); border: 1px solid rgba(255, 255, 255, 0.38); }}
QDateEdit {{
    background: rgba(58, 55, 51, 0.06); border: 1px solid {BORDER}; border-radius: 9px; padding: 5px 8px;
}}
QDateEdit:focus {{ border: 1px solid {accent_rgba(0.7)}; }}
QDateEdit::drop-down {{ width: 0; border: none; }}
QCalendarWidget QWidget {{ alternate-background-color: {MENU}; }}
QCalendarWidget QToolButton {{ color: {TEXT.name()}; padding: 4px 8px; }}
QCalendarWidget QAbstractItemView {{
    background: {MENU}; selection-background-color: {ACCENT.name()}; selection-color: {SHEET.name()}; outline: none;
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
QPushButton:default {{ background-color: {accent_rgba(0.04)}; background-image: url({ASSETS}/tone.png); border-color: {accent_rgba(0.55)}; }}

QPushButton#ghost {{
    background: transparent; border: none; border-radius: 8px; padding: 6px 10px; color: {TEXT_DIM.name()};
}}
QPushButton#ghost:hover {{ background: {accent_rgba(0.12)}; color: {TEXT.name()}; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}

QProgressBar {{ background: rgba(58, 55, 51, 0.12); border: none; border-radius: 2px; min-height: 4px; max-height: 4px; }}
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
QMenu::item:selected {{ background: {accent_rgba(0.09)}; }}
QMenu::item:disabled {{ color: {TEXT_DIM.name()}; }}
QMenu::separator {{ height: 1px; background: {accent_rgba(0.14)}; margin: 5px 8px; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 4px 2px; }}
QScrollBar::handle:vertical {{
    background: rgba(58, 55, 51, 0.22); border-radius: 3px; min-height: 36px;
}}
QScrollBar::handle:vertical:hover {{ background: {accent_rgba(0.5)}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px 4px; }}
QScrollBar::handle:horizontal {{
    background: rgba(58, 55, 51, 0.22); border-radius: 3px; min-width: 36px;
}}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QSlider::groove:horizontal {{ height: 4px; background: rgba(58,55,51,0.15); border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT.name()}; border-radius: 2px; }}
QSlider::handle:horizontal {{
    background: {SHEET.name()}; border: 1.5px solid {INK.name()}; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px;
}}

QDialog, QMessageBox, QInputDialog, QFileDialog {{ background: {PANEL_SOLID}; }}
"""
