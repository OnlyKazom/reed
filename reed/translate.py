"""Translating selected text with Google Translate (the free address many apps use: no key, no account),
and searching it on Google in the browser."""
import json
import re
from urllib.parse import quote_plus, urlencode

from PySide6.QtCore import QByteArray, QObject, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

TARGET = "ar"           # translate into this language (Google's code: "ar" Arabic, "en" English, "fr" French…)
MAX_CHARS = 5000        # Google takes about this much at once
URL = "https://translate.googleapis.com/translate_a/single?" + urlencode(
    [("client", "gtx"), ("sl", "auto"), ("tl", TARGET), ("hl", "en"), ("dj", "1"),
     ("dt", "t"),         # the translation
     ("dt", "bd"),        # a word's other meanings, by part of speech
     ("dt", "md")])       # a word's definitions (in its own language)


def clean(text: str) -> str:
    """Text as selected in a PDF, made into plain running text: words split at a line end joined again,
    line breaks and runs of spaces made single spaces."""
    text = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", text)
    return re.sub(r"\s+", " ", text).strip()


def parse(data: dict) -> dict:
    """Google's answer → {"translation", "src", "meanings": [(part of speech, [words])],
    "definitions": [(part of speech, [glosses])]}."""
    meanings = [(d.get("pos", ""), d.get("terms", [])[:5]) for d in data.get("dict", []) if d.get("terms")]
    translation = "".join(s.get("trans", "") for s in data.get("sentences", [])).strip()
    return {
        # for a single word, the dictionary's first meaning is the better one ("inflammation": التهاب, not اشتعال)
        "translation": meanings[0][1][0] if meanings else translation,
        "src": data.get("src", ""),
        "meanings": meanings,
        "definitions": [(d.get("pos", ""), [e["gloss"] for e in d.get("entry", []) if e.get("gloss")][:3])
                        for d in data.get("definitions", [])],
    }


class Translator(QObject):
    """Asks Google in the background; one question at a time (a new one drops the one still waiting)."""
    done = Signal(object)        # parse()'s dict
    failed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.net = QNetworkAccessManager(self)
        self._reply = None

    def translate(self, text: str):
        self.cancel()
        req = QNetworkRequest(QUrl(URL))
        req.setHeader(QNetworkRequest.ContentTypeHeader, "application/x-www-form-urlencoded;charset=utf-8")
        req.setTransferTimeout(10_000)
        body = urlencode({"q": text[:MAX_CHARS]}).encode()
        reply = self._reply = self.net.post(req, QByteArray(body))
        reply.finished.connect(lambda: self._finished(reply))

    def cancel(self):
        if self._reply is not None:
            reply, self._reply = self._reply, None
            reply.abort()
            reply.deleteLater()

    def _finished(self, reply):
        if reply is not self._reply:
            return                                  # cancelled
        self._reply = None
        reply.deleteLater()
        if reply.error() != QNetworkReply.NoError:
            self.failed.emit("Couldn't reach Google Translate. Is the internet on?")
            return
        try:
            self.done.emit(parse(json.loads(bytes(reply.readAll()).decode())))
        except (ValueError, KeyError, TypeError, AttributeError):
            self.failed.emit("Google Translate sent something reed doesn't understand.")


def open_url(url: str):
    QDesktopServices.openUrl(QUrl(url))


def search(text: str):
    """Search the text on Google in the browser."""
    open_url("https://www.google.com/search?q=" + quote_plus(text[:300]))
