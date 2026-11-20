#!/bin/sh
set -eu
cd -- "$(dirname -- "$0")"

installed="$HOME/Applications/Junckers Hallenradar"
if [ -f "$installed/hallenradar-daten/bestand.json" ] && [ ! -e hallenradar-daten/bestand.json ]; then
    mkdir -p hallenradar-daten
    cp -pn "$installed/hallenradar-daten/bestand.json" hallenradar-daten/bestand.json
fi

for python in "${JUNCKERS_PYTHON:-}" "$installed"/.venv-*-mac/bin/python "$installed/.venv/bin/python" /Library/Frameworks/Python.framework/Versions/Current/bin/python3 /opt/homebrew/bin/python3 /usr/local/bin/python3 python3; do
    if [ -n "$python" ] && command -v "$python" >/dev/null 2>&1 &&
        "$python" -c 'import sys, tkinter; sys.exit(sys.version_info < (3, 9) or tkinter.TkVersion < 8.6)' 2>/dev/null; then
        exec "$python" -B hallenradar.py --fenster
    fi
done
printf '%s\n' 'Junckers Hallenradar benötigt auf dem Mac Python mit Tk 8.6 oder neuer.'
exit 1
