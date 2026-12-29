# reed for Android (one app for tablets and phones) — map for Claude

Kotlin · Jetpack Compose · MuPDF `fitz` 1.28.5 (arm64). Package `app.reed`. The desktop app is `../linux`
(same repository, own `CLAUDE.md`, which has the full Linux ↔ tablet file table). Human setup notes: `DEVELOPING.md`.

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
  adb shell cmd package compile -m speed -f app.reed   # else it runs uncompiled (twice the hitches) until some night
  cp app/build/outputs/apk/release/app-release.apk reed.apk
  ```
- **Never** `./gradlew connectedAndroidTest` (uninstalls the app = wipes its settings). On-device checks: a
  throwaway probe package (`adb shell am instrument -w <pkg>/.Probe`), then `adb uninstall` it.
- Screenshots in tests: `./gradlew recordRoborazziDebug` → `app/build/test-shots` (plain test runs leave old images).
  Compose `captureToImage()` times out in Robolectric: draw the decorView into a Bitmap.

## Where things are (`app/src/main/java/app/reed/`)

| File | What it does |
|---|---|
| `MainActivity.kt` | Start-up, `App()` switches library ↔ reader; the night sky behind everything, the drag ghost |
| `data/AppData.kt` | Everything screens share: library, recents, reading positions, settings (prefs), thumbnails, importing, `state.json` backup |
| `data/LibraryStore.kt` | Library model (folders → columns → groups → files) as Compose snapshot state, `safeFileName`, `importLayout` |
| `data/Formats.kt`, `data/Planner.kt` | File types; planner data (no UI any more, still synced) |
| `ui/LibraryScreen.kt` | Library screen: `Lib` (shared state + every hold menu), all its dialogs (colour, icon, sync…), sync star, search, Recently opened edge, help |
| `ui/StarMap.kt` | The star map (= desktop `starmap.py`): painting stars/lines/open-close animation, pinch, pan, star drag, taps, long-press menus, drops onto stars |
| `ui/MapState.kt` | Map state + geometry: star/box places (prefs `map_star_<id>`, `map_box_<col>`, `map_view`, `map_open`, `map_icon_<id>`; view and open stars stay this tablet's, star/box places and icons sync — stamped `map_t_<star|box|icon>_<id>`, newest wins, `Sync.kt` `mapPlaces`/`writeMap` → `AppData.placesRevision` → `reloadPlaces()`), nothing overlaps (`clearSpot`, `makeRoom`), open/close animation (`GROW/TRACE/FILL`) |
| `ui/Boxes.kt` | A star's column boxes (rows appear a few per frame while the star flies open: `rowsReady`): name, groups, file rows (tap right end = check mark), drop targets (`boxTarget`) |
| `ui/Space.kt`, `ui/StarIcons.kt` | Night sky, `sparkle()`, `Modifier.nightBox()` (boxes, menus, dialogs); star icons (generated from desktop `staricons.py`) |
| `ui/ReaderScreen.kt` | Reader: tap-to-toggle toolbar, ink palette, contents, search bar, selection copy bar, share |
| `reader/PageView.kt` | The page view (classic Android View; up-and-down positions are Doubles: a Float is 2–8 px off deep in a zoomed Harrison; pictures made for the current zoom are copied pixel for pixel): layout, zoom, flip, rendering, touch input, selection, lasso, search (sections marked `// ====`) |
| `reader/Translate.kt` | Selected text → Arabic (= desktop `translate.py`): Google's free `gtx` address when online (translation + a word's meanings + definitions), else ML Kit on the device (English → Arabic, translation only; model ~30 MB fetched on Wi-Fi by `prepareOffline()` when a book opens). `engine` = what the reader calls (tests swap it). The box: `TranslationCard` in `ReaderScreen.kt`, opened from the selection bar's Translate button; a full-screen catcher closes it on any tap (which does nothing else), back too |
| `reader/TextIndex.kt` | Hit-testing + selection over a page's characters |
| `pdf/DocEngine.kt` | All MuPDF work on its own thread (page pictures are made HARDWARE bitmaps there, so showing one doesn't hold up a frame), memory recycling for huge books |
| `ink/Ink.kt`, `ink/Handwriting.kt`, `ink/NoteFonts.kt` | Pen strokes / highlights / typed text notes; experimental handwriting → text (removal steps in its header); fonts |
| `sync/Sync.kt` | Login, finding the home server (scans the /24 on port 47121), auto sync |
| `ui/Theme.kt` | Colours, text styles, field colours |
| `ui/Sketch.kt` | Reader panels (`readerPanel`): dark glass (`Space.box` wash + bright rim), no blur — the user dropped the blur on 2026-12-10 (the GPU one shimmered while scrolling, a CPU one lagged). Don't bring a blur back |
| `ui/Outline.kt` | reed's own `Text` (use it, not material3's): black-outlined in the reader, plain white where `LocalOutlined` is false (library, menus, dialogs) |
| `ui/Components.kt` | Shared pieces: `ReedAlert` (never Material AlertDialog), `ReedMenu` (never raw DropdownMenu), `ReedField`, `IconBtn`, `CheckMark`, `once()` |
| `ui/Drag.kt`, `ui/Icons.kt` | Long-press drag in the library; line icons |
| `ui/RecentMotion.kt` | Phone only (user's wish; the tablet's panel just slides in): Recently opened coming out of its arrow: the panel unfolding from a line of light (no sparks: the user had them removed), the files flying out, and all of it going back. Off with the "animations" setting. Read only while placing/drawing: keep it so |
| `ui/DragOut.kt` | Dragging a file into another app: once a held file moves, Android's own drag takes it over (`DragController.tryOut`), and reed follows it through `dragOutTarget` while it's over reed. Groups, and tests (Robolectric can't start a system drag), keep the library's own drag |

## Rules that bite

- Phones: `narrowScreen()` (Components.kt, width < 600 dp) switches the few things too wide for a phone to a
  stacked layout (reader toolbar in two rows, find bar along the bottom, safe-home card, colour/help dialogs).
  `phoneScreen()` (short side < 600 dp, so a phone held sideways too) gives Recently opened as a strip of covers along the
  bottom (`RecentStrip`) and hides the pen palette unless the toolbar's pen button is on (pref `pen_tools`).
  The tablet (≥ 711 dp either way) never takes those paths — keep phone-only changes behind it.
- "Draw with a finger" (pref `finger_draws`, off; in the sky's hold menu, for devices without a pen) → `PageView.fingerDraws`:
  one finger draws with the chosen tool, two scroll / zoom, a quick tap is a tap. On a phone only while the pen palette is out.
- Always left to right: devices in Arabic (the Xiaomi Pad 6 is) would otherwise mirror the app. `ReedTheme` forces
  `LayoutDirection.Ltr`, and `ReedMenu`/`ReedAlert` do it again inside (menus and dialogs are their own windows, which
  take the device's direction). A new Popup/Dialog must do the same. Test: `ArabicLayoutTest`.
- Library model must stay snapshot state (`mutableStateListOf` / `mutableStateOf`), or Compose skips redraws.
- Files in `app.reed.ui` must not import `androidx.compose.material3.Text`.
- Library UI tests: put stars where you want them with `Sky.place` and find them on screen with `Sky.screen`
  (in `LibraryUiTest.kt`); pref `map_open` = boxes already out at start. Long-press = `down`, `advanceEventTime(1200)`, `up`.
- MuPDF `Rect(Quad)` is broken: compute rects from quad corners.
- Pinned versions (AGP 8.13.2, Compose BOM 2026.06.01, core-ktx 1.18.0): don't bump without checking aar-metadata.
- Never `grep reed` the package list (matches other apps); the package is `app.reed`.
- Release builds on the Honor don't show `Log` output: append timings to `/sdcard/Android/data/app.reed/files/<file>`.
- Tablet's data: `/sdcard/Documents/reed/<folder>/` (books), `/sdcard/Documents/reed/.reed/` (library.json, ink, inbox,
  state.json, trash). Force-stop `app.reed` before editing it over adb.

## Measuring speed on the tablet
- Use a copy with another `applicationId` (e.g. `app.reed.bench`, built in a temp clone) so the user's library, positions and sync stay
  untouched; `adb shell dumpsys gfxinfo <id>` after `input swipe`s. Compile both versions (`cmd package compile`) before comparing.
- The Honor keeps reed at 60 Hz whatever the app asks for (`preferredDisplayModeId` is ignored) while Settings > Display > Refresh rate is "Dynamic".
- Davidson takes ~1.4 s to open: MuPDF reads its whole page list first; keeping page sizes on disk didn't help.
