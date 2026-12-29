# Working on reed for Android again

The tools used to build this app were removed from the PC on 2026-10-30 to free space. Everything below can be
downloaded again. The desktop app lives next to this folder in `../linux` (see its `DEVELOPING.md`).

## 1. Get the tools back

The easy way: install **Android Studio** and open this folder; it brings Java and the Android SDK with it.

Or, without Android Studio (how it was set up before, nothing needs sudo):

1. **Java 21**: unpack a JDK 21 (e.g. Temurin 21 from adoptium.net) to `~/.local/opt/jdk-21`,
   or `sudo pacman -S jdk21-openjdk` (then it's `/usr/lib/jvm/java-21-openjdk`).
2. **Android SDK**: download "Command line tools only" for Linux from
   https://developer.android.com/studio#command-tools and unzip it so that
   `~/Android/Sdk/cmdline-tools/latest/bin/sdkmanager` exists. Then:
   ```sh
   export JAVA_HOME=~/.local/opt/jdk-21
   ~/Android/Sdk/cmdline-tools/latest/bin/sdkmanager --sdk_root=$HOME/Android/Sdk \
       "platforms;android-36" "build-tools;36.0.0" "platform-tools"
   yes | ~/Android/Sdk/cmdline-tools/latest/bin/sdkmanager --sdk_root=$HOME/Android/Sdk --licenses
   ```
3. **`local.properties`** in this folder (Android Studio writes it itself):
   ```
   sdk.dir=/home/kazom/Android/Sdk
   ```
4. **Gradle**: nothing to do. `./gradlew` downloads Gradle 8.14.5 and every library on its first run (~2 GB, into `~/.gradle`).

## 2. Build, test, install

```sh
export JAVA_HOME=~/.local/opt/jdk-21
./gradlew assembleRelease            # → app/build/outputs/apk/release/app-release.apk
./test.sh                            # unit + screenshot tests on the PC (Robolectric), a few minutes
./gradlew recordRoborazziDebug       # the same, and writes the screenshots to app/build/test-shots
~/Android/Sdk/platform-tools/adb install -r app/build/outputs/apk/release/app-release.apk
```

`adb install -r` updates the app in place and keeps its settings. `SyncIntegrationTest` runs reed's sync server
and the PC's sync client from `../linux/.venv`; it is skipped when that isn't set up. Sync goes through the home server
(see `../linux/DEVELOPING.md`): the tablet finds it by asking every address on the Wi-Fi on port 47121, and logs in
with the account's name and password (only a token is kept).

## 3. Things that matter

- **`~/.android/debug.keystore` is the key the app on the tablet is signed with** (builds use it automatically).
  It's not in this repository; keep a copy of it somewhere safe, and put it back there on a new computer before
  building. A build signed with any other key can't update the installed app: it would have to be uninstalled
  first, which loses the app's own settings (books, ink and the library layout stay in `Documents/reed`).
- **Never run `./gradlew connectedAndroidTest` with the tablet connected**: it uninstalls `app.reed` afterwards.
  For checks on the device, use a separate throwaway app package and uninstall it after.
- **`testlibs/libmupdf_java64.so`** is a desktop build of MuPDF 1.28.5's Java bindings, so the PC tests can open
  documents. To rebuild it: MuPDF 1.28.5 sources from mupdf.com/releases, in its Java makefile change
  `-source 1.7` to `--release 8`, run `make java`, copy the `libmupdf_java64.so` it builds here.
- MuPDF itself comes from `maven.ghostscript.com` (see `settings.gradle.kts`), arm64 only.
- Versions are pinned on purpose: Android Gradle Plugin 8.13.2, Compose BOM 2026.06.01, core-ktx 1.18.0.
  Newer AndroidX needs AGP 9.1 and compileSdk 37; check that before bumping anything.
- The tablet is a Honor Pad 10 (Android 16, 2560×1600). Its MagicOS blurs and dims system dialogs, which flashes
  the screen, so dialogs use `ReedAlert` (Components.kt), never Material's AlertDialog.
- The library model is Compose snapshot state (`mutableStateListOf` / `mutableStateOf`). Changing objects in
  place without that makes Compose skip redraws.
- MuPDF 1.28.5's Java `Rect(Quad)` is broken (gives an infinite rect): compute rects from the quad's corners.
- The package is `app.reed`; grepping the package list for just `reed` also matches other apps.
- Handwriting → text is experimental; how to remove it is at the top of `app/src/main/java/app/reed/ink/Handwriting.kt`.
