#!/usr/bin/env bash
# Launch reed using the project-local virtualenv (works from any directory,
# e.g. when started from KRunner or the app menu).
DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
export PYTHONPATH="$DIR${PYTHONPATH:+:$PYTHONPATH}"
exec "$DIR/.venv/bin/python" -m reed "$@"
