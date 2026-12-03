# Working on reed (desktop) again

The tablet app lives next to this folder in `../reed-android` (see its `DEVELOPING.md`).

## Set up

```sh
./install.sh
```

It installs the system `pyside6` package if missing (the Arch one: the same Qt as Plasma), creates `.venv` from `requirements.txt`
and adds reed to the app launcher. So keep this folder where it is, or run `./install.sh` again after moving it.

## Tests

One file at a time (each runs a hidden copy of reed in its own throwaway config, library and documents folder):

```sh
for t in tests/test_*.py; do .venv/bin/python -m unittest tests.$(basename $t .py); done
```

## Things that matter

- After changing the code, close and reopen reed to see it.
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
- All text is white with a thin black outline (`outline.py`): `outline.text()` for what reed paints itself,
  `outline.Style` for Qt's labels, buttons and menus, `outline.Field` for line edits, `outline.Items` for the
  contents list. Icons get the same black edge (`icons.icon`). Nothing changes colour with what's behind it.
- Sync: the computer and the tablet each sync with reed's own sync server (`reed/syncd.py`, plain Python, no Qt) on the
  home server — an old phone running Homedroid (Alpine Linux), TCP 47121, data in `/root/reed-server` there. It keeps
  the library, merges each device's changes (`syncengine.merge`, three-way against that device's last sync) and holds
  every book. One account (name + password, created from the first device); devices keep a token, never the password.
  The PC syncs only while reed is open (`syncbridge.SyncManager`, `syncclient.Client`). To update the server:
  `./make-server.sh`, then upload `reed-server.zip` to its Homedroid deployment (start command
  `python3 -m reed.syncd --data /root/reed-server`). Names Android can't store (`: ? * " < > | \`) get look-alike
  characters (`syncengine.safe_name`).
- Your data, not part of this folder: books in `~/Documents/reed/`, the library layout (and `planner.json`, the tablet's deadlines and to-dos, which the PC only passes on when it syncs) in
  `~/.local/share/reed/`, settings in `~/.config/reed/reed.conf`, thumbnails in `~/.cache/reed/`.
