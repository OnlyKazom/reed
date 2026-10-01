#!/usr/bin/env bash
# Launch reed using the project-local virtualenv.
DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
exec "$DIR/.venv/bin/python" -m reed "$@"
