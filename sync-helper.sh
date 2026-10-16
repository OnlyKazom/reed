#!/usr/bin/env bash
# Install (or remove: --remove) reed's sync helper as small systemd user services:
#   reed-sync.socket            listens on port 47121; starts the helper only when the tablet connects
#   reed-sync.service           the helper itself (exits after a minute without connections)
#   reed-sync-announce.service  tells the tablet where this computer is (Avahi, a few MB of memory)
set -e
DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
UNITS="$HOME/.config/systemd/user"
PORT=47121

if [ "$1" = "--remove" ]; then
    systemctl --user disable --now reed-sync.socket reed-sync-announce.service 2>/dev/null || true
    systemctl --user stop reed-sync.service 2>/dev/null || true
    rm -f "$UNITS"/reed-sync.socket "$UNITS"/reed-sync.service "$UNITS"/reed-sync-announce.service
    systemctl --user daemon-reload
    echo "reed's sync helper is removed."
    exit 0
fi

mkdir -p "$UNITS"
cat > "$UNITS/reed-sync.socket" <<UNIT
[Unit]
Description=reed: listen for your tablet (library sync)

[Socket]
ListenStream=$PORT
BindIPv6Only=both

[Install]
WantedBy=sockets.target
UNIT
cat > "$UNITS/reed-sync.service" <<UNIT
[Unit]
Description=reed: sync the library with your tablet

[Service]
Environment="PYTHONPATH=$DIR"
ExecStart="$DIR/.venv/bin/python" -m reed.syncd
UNIT
cat > "$UNITS/reed-sync-announce.service" <<UNIT
[Unit]
Description=reed: tell your tablet where this computer is (Avahi)

[Service]
ExecStart=/usr/bin/avahi-publish -s "reed on %H" _reed._tcp $PORT
Restart=always
RestartSec=30

[Install]
WantedBy=default.target
UNIT
systemctl --user daemon-reload
systemctl --user enable --now reed-sync.socket reed-sync-announce.service
echo "reed's sync helper is on (port $PORT)."
if command -v ufw >/dev/null && systemctl is-active -q ufw; then
    NET=$(ip -o -4 route show scope link | awk 'NR==1 {print $1}')
    echo "Your firewall needs to let the tablet in, from your home network only. Run once:"
    echo "    sudo ufw allow from ${NET:-192.168.0.0/16} to any port $PORT proto tcp comment 'reed sync'"
fi
