#!/usr/bin/env bash
# Pack reed's sync server (plain Python, no Qt) as reed-server.zip, for the home server.
# On Homedroid: Deployments → New deployment → upload this zip; runtime Python, port 47121,
# start command:  python3 -m reed.syncd --data /root/reed-server
set -e
DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
cd "$DIR"
rm -f reed-server.zip
python3 - <<'PY'
import zipfile
with zipfile.ZipFile("reed-server.zip", "w", zipfile.ZIP_DEFLATED) as z:
    for f in ("__init__.py", "syncd.py", "syncengine.py", "formats.py"):
        z.write(f"reed/{f}", f"reed/{f}")
    # (Homedroid drops a lone top folder when it unpacks: a second entry at the top keeps reed/ in place)
    z.writestr("requirements.txt", "# reed's sync server needs nothing beyond Python itself\n")
PY
echo "$DIR/reed-server.zip"
