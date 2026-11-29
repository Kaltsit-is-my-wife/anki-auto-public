#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if [[ -x .venv/bin/python ]]; then
    py=.venv/bin/python
elif [[ -x .venv/Scripts/python.exe ]]; then
    py=.venv/Scripts/python.exe
else
    echo "[ERROR] .venv not found." >&2
    echo "Create it and install dependencies first:" >&2
    echo "  python -m venv .venv" >&2
    echo "  python -m pip install -e ." >&2
    exit 1
fi

if ! "$py" -c "import anki_auto.cli" >/dev/null 2>&1; then
    echo "[ERROR] anki-auto is not installed in .venv." >&2
    echo "Run: $py -m pip install -e ." >&2
    exit 1
fi

exec "$py" -m anki_auto.cli gui
