# reed for Android (tablet app) — map for Claude

Kotlin · Jetpack Compose · MuPDF `fitz` 1.28.5 (arm64). Package `app.reed`. The desktop app is `../reed`
(its own git repo and `CLAUDE.md`, which has the full Linux ↔ tablet file table). Human setup notes: `DEVELOPING.md`.

## Workflow

- Usually a port of something the user already approved on Linux: bring over what fits touch
  (hover → press, right-click → long-press), skip desktop-only things (drag-resizing, hover toolbar).
- Test, then commit each working step on its own.
- Tests: `./test.sh` (all, a few minutes, prints "N tests, N failed") or `./test.sh PageViewTest InkTest`.
  Report the count it prints, exactly.
- Build + install on the tablet (keeps its data), then copy the APK for the user:
  ```sh
  export JAVA_HOME=~/.local/opt/jdk-21
  ./gradlew assembleRelease -q
  adb install -r app/build/outputs/apk/release/app-release.apk
  cp app/build/outputs/apk/release/app-release.apk reed.apk
  ```
- **Never** `./gradlew connectedAndroidTest` (uninstalls the app = wipes its settings). On-device checks: a
  throwaway probe package (`adb shell am instrument -w <pkg>/.Probe`), then `adb uninstall` it.
- Screenshots in tests: `./gradlew recordRoborazziDebug` → `app/build/test-shots` (plain test runs leave old images).
  Compose `captureToImage()` times out in Robolectric: draw the decorView into a Bitmap.

## Where things are (`app/src/main/java/app/reed/`)

| File | What it does |
|---|---|
| `MainActivity.kt` | Start-up, holding the first frame until glass is ready, `App()` switches library ↔ reader |
| `data/AppData.kt` | Everything screens share: library, recents, reading positions, settings (prefs), background picture, thumbnails, importing, `state.json` backup |
| `data/LibraryStore.kt` | Library model (folders → columns → groups → files) as Compose snapshot state, `safeFileName`, `importLayout` |
| `data/Formats.kt`, `data/Planner.kt` | File types; planner data (no UI any more, still synced) |
| `ui/LibraryScreen.kt` | Library: header, sync button + dialog, home folder cards, board inside a folder, search, recents, help (sections marked `// ====`) |
| `ui/ReaderScreen.kt` | Reader: tap-to-toggle toolbar, ink palette, contents, search bar, selection copy bar, share |
| `reader/PageView.kt` | The page view (classic Android View): layout, zoom, flip, rendering, touch input, selection, lasso, search (sections marked `// ====`) |
| `reader/TextIndex.kt` | Hit-testing + selection over a page's characters |
| `pdf/DocEngine.kt` | All MuPDF work on its own thread, memory recycling for huge books |
| `ink/Ink.kt`, `ink/Handwriting.kt`, `ink/NoteFonts.kt` | Pen strokes / highlights / typed text notes; experimental handwriting → text (removal steps in its header); fonts |
| `sync/Sync.kt` | Login, finding the home server (scans the /24 on port 47121), auto sync |
| `ui/Theme.kt` | Colours (`Reed.ink/paper/sheet/wash`), panel opacity |
| `ui/Sketch.kt` | Hand-drawn outlines `Modifier.sketch()`, screentone `tone()`, `Glass` blur |
| `ui/Outline.kt` | White text with black outline: reed's own `Text` (use it, not material3's), `Modifier.outline()` |
| `ui/Components.kt` | Shared pieces: `ReedAlert` (never Material AlertDialog), `ReedMenu` (never raw DropdownMenu), `ReedField`, `IconBtn`, `FolderArt`, `CheckMark`, `once()` |
| `ui/Drag.kt`, `ui/Icons.kt` | Long-press drag in the library; line icons |

## Rules that bite

- Library model must stay snapshot state (`mutableStateListOf` / `mutableStateOf`), or Compose skips redraws.
- Files in `app.reed.ui` must not import `androidx.compose.material3.Text`.
- MuPDF `Rect(Quad)` is broken: compute rects from quad corners.
- Pinned versions (AGP 8.13.2, Compose BOM 2026.06.01, core-ktx 1.18.0): don't bump without checking aar-metadata.
- Never `grep reed` the package list (matches other apps); the package is `app.reed`.
- Release builds on the Honor don't show `Log` output: append timings to `/sdcard/Android/data/app.reed/files/<file>`.
- Tablet's data: `/sdcard/Documents/reed/<folder>/` (books), `/sdcard/Documents/reed/.reed/` (library.json, ink, inbox,
  state.json, trash). Force-stop `app.reed` before editing it over adb.
