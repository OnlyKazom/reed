# Working on reed (desktop) again

The tablet app lives next to this folder in `../reed-android` (see its `DEVELOPING.md`).

## Set up

```sh
./install.sh
```

It installs the system `pyside6` package if missing (the Arch one: the same Qt as Plasma), creates `.venv` from `requirements.txt`, adds reed to the app launcher and sets up the sync
helper for the tablet (`sync-helper.sh`: systemd user units that run from this folder's `.venv`).
So keep this folder where it is, or run `./install.sh` again after moving it.

## Tests

One file at a time (each runs a hidden copy of reed in its own throwaway config, library and documents folder):

```sh
for t in tests/test_*.py; do .venv/bin/python -m unittest tests.$(basename $t .py); done
```

## Things that matter

- After changing the code, close and reopen reed to see it. The sync helper picks up new code by itself
  (it stops after a minute without syncs and is started again when the tablet connects).
- Anything that opens reed's window off-screen (tests, screenshot scripts) must point `XDG_CONFIG_HOME`,
  `XDG_DATA_HOME`, `XDG_CACHE_HOME`, `XDG_RUNTIME_DIR` somewhere temporary **and** write a `user-dirs.dirs`
  there with its own `XDG_DOCUMENTS_DIR`, or it works on the real library in `~/Documents/reed`.
- All MuPDF work runs in worker processes started with "spawn", so a script that creates the main window
  needs an `if __name__ == "__main__":` guard, or it keeps starting itself.
- Never rebuild board widgets while a drag started from them is running: store changes from internal drags
  wait until the drag is over (`InAppDrag`).
- The look is "sketchbook": `theme.py` (paper and ink colours, stylesheet), `frames.py` (hand-drawn outlines),
  `assets/tone*.png` (screentone dots). The window background is plain paper or a picture you choose (Settings),
  kept as a copy in `~/.local/share/reed/background`.
- Tablet sync: helper on TCP 47121 (the firewall must allow the home network to reach it), the tablet listens on
  TCP 47122 while reed is open there (the PC's sync button). Names Android can't store (`: ? * " < > | \`) get
  look-alike characters (`syncengine.safe_name`).
- Your data, not part of this folder: books in `~/Documents/reed/`, the library layout and planner in
  `~/.local/share/reed/`, settings in `~/.config/reed/reed.conf`, thumbnails in `~/.cache/reed/`.
