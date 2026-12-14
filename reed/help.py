"""Keyboard shortcut cheat sheet shown over the whole window (F1)."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from reed.frames import NightFrame


READER = [
    ("Controls (click the page to close)", "Point at the top edge  ·  Ctrl+M  ·  M"),
    ("Back to library", "Esc  ·  Backspace  ·  Mouse back"),
    ("Scroll", "↑ ↓  ·  J K  ·  Wheel  ·  Drag empty space"),
    ("Screen down / up", "Space / Shift+Space  ·  PgDn / PgUp"),
    ("Next / previous page, shown whole", "→ / ←"),
    ("First / last page", "Home / End"),
    ("Go to page", "Ctrl+G"),
    ("Find  ·  next  ·  previous", "Ctrl+F  ·  F3 / Enter  ·  Shift+F3"),
    ("Zoom in / out", "Ctrl + / Ctrl −  ·  Ctrl+Wheel"),
    ("Fit width  ·  fit page  ·  100%", "Ctrl+0  ·  Ctrl+2  ·  Ctrl+1"),
    ("Contents (click anywhere to close)", "C  ·  Ctrl+C with nothing selected"),
    ("In contents: go there  ·  open sub-chapters", "Click  ·  Right-click"),
    ("Night pages", "Ctrl+I  ·  N"),
    ("Copy selected text  ·  select page", "Ctrl+C  ·  Ctrl+A"),
    ("Translate  ·  search on Google (selected text)", "T  ·  S  ·  right-click the selection"),
    ("Close the translation", "Click anywhere  ·  Mouse back  ·  Esc"),
    ("Select word / line", "Double / triple click"),
    ("Change a selection", "Drag the round grips at its ends"),
    ("Right button", "Works like the left one"),
]

LIBRARY = [
    ("Show / hide a folder's columns", "Click its star"),
    ("Open a file", "Click it"),
    ("Move a star  ·  a box", "Drag it  ·  drag the box by its name"),
    ("Move around  ·  zoom", "Drag empty space  ·  mouse wheel (Ctrl+wheel over a box)"),
    ("Reopen last file", "Mouse forward"),
    ("Cancel preparing a slide deck", "Esc  ·  Mouse back"),
    ("Sync now  ·  sync settings", "Click the sync star  ·  hold it (or right-click)"),
    ("Open a file from disk", "Ctrl+O"),
    ("New star (folder)", "Ctrl+Shift+N  ·  right-click empty space"),
    ("Add a column  ·  rename  ·  colour", "Right-click a star"),
    ("New group  ·  rename a column", "Right-click a box's name"),
    ("Rearrange files, groups", "Drag and drop"),
    ("File a recent file", "Drag it onto a star or into a group"),
    ("Rename a group / column", "Double-click its title"),
    ("Rename a file", "Right-click it → Rename file…"),
    ("Delete a file / group / column", "Right-click → Delete… (goes to the trash)"),
    ("Search your library", "Ctrl+F  ·  /"),
]

CONTROLLER = [
    ("Move the pointer  ·  click (hold: drag)", "Left stick  ·  A"),
    ("Right-click (menus)", "X"),
    ("Back  ·  close", "B"),
    ("Scroll  ·  move the map", "Right stick"),
    ("Zoom out / in", "LT / RT"),
    ("Turn pages  ·  move in menus", "D-pad"),
    ("Screen up / down", "LB / RB"),
    ("Type (search, find, names)", "Y: an on-screen keyboard"),
    ("Full screen  ·  this help", "Start  ·  View"),
]

GENERAL = [
    ("Full screen  ·  leave it", "F11  ·  Esc"),
    ("This help", "F1"),
    ("Quit", "Ctrl+Q"),
]


def _section(title, rows):
    box = QVBoxLayout()
    box.setSpacing(6)
    head = QLabel(title, objectName="helpHeading")
    box.addWidget(head)
    grid = QGridLayout()
    grid.setHorizontalSpacing(24)
    grid.setVerticalSpacing(7)
    for r, (what, keys) in enumerate(rows):
        grid.addWidget(QLabel(what, objectName="dim"), r, 0)
        k = QLabel(keys)
        k.setStyleSheet("font-weight: 500;")
        grid.addWidget(k, r, 1)
    box.addLayout(grid)
    box.addStretch(1)
    return box


class HelpOverlay(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.hide()
        panel = NightFrame()
        cols = QHBoxLayout(panel)
        cols.setContentsMargins(28, 24, 28, 24)
        cols.setSpacing(40)
        left = QVBoxLayout()
        left.addLayout(_section("Reading", READER))
        left.addSpacing(16)
        left.addLayout(_section("Game controller", CONTROLLER))
        cols.addLayout(left)
        right = QVBoxLayout()
        right.addLayout(_section("Library", LIBRARY))
        right.addSpacing(16)
        right.addLayout(_section("Anywhere", GENERAL))
        hint = QLabel("Click anywhere or press Esc to close", objectName="dim")
        right.addWidget(hint, 0, Qt.AlignRight)
        cols.addLayout(right)
        outer = QVBoxLayout(self)
        outer.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(panel)
        row.addStretch(1)
        outer.addLayout(row)
        outer.addStretch(1)

    def toggle(self):
        if self.isVisible():
            self.hide()
            return
        self.setGeometry(self.parentWidget().rect())
        self.show()
        self.raise_()
        self.setFocus()

    def paintEvent(self, event):
        QPainter(self).fillRect(self.rect(), QColor(0, 0, 0, 120))         # a dark veil over the window

    def mousePressEvent(self, event):
        self.hide()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Escape, Qt.Key_F1):
            self.hide()
        else:
            super().keyPressEvent(event)
