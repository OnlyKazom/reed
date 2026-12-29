# reed for Android

The Android / tablet port of reed — a calm library and reader for PDFs, e-books,
comics and images, with pressure-sensitive pen ink. One app for tablets and phones: it looks at the
screen and lays itself out to fit. Needs Android 8 or newer and a 64-bit ARM device (nearly all are).

## Install

1. On the tablet or phone, download **`reed.apk`** from the [latest release](https://github.com/OnlyKazom/reed-android/releases/latest).
2. Open it. Android asks to allow installing from that app ("unknown apps"): allow it once.
3. Open **reed** from the app drawer.

## What's in it

- **Library** — reed's own folders (colour + emoji), each with columns → groups → numbered files.
  Long-press and drag files, groups, columns and folders to rearrange. Recently opened on the right
  (along the bottom on phones). Search, rename, delete, import a whole folder, add files.
  "Open with reed" / "Share to reed" from other apps.
- **Reader** — clean screen: a tap on the page shows the controls (contents, find, share, zoom, night
  pages, black background, page scrubber), the ink palette on the right and the system's navigation bar (so its
  handle works for Circle to Search). Back closes one layer at a time.
  Reading position is remembered for every file.
- **Pen** — draws with pressure (smooth, tapered strokes), highlighter blends like a real marker,
  eraser. The pen's eraser end or side button always erases. While the pen is drawing, a resting palm is
  ignored. Two-finger tap = undo. No pen? Hold the sky in the library and switch on "Draw with a finger":
  one finger draws, two scroll. Long-press text → copy / highlight / find. Long-press anywhere else and
  draw a loop touching pen ink (or long-press right on it) to pick it up: drag it to move it, pinch and twist
  with two fingers (anywhere) to resize and turn it, or delete it.
- **Handwriting → text** (experimental) — the "T" in the ink palette. While it's on, what the pen writes turns
  into typed text, English or Arabic, as soon as the pen pauses (undo brings the handwriting back). Recognised on
  the tablet by Google's ML Kit; its two language models (~40 MB) download the first time. Hold the "T" to pick the
  typed text's font (Default, Handwriting, Amiri, IBM Plex, Cairo, Kufi — all English + Arabic). To remove the feature,
  see the note at the top of `app/src/main/java/app/reed/ink/Handwriting.kt`.
- **Formats** — PDF, XPS, EPUB, MOBI, FB2, CBZ, SVG, PNG/JPG/GIF/BMP/TIFF/WebP (same engine as desktop
  reed: MuPDF). PowerPoint isn't supported here (desktop reed uses LibreOffice for that).

## Where things are kept

Folders and their files live in `Documents/reed/` on the tablet; the library layout, ink, planner and a
backup of the settings are in `Documents/reed/.reed/` (your PDFs aren't modified). They stay when the app is
uninstalled, and a reinstalled reed takes them back once it's given access to all files.

## Build

See [DEVELOPING.md](DEVELOPING.md): getting the tools, building, testing, installing, and what to keep.
