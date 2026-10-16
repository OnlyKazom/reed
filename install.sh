#!/usr/bin/env bash
# Set up reed's Python environment and add reed to the application launcher.
set -e
DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
VENV="$DIR/.venv"

# System PySide6 = same Qt as KDE Plasma, which is what makes window blur possible.
if ! /usr/bin/python3 -c "import PySide6" 2>/dev/null; then
    echo "Installing the system PySide6 package (needs your password)…"
    sudo pacman -S --needed pyside6
fi

# (Re)build the venv on top of the system packages if it's missing or still has pip's own Qt.
if [ ! -x "$VENV/bin/python" ] || \
   ! "$VENV/bin/python" -c "import PySide6, sys; sys.exit(0 if PySide6.__file__.startswith('/usr/') else 1)" 2>/dev/null; then
    echo "Setting up the Python environment…"
    rm -rf "$VENV"
    /usr/bin/python3 -m venv --system-site-packages "$VENV"
    "$VENV/bin/pip" install -q -r "$DIR/requirements.txt"
fi

APPS="$HOME/.local/share/applications"
ICONS="$HOME/.local/share/icons/hicolor/scalable/apps"
mkdir -p "$APPS" "$ICONS" "$HOME/.local/bin"
cp "$DIR/reed/assets/reed.svg" "$ICONS/reed.svg"
ln -sf "$DIR/run.sh" "$HOME/.local/bin/reed"
MIMES=$(PYTHONPATH="$DIR" "$VENV/bin/python" -c "from reed.formats import MIME_TYPES; print(';'.join(MIME_TYPES) + ';')")
cat > "$APPS/reed.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=reed
GenericName=Document Reader
Comment=Organize and read your PDFs, e-books, comics and images
Exec="$DIR/run.sh" %f
Icon=reed
Terminal=false
Categories=Office;Viewer;
MimeType=$MIMES
StartupWMClass=reed
DESKTOP
update-desktop-database "$APPS" 2>/dev/null || true
# Plasma caches icons in memory: mark the icon theme as changed, refresh the app
# database, and restart KRunner so it shows the current icon.
touch "$HOME/.local/share/icons/hicolor" "$ICONS"
gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" >/dev/null 2>&1 || true
kbuildsycoca6 --noincremental >/dev/null 2>&1 || true
if pgrep -x krunner >/dev/null; then
    kquitapp6 krunner >/dev/null 2>&1 || true      # it starts again on demand (Alt+Space)
fi
"$DIR/sync-helper.sh"                         # syncing with the tablet (see sync-helper.sh)
echo "Installed. Find 'reed' in KRunner / the app launcher, or run: reed [file]"
if ! command -v soffice >/dev/null 2>&1; then
    echo "Tip: to open PowerPoint files, also install LibreOffice:  sudo pacman -S libreoffice-fresh"
fi
