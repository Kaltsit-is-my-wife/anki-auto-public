"""Allow `python -m anki_auto` as a PATH-free fallback."""

from __future__ import annotations

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
