"""Distraction-free reader: just the pages."""
import hashlib
import os

import pymupdf
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QInputDialog, QLineEdit, QWidget

from reed.pdfcanvas import PdfCanvas


def doc_key(path: str) -> str:
    return hashlib.sha1(os.path.abspath(path).encode()).hexdigest()[:16]


class ReaderView(QWidget):
    backRequested = Signal()

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.path = None
        self.canvas = PdfCanvas(self)

    def resizeEvent(self, event):
        self.canvas.setGeometry(self.rect())

    def open(self, path: str) -> bool:
        try:
            doc = pymupdf.open(path)
        except Exception as exc:
            raise OSError(f"Couldn't open {os.path.basename(path)}:\n{exc}")
        while doc.needs_pass:
            pw, ok = QInputDialog.getText(self, "Password required",
                                          f"“{os.path.basename(path)}” is protected.\nPassword:",
                                          QLineEdit.Password)
            if not ok:
                doc.close()
                return False
            doc.authenticate(pw)
        self.save_state()
        self.path = path
        self.canvas.open(doc)
        self._restore_state()
        self.canvas.setFocus()
        return True

    def close_document(self):
        self.save_state()
        self.canvas.close()
        self.path = None

    def save_state(self):
        if not self.path or not self.canvas.page_count:
            return
        page, frac = self.canvas.position()
        key = f"docs/{doc_key(self.path)}"
        self.settings.setValue(f"{key}/page", page)
        self.settings.setValue(f"{key}/frac", frac)
        self.settings.setValue(f"{key}/pages", self.canvas.page_count)
        self.settings.setValue(f"{key}/zoom", self.canvas.zoom)
        self.settings.setValue(f"{key}/fit", self.canvas.fit_mode or "")

    def _restore_state(self):
        key = f"docs/{doc_key(self.path)}"
        fit = self.settings.value(f"{key}/fit", "width")
        if fit:
            self.canvas.set_fit(fit)
        else:
            self.canvas.set_zoom(float(self.settings.value(f"{key}/zoom", 1.0)))
        self.canvas.set_position(int(self.settings.value(f"{key}/page", 0)),
                                 float(self.settings.value(f"{key}/frac", 0.0)))


def reading_progress(settings, path: str):
    key = f"docs/{doc_key(path)}"
    pages = int(settings.value(f"{key}/pages", 0) or 0)
    if pages <= 0:
        return None
    page = int(settings.value(f"{key}/page", 0)) + float(settings.value(f"{key}/frac", 0.0))
    return max((page + 1) / pages, 0.02) if pages > 1 else 1.0
