# reed

A calm PDF library and reader for Linux (Python · PySide6 · PyMuPDF).

- **Library** — your folders and PDFs as cards with thumbnails and reading progress.
  Drag PDFs onto a folder (or a path segment at the top) to move them; drop files
  from Dolphin to add them. Right-click for rename / move / trash.
- **Reader** — only the pages. Everything else hides behind the small button in the
  top-left corner (or `Ctrl+M`). Drag on text to select it; drag on empty space to
  scroll. Mouse back button returns to the library. Your place in each PDF is remembered.

Press **F1** in the app for all keyboard shortcuts.

## Run

```sh
./install.sh      # creates .venv if needed and adds reed to the app launcher
./run.sh [file.pdf]
```

## Where your files live

- Each reed folder is a real folder in `~/Documents/reed/`. Adding a PDF to a
  folder copies it there; the original stays where it was.
- Deleting a file, group, column or folder in reed moves its PDFs to the trash.
  reed never deletes anything outside `~/Documents/reed/`.
- Columns and groups are reed-only organization, stored with your folders in
  `~/.local/share/reed/library.json` (plus a `.bak` of the previous version).
- "Recently opened" is just a list of links; nothing is copied.
- PDFs or folders you add to `~/Documents/reed/` with a file manager show up in reed.
- Reading positions and settings: `~/.config/reed/reed.conf`.
