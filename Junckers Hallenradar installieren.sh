#!/bin/sh
set -eu
cd -- "$(dirname -- "$0")"
if ! command -v python3 >/dev/null 2>&1; then
    printf '%s\n' 'Junckers Hallenradar benötigt Python 3.9 oder neuer mit Tkinter und venv.'
    exit 1
fi
exec python3 "Junckers Hallenradar Setup.py" "$@"
