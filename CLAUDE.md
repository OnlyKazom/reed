# reed — two apps in one repository

- `linux/` — the Linux app, `android/` — the Android app (one app for tablets and phones). Each has its own `CLAUDE.md` (the
  code map: read it first), `README.md` (for people using it), `DEVELOPING.md` and `./test.sh`. Run commands from inside its folder.
- `README.md` here is the front page: one line on what reed is, screenshots (made-up library), a Linux link and an Android link. Keep it
  that short (the user's wish: no feature lists, no explanations). Releases are titled just "reed", without notes.
- The repository is public (github.com/OnlyKazom/reed): nothing private goes in.
- Every release carries **both** downloads under these exact names, or the front page's links break:
  ```sh
  git archive --format=tar.gz --prefix=reed/ -o /tmp/reed-linux.tar.gz HEAD:linux
  gh release create v<date> android/reed.apk /tmp/reed-linux.tar.gz --target master --title reed --notes ""
  ```
- Up to 2026-12-29 the Android app was its own repository (reed-android); its history is merged in here, with paths that
  start at `app/` instead of `android/app/`.
