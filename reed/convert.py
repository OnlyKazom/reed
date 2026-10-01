"""Presentations (PowerPoint, OpenDocument) → PDF, using LibreOffice in the background.

reed reads the converted PDF like any other, but everything the user sees (title,
reading position, recents) stays attached to the original file. Conversions are
cached by path + modification time + size, so opening a deck again is instant.

A conversion runs as a separate process (in its own process group, so cancelling
really stops LibreOffice), polled from the Qt event loop: the window never waits.
"""
import hashlib
import os
import shutil
import signal
import subprocess
import tempfile
import time

from PySide6.QtCore import QObject, QStandardPaths, QTimer, Signal

TIMEOUT = 300                       # seconds before a conversion is given up on
MAX_CACHE_BYTES = 1_000_000_000     # converted PDFs kept on disk (oldest are deleted first)
INSTALL_HINT = "Opening presentations needs LibreOffice, which isn't installed.\n\nInstall it with:\n    sudo pacman -S libreoffice-fresh"


def soffice():
    return shutil.which("soffice") or shutil.which("libreoffice")


def available() -> bool:
    return soffice() is not None


ZIP_MAGIC = b"PK\x03\x04"                       # .pptx / .ppsx / .odp
OLE_MAGIC = bytes.fromhex("d0cf11e0a1b11ae1")    # .ppt / .pps (and password-protected .pptx)


def looks_like_presentation(path: str) -> bool:
    """LibreOffice will "convert" almost anything (random bytes become a page of junk text),
    so only hand it files that really are one of the presentation containers."""
    try:
        with open(path, "rb") as f:
            head = f.read(8)
    except OSError:
        return False
    return head.startswith(ZIP_MAGIC) or head.startswith(OLE_MAGIC)


def _base() -> str:
    return os.path.join(QStandardPaths.writableLocation(QStandardPaths.GenericCacheLocation), "reed")


def cache_dir() -> str:
    path = os.path.join(_base(), "converted")
    os.makedirs(path, exist_ok=True)
    return path


def _target(path: str):
    try:
        st = os.stat(path)
    except OSError:
        return None
    key = f"{os.path.abspath(path)}|{st.st_mtime_ns}|{st.st_size}".encode()
    return os.path.join(cache_dir(), hashlib.sha1(key).hexdigest() + ".pdf")


def cached(path: str):
    """The converted PDF for this file if it has been converted (and the file hasn't changed since)."""
    target = _target(path)
    return target if target and os.path.exists(target) else None


def prune(keep: str = None):
    files = []
    for e in os.scandir(cache_dir()):
        if e.is_file() and e.name.endswith(".pdf"):
            st = e.stat()
            files.append((st.st_mtime, st.st_size, e.path))
    total = sum(f[1] for f in files)
    for _, size, path in sorted(files):
        if total <= MAX_CACHE_BYTES:
            break
        if path != keep:
            try:
                os.remove(path)
                total -= size
            except OSError:
                pass


def _remove_stale_work_dirs():
    cutoff = time.time() - 3600
    for e in os.scandir(cache_dir()):
        if e.is_dir() and e.name.startswith("work-") and e.stat().st_mtime < cutoff:
            shutil.rmtree(e.path, ignore_errors=True)


class Conversion(QObject):
    """One conversion. finished(ok, result): result is the PDF path, or an error message."""
    finished = Signal(bool, str)

    def __init__(self, path: str, parent=None):
        super().__init__(parent)
        self.path = path
        self._proc = self._work = self._err = None
        self._target = None
        self._deadline = 0.0
        self._timer = QTimer(self, interval=100)
        self._timer.timeout.connect(self._poll)

    def start(self):
        exe, target = soffice(), _target(self.path)
        if exe is None:
            return QTimer.singleShot(0, lambda: self.finished.emit(False, INSTALL_HINT))
        if target is None:
            return QTimer.singleShot(0, lambda: self.finished.emit(False, "That file can't be read."))
        if not looks_like_presentation(self.path):
            return QTimer.singleShot(0, lambda: self.finished.emit(
                False, "This doesn't look like a valid presentation file.\nIt may be damaged or only partly downloaded."))
        try:
            _remove_stale_work_dirs()
            self._work = tempfile.mkdtemp(prefix="work-", dir=cache_dir())
            # a plain name avoids trouble with spaces / non-Latin characters in the original
            link = os.path.join(self._work, "deck" + os.path.splitext(self.path)[1].lower())
            try:
                os.symlink(os.path.abspath(self.path), link)
            except OSError:
                shutil.copy2(self.path, link)
            profile = os.path.join(_base(), "lo-profile")      # our own profile: works even if LibreOffice is open
            self._err = open(os.path.join(self._work, "stderr.txt"), "w+")
            self._proc = subprocess.Popen(
                [exe, "--headless", "--norestore", "--nologo", "--nodefault", f"-env:UserInstallation=file://{profile}",
                 "--convert-to", "pdf:impress_pdf_Export", "--outdir", self._work, link],
                stdout=subprocess.DEVNULL, stderr=self._err, start_new_session=True)
        except OSError as exc:
            message = f"Couldn't start LibreOffice:\n{exc}"      # (exc itself is gone after this block)
            self._cleanup()
            return QTimer.singleShot(0, lambda: self.finished.emit(False, message))
        self._target = target
        self._deadline = time.monotonic() + TIMEOUT
        self._timer.start()

    def _kill(self):
        if self._proc is not None and self._proc.poll() is None:
            try:
                os.killpg(self._proc.pid, signal.SIGKILL)       # LibreOffice spawns helpers; stop them all
            except (ProcessLookupError, PermissionError):
                self._proc.kill()
            self._proc.wait()

    def _cleanup(self):
        self._timer.stop()
        if self._err is not None:
            self._err.close()
        if self._work:
            shutil.rmtree(self._work, ignore_errors=True)
        self._proc = self._err = self._work = None

    def cancel(self):
        """Stop quietly: no signal is emitted."""
        self._kill()
        self._cleanup()

    def _poll(self):
        if self._proc.poll() is None:
            if time.monotonic() > self._deadline:
                self._kill()
                self._cleanup()
                self.finished.emit(False, "LibreOffice took too long to convert this file.")
            return
        out = os.path.join(self._work, "deck.pdf")
        ok = self._proc.returncode == 0 and os.path.exists(out) and os.path.getsize(out) > 0
        if ok:
            os.replace(out, self._target)
            prune(keep=self._target)
        self._cleanup()
        if ok:
            self.finished.emit(True, self._target)
        else:
            self.finished.emit(False, "LibreOffice couldn't convert this file.\nIt may be damaged or password-protected.")
