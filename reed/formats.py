"""Which file types reed can open, and small helpers shared by the library and the reader.

No Qt in here: the render worker process imports this too.
"""
import os
from importlib.util import find_spec

DOCUMENTS = (".pdf", ".xps", ".oxps")
BOOKS = (".epub", ".mobi", ".fb2")        # reflowable: laid out into pages when opened
COMICS = (".cbz",)
IMAGES = (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".svg")
if find_spec("PIL") is not None:          # MuPDF can't read WebP; Pillow converts it on the fly
    IMAGES += (".webp",)

EXTENSIONS = DOCUMENTS + BOOKS + COMICS + IMAGES

# MIME types for the desktop entry ("Open with reed" in the file manager)
MIME_TYPES = [
    "application/pdf", "application/epub+zip", "application/x-mobipocket-ebook", "application/x-fictionbook+xml",
    "application/x-fb2+zip", "application/vnd.comicbook+zip", "application/x-cbz", "application/oxps",
    "application/vnd.ms-xpsdocument", "image/svg+xml", "image/png", "image/jpeg", "image/gif", "image/bmp",
    "image/tiff", "image/webp",
]


def extension(path: str) -> str:
    return os.path.splitext(path)[1].lower()


def is_supported(path: str) -> bool:
    return extension(path) in EXTENSIONS


def is_image(path: str) -> bool:
    return extension(path) in IMAGES


def display_name(path: str) -> str:
    """File name without its extension (only if it's one we open, so "v1.2 notes" stays intact)."""
    name = os.path.basename(path)
    return os.path.splitext(name)[0] if is_supported(name) else name


def default_fit(path: str) -> str:
    """How a file is fitted when first opened: images and comics show a whole page, the rest fit the width."""
    ext = extension(path)
    return "page" if ext in IMAGES or ext in COMICS else "width"


def dialog_filter() -> str:
    patterns = " ".join(f"*{e}" for e in EXTENSIONS)
    return f"Documents, books and images ({patterns});;All files (*)"
