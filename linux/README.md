# reed for Linux

A calm library and reader for PDFs, e-books, comics and images on Linux (Python · PySide6 · PyMuPDF).

- **Library** — a night sky: each folder is a star, and clicking it brings out its files in boxes
  around it. Drag stars, boxes and files to arrange them; drop files from Dolphin on a star to add
  them. Right-click for the menus.
- **Reader** — only the pages. The controls drop down when you point at the top edge
  (or press `M`). Drag on text to select it; drag on empty space to
  scroll. Mouse back button returns to the library. Your place in each file is remembered.

Press **F1** in the app for all keyboard shortcuts.

There is an [Android app](../android) for tablets and phones too.

## Install

Made for Arch-based Linux (Arch, CachyOS, …): the installer gets PySide6 with `pacman`.

Download [reed-linux.tar.gz](https://github.com/OnlyKazom/reed/releases/latest/download/reed-linux.tar.gz) and unpack it
where you want to keep it (reed runs from that folder). Then, in it:

```sh
./install.sh      # creates .venv if needed and adds reed to the app launcher
./run.sh [file]
```

Working on the code again: see [DEVELOPING.md](DEVELOPING.md).

## What it opens

| Kind | Formats |
|---|---|
| Documents | PDF, XPS, OXPS |
| Presentations | PPTX, PPT, PPSX, PPS, ODP — converted to PDF by LibreOffice the first time you open one (a few seconds, `Esc` cancels), then cached |
| E-books | EPUB, MOBI, FB2 (laid out into pages; their reading position is remembered like any other) |
| Comics | CBZ (pages in natural order: 1, 2, 10) |
| Images | PNG, JPG, GIF, BMP, TIFF, SVG, WebP (WebP needs Pillow, which `install.sh` sets up) |

Presentations need LibreOffice (`sudo pacman -S libreoffice-fresh`); everything else works without it.

Not supported: CBR (RAR comics), DjVu, plain text/HTML, and Word/Excel documents.

## Where your files live

- Each reed folder is a real folder in `~/Documents/reed/`. Adding a file to a
  folder copies it there; the original stays where it was.
- Deleting a file, group, column or folder in reed moves its files to the trash.
  reed never deletes anything outside `~/Documents/reed/`.
- Columns and groups are reed-only organization, stored with your folders in
  `~/.local/share/reed/library.json` (plus a `.bak` of the previous version).
- "Recently opened" is just a list of links; nothing is copied.
- Files or folders you add to `~/Documents/reed/` with a file manager show up in reed.
- Reading positions and settings: `~/.config/reed/reed.conf`.
