#!/usr/bin/env bash
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
cd "$here"

if [[ -x "$here/.venv/bin/python" ]]; then
    py="$here/.venv/bin/python"
elif [[ -x "$here/.venv/Scripts/python.exe" ]]; then
    py="$here/.venv/Scripts/python.exe"
else
    echo "Initializing virtual environment in .venv ..."
    python3 -m venv "$here/.venv" 2>/dev/null || python -m venv "$here/.venv"
    if [[ -x "$here/.venv/bin/python" ]]; then
        py="$here/.venv/bin/python"
    else
        py="$here/.venv/Scripts/python.exe"
    fi
    "$py" -m pip install -e "$here"
fi

echo "Starting Anki Auto Studio (keep this terminal open while using)..."
exec "$py" -m anki_auto studio "$@"
