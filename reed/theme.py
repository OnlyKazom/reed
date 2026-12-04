"""Colors and the application stylesheet.

The window is a starry night sky (reed.space). The library, its menus and dialogs and the F1 sheet are "night":
dark glass boxes with a thin white edge (frames.paint_box); widgets inside anything with the "night" property
(and in dialogs) get the night rules at the end of the stylesheet. The reader's bars are still sheets of paper
with slightly uneven ink outlines (frames.Frame), with grey screentone dots for what's checked and a light
pencil wash for what's hovered. All text is white with a thin black outline (reed.outline). The font is the
system's (Plasma's font settings), so Arabic and Latin text match the desktop.
"""
import os

from PySide6.QtGui import QBrush, QColor, QPainter, QPalette, QPixmap
from PySide6.QtWidgets import QApplication

SPACE = QColor(31, 36, 42)              # the window: the dark blue-black of the night sky (reed.space)
PAPER = QColor("#f3efe6")               # paper (menus, dialogs)
SHEET = QColor("#fbf9f4")               # bars, panels, menus
INK = QColor("#3a3733")                 # lines, icons, what's selected
TEXT = QColor("#ffffff")               # all text is white with a thin black outline (reed.outline): readable on anything
TEXT_DIM = QColor("#d9d4ca")            # quieter text (counts, hints): a light grey, outlined the same way
OUTLINE = QColor("#000000")
DANGER = QColor("#b9473f")              # red ink: the close button, a sync error
NIGHT = QColor(15, 18, 23)              # night boxes and dialogs (frames.paint_box)
HOVER = "rgba(58, 55, 51, 0.07)"
PRESSED = "rgba(58, 55, 51, 0.13)"
BORDER = "rgba(58, 55, 51, 0.22)"
ACCENT = INK                            # marks what's hovered, selected or active
panel_opacity = 0.88                   # how solid bars, panels, columns and menus are
ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")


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
    from reed.outline import Style
    app.setStyle(Style("Fusion"))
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
QLabel#panelTitle {{ font-weight: 600; font-size: 11pt; }}
QLabel#emptyHint {{ color: {TEXT_DIM.name()}; font-size: 12pt; }}
QLabel#helpHeading {{ font-weight: 600; font-size: 12pt; padding-bottom: 4px; }}
QFrame#boxIndicator {{ background: #ffffff; border: 1px solid #000000; border-radius: 2px; }}

/* (reed.outline.Field paints a field's box, so its outline doesn't go round the box too) */
QLineEdit {{
    background: transparent; border: 1px solid transparent; padding: 6px 10px;
    selection-background-color: {ACCENT.name()}; selection-color: {SHEET.name()};
}}
QLineEdit#pageField {{ padding: 4px 4px; }}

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

/* menus and their items are drawn by reed.outline.Style (a background here would make Qt draw them itself) */
QMenu {{ padding: 6px; }}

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

QDialog, QMessageBox, QInputDialog, QFileDialog {{ background: {NIGHT.name()}; }}

/* night: the library, its menus, dialogs, the F1 sheet (white washes instead of ink ones) */
*[night="true"] QPushButton, QDialog QPushButton {{
    background: rgba(255, 255, 255, 0.07); border: 1px solid rgba(255, 255, 255, 0.22);
}}
*[night="true"] QPushButton:hover, QDialog QPushButton:hover {{ background: rgba(255, 255, 255, 0.14); }}
*[night="true"] QPushButton:default, QDialog QPushButton:default {{
    background-image: none; background-color: rgba(255, 255, 255, 0.16); border-color: rgba(255, 255, 255, 0.6);
}}
*[night="true"] QPushButton#ghost {{ background: transparent; border: none; }}
*[night="true"] QPushButton#ghost:hover {{ background: rgba(255, 255, 255, 0.10); }}
*[night="true"] QToolButton:hover, QDialog QToolButton:hover {{ background: rgba(255, 255, 255, 0.10); }}
*[night="true"] QToolButton:checked {{ background-image: none; background-color: rgba(255, 255, 255, 0.16); }}
*[night="true"] QScrollBar::handle:vertical, *[night="true"] QScrollBar::handle:horizontal,
QDialog QScrollBar::handle:vertical {{ background: rgba(255, 255, 255, 0.18); }}
*[night="true"] QScrollBar::handle:vertical:hover {{ background: rgba(255, 255, 255, 0.35); }}
*[night="true"] QProgressBar, QDialog QProgressBar {{ background: rgba(255, 255, 255, 0.14); }}
*[night="true"] QProgressBar::chunk, QDialog QProgressBar::chunk {{ background: #ffffff; }}
"""
