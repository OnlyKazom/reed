# reed for Android

The Android / tablet port of reed — a calm library and reader for PDFs, e-books,
comics and images, with pressure-sensitive pen ink. Built tablet-first (Honor Pad 10),
works on phones too.

## Install

1. Copy **`reed.apk`** (in this folder) to the tablet — USB, Telegram to yourself, Drive, …
2. Open it on the tablet. Android asks to allow installing from that app ("unknown apps"): allow it once.
3. Open **reed** from the app drawer.

## What's in it

- **Library** — reed's own folders (colour + emoji), each with columns → groups → numbered files.
  Long-press and drag files, groups, columns and folders to rearrange. Recently opened on the right
  (a pop-up panel on phones). Search, rename, delete, import a whole folder, add files.
  "Open with reed" / "Share to reed" from other apps.
- **Reader** — clean screen: a tap on the page shows the controls (contents, find, share, zoom, night
  pages, black background, page scrubber), the ink palette on the right and the system's navigation bar (so its
  handle works for Circle to Search). Back closes one layer at a time.
  Reading position is remembered for every file.
- **Pen** — draws with pressure (smooth, tapered strokes), highlighter blends like a real marker,
  eraser. The pen's eraser end or side button always erases. While the pen is drawing, a resting palm is
  ignored. Two-finger tap = undo. Long-press text → copy / highlight / find. Long-press anywhere else and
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

Folders and their files live in the app's storage (`Android/data/app.reed/files/library`). Ink is
kept by reed alongside (your PDFs aren't modified). Uninstalling the app removes them.

## Build

```sh
./gradlew assembleRelease          # → app/build/outputs/apk/release/app-release.apk
./gradlew testDebugUnitTest        # unit + screenshot tests on the PC (Robolectric)
```

Needs JDK 17+ and the Android SDK (platform 36). The PC tests use a desktop build of MuPDF's Java
bindings in `testlibs/` (built from the MuPDF 1.28.5 sources with `make java`).
