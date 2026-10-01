#!/usr/bin/env bash
# Set up the virtualenv (if needed) and add reed to the application launcher.
set -e
DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
if [ ! -x "$DIR/.venv/bin/python" ]; then
    python3 -m venv "$DIR/.venv"
    "$DIR/.venv/bin/pip" install -q -r "$DIR/requirements.txt"
fi
APPS="$HOME/.local/share/applications"
ICONS="$HOME/.local/share/icons/hicolor/scalable/apps"
mkdir -p "$APPS" "$ICONS" "$HOME/.local/bin"
cp "$DIR/reed/assets/reed.svg" "$ICONS/reed.svg"
ln -sf "$DIR/run.sh" "$HOME/.local/bin/reed"
cat > "$APPS/reed.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=reed
GenericName=PDF Reader
Comment=Organize and read your PDFs
Exec="$DIR/run.sh" %f
Icon=reed
Terminal=false
Categories=Office;Viewer;
MimeType=application/pdf;
StartupWMClass=reed
DESKTOP
update-desktop-database "$APPS" 2>/dev/null || true
echo "Installed. Find 'reed' in your app launcher, or run: reed [file.pdf]"
