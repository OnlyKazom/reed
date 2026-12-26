# reed (Linux desktop app) — map for Claude

Python 3.14 · PySide6 (the system Arch package, through `.venv --system-site-packages`) · PyMuPDF.
The tablet app is `../reed-android` (its own git repo, own `CLAUDE.md`). Human setup notes: `DEVELOPING.md`.

## Workflow

- Change this app first; port to the tablet only when the user says they like it.
- Test, then commit each working step on its own (small commits, plain-language messages).
- Tests: `./test.sh` (all, ~1 min) or `./test.sh reader board` (only those files). Never `unittest discover`
  or several test files in one process: test books leak into the real `~/Documents/reed`.
- Run the app: `./run.sh`. Never kill a running `python -m reed`: that's the user's own window. They restart it
  themselves to see changes.
- Anything that opens the window off-screen must sandbox `XDG_CONFIG_HOME/DATA/CACHE/RUNTIME_DIR` **and** write a
  `user-dirs.dirs` with its own `XDG_DOCUMENTS_DIR` (copy the top of `tests/test_reader.py`), plus an
  `if __name__ == "__main__":` guard (the render worker uses multiprocessing "spawn").

## Where things are

| File | What it does | Tablet counterpart |
|---|---|---|
| `reed/app.py` | `MainWindow`: switches library ↔ reader, `BusyPill` | `MainActivity.kt` |
| `reed/space.py` | `Sky`: the window background, dark `theme.SPACE` with stars; `sparkle()` = the 4-ray star shape (map stars, sync star). Drift (`DRIFT`) is OFF: repainting the widgets over the stars 20×/s made reed lag in a big window — only bring it back where the stars under boxes can be skipped, and measure first | `ui/Space.kt` (sky, `sparkle`, `nightBox`) |
| `reed/library.py` | Library screen (`LibraryView`): no header; the map (or search results) fills it, with floating on top: window buttons (`WindowButton`: minimise, full screen, close — top right) with the sync star just left of them, search field (only while searching: Ctrl+F or /), `RecentEdge` arrow on the right edge → `RecentPanel` slides in on hover, click pins it (`recent_pinned`, sets `map.right_inset`). Settings menu lives in the map's empty-space right-click menu. Folder actions (add files, import, delete); `open_folder` = open + centre that star | `ui/LibraryScreen.kt` |
| `reed/starmap.py` | `StarMap`: home screen = centre point + a star per folder (colour glow, name), curved lines; drag stars / pan / wheel zoom, places in QSettings `map/stars/<id>` + `map/view` (view and `map/open` stay this PC's; star/box places and icons sync, each stamped `map/when/<star|box|icon>/<id>`, newest wins — `syncengine.merge_map`, `syncpc.map_places`, `reload_places()` after a sync); right-click menus (Add star, Add column, Rename, Colour…); files dropped on a star land in it. Painted in screen px (no painter scaling) so `outline.text` stays cached. Open stars (`opened`, `map/open`) show their boxes (`board.FolderBoxes`): box places = `offsets` from the star (`map/boxes/<col id>`). Boxes are real widgets made at the map's zoom (`FolderBoxes.scale`; every box widget has `fit()` and paints through `board._scaled`, in its own 100 % sizes) when `live()` (fully open, not animating, scale == zoom); while zooming, animating or being dragged about (`_set_moving`), widgets wait at `PARK` and the map paints `pictures` of them; `_rescale` remakes them 180 ms after zooming stops. Holding a drag near the edge pans (`edge_pan`). Nothing overlaps ("keeping things apart": `_clear_spot` = what you dropped/opened finds the nearest free spot, `_make_room` = a box that grew pushes others aside; GAP). Opening never moves the view. Open/close animation: line grows (GROW), traces the box outline (TRACE), contents fade in (FILL). Star = 4-ray sparkle with an optional icon disc (`map/icons/<id>`, synced) | `ui/StarMap.kt` (drawing, gestures), `ui/MapState.kt` (places, no-overlap, open/close animation) |
| `reed/board.py` | A star's boxes: `FolderBoxes` (one per open star: menus, renames, deletes, drop targets) → `ColumnWidget` box (compact: `FONT_SCALE`, `ROW_H`; width `box_width/<id>`; name header = drag handle) → groups → numbered files, check marks, progress bars, all drag & drop (`InAppDrag`, `InAppDrag.current`) | `ui/Boxes.kt` (column boxes), `ui/Drag.kt` |
| `reed/store.py` | Library data: `library.json`, folders own their files in `~/Documents/reed/<folder>/`, trash, `sync()` adopts hand-added files | `data/LibraryStore.kt` |
| `reed/reader.py` | Reader screen: toolbar that drops from the top edge, contents tree, find bar, shortcuts, reading position | `ui/ReaderScreen.kt` |
| `reed/pdfcanvas.py` | The page view (page places are worked out when asked for: `PageRects`; pictures made for the current zoom are copied pixel for pixel: `frames.draw_exact`): layout, zoom, ←/→ flip, rendering, text selection + grips, search, mouse/keyboard (sections marked `# ----`) | `reader/PageView.kt`, `reader/TextIndex.kt` |
| `reed/translate.py` | Selected text → Google Translate's free `gtx` address (no key; POST, `TARGET` language, translation + a word's meanings + definitions), `clean()` PDF line breaks, `search()` opens a Google search. The box itself is `reader.translate_panel` (T, S, right-click on the selection → `pdfcanvas.selectionMenuRequested`; `_ClickAway` closes it on any click / mouse back / Esc / scroll) | `reader/Translate.kt` (+ ML Kit offline), box in `ui/ReaderScreen.kt` |
| `reed/renderworker.py` / `renderclient.py` | All MuPDF work in a separate process (the window never imports pymupdf); a thread in the client reads its answers and makes the pictures (`msg["image"]`) | `pdf/DocEngine.kt` |
| `reed/thumbs.py` | First-page thumbnails (own worker process), cached in `~/.cache/reed/thumbs` | in `data/AppData.kt` |
| `reed/formats.py` | Which file types open (single source of truth) | `data/Formats.kt` |
| `reed/convert.py` | PowerPoint/ODP → PDF via headless LibreOffice (desktop only) | — |
| `reed/theme.py` | Colours (SPACE, NIGHT, PAPER/SHEET/INK, `accent`), global stylesheet (QSS; the `night` rules at its end), screentone `tone()`, `panel_opacity` (reader paper) | `ui/Theme.kt` |
| `reed/frames.py` | Night look: `paint_box` (dark glass + thin white edge: boxes, recents list, menus), `NightFrame` (F1 sheet, busy pill), `Menu`. Reader look: hand-drawn paper `Frame`, `glass_rim`, `blurred` | `ui/Sketch.kt`, `ui/Components.kt` |
| `reed/outline.py` | White text drawn for reed's own widgets (`text()`, `Style`, `Field`, `Items`); `is_night(w)`: night widgets (now the library, reader, menus, dialogs — everything) get plain white text, night fields and menu hovers. The black-outline path is only for non-night widgets (none left on Linux; the tablet keeps outlines in the reader) | `ui/Outline.kt` |
| `reed/icons.py` | Inline-SVG line icons, plain white (no black edge) | `ui/Icons.kt` |
| `reed/staricons.py` | The star icons: simple white line drawings (`ICONS`, drawn for reed), `paint()`, the `IconPicker` grid | `ui/StarIcons.kt` (generated from `ICONS`), picker in `ui/LibraryScreen.kt` |
| `reed/folderstyle.py` | Drawing a folder icon (search results only now) | in `ui/LibraryScreen.kt` |
| `reed/gamepad.py` | Game controller (Xbox-style pad, the user's GameSir G7), only while reed is active: reads the pad with python-evdev (`QSocketNotifier`, hot-plug via a watcher on `/dev/input`) and drives a **virtual mouse + keys** through `/dev/uinput` (allowed by Steam's udev rules) so menus, dialogs, hover and drags all just work. Left stick = pointer, A/X = left/right button, B = Esc, d-pad = arrows (A picks in a menu after the d-pad), LB/RB = PgUp/PgDn, right stick = `pdfcanvas.nudge` / `StarMap.pan_by` / wheel, triggers = `zoom_by`, Y = keyboard, Start = full screen, View = F1. `start()` is off under `QT_QPA_PLATFORM=offscreen`; tests feed `handle()` made-up events with a fake output | — |
| `reed/screenkeys.py` | `ScreenKeys`: the controller's on-screen keyboard (night box at the bottom); types into the focused field with Qt key events (not uinput, so any layout) | — |
| `reed/anim.py`, `transition.py`, `tooltip.py`, `help.py` | Animation helpers (`smooth()` lets animations run at the screen's own rate through a private part of Qt, 60 a second if it's missing; `FrameTimer`), library↔reader zoom-crossfade, hover labels, F1 shortcut sheet | — |
| `reed/syncd.py` | Sync **server** (plain Python, runs on the home-server phone). Update: `./make-server.sh`, user uploads `reed-server.zip` in Homedroid | (server for both) |
| `reed/syncengine.py` | 3-way merge of two libraries, `safe_name` for Android-illegal characters; `merge_map` (map places + icons, newest wins) | (runs on the server) |
| `reed/syncclient.py`, `syncpc.py`, `syncbridge.py` | PC's sync client, reading/applying the library on disk, `SyncManager` + `SyncButton` = the sync star (click syncs, hold / right-click opens the Sync window, turns while syncing, red on error) | `sync/Sync.kt` |

