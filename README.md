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

The library folder defaults to `~/Documents`; change it from the settings
button (sliders icon), which also has the window transparency slider.
