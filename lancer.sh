#!/bin/sh
cd "$(dirname "$0")"
[ -f .studio_home ] || { echo "Studio non installé. Lancez : python3 scripts/install.py"; exit 1; }
STUDIO_HOME="$(cat .studio_home)"; export STUDIO_HOME
exec "$STUDIO_HOME/venv/bin/python" -m studio.api "$@"