Tablet-only (no desktop version): pen ink + highlights + lasso (`ink/`), handwriting → text (experimental), share button.
Desktop-only: PowerPoint, hover toolbar + window buttons (reader toolbar and library corner), column drag-widths, in-app drag.

## Rules that bite

- Frame/glass-styled widgets get their look through `objectName` rules in `theme.stylesheet()`, not inline `setStyleSheet`.
- Everything is **night** (plain white text, no outlines): the library, the reader (its glass bars are tinted dark,
  `reader.GLASS_TINT`, so white reads over white pages) and menus/dialogs/F1 sheet — mark a container with
  `setProperty("night", True)` (before its children are made) and its buttons/scrollbars/fields follow; dialogs are night
  automatically. In night QSS rules use the `background:` shorthand to drop the paper tone (`background-image: none`
  doesn't work in Qt stylesheets). The tablet keeps outlines in its reader (user's wish).
- Never put a `background` in a QMenu QSS rule (Qt then bypasses `outline.Style` and the outline disappears).
- Never rebuild board widgets while a drag from them is running; store changes wait until the drag ends.
- Box widgets are never hidden while their star is open: they're parked at `starmap.PARK` (hiding one ends a drag from it).
- StarMap `refresh()` saves `map/open`: read saved settings before calling it in `__init__`.
- Never hard-code a font family (system font is IBM Plex Sans Arabic).
- Synthetic wheel events must go to the scroll area's viewport; double-click tests need `QMouseEvent.setTimestamp`.
- A harmless "already deleted" RuntimeError prints at the end of every test run.

## User's data (not in this folder)

Books `~/Documents/reed/`, layout `~/.local/share/reed/library.json` (+ `planner.json`, tablet-only, passed through
by sync), settings `~/.config/reed/reed.conf`, thumbnails `~/.cache/reed/`, sync login `~/.local/share/reed/sync/client.json`.
