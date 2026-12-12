"""PyInstaller entry point for the standalone Anki Auto Studio executable."""

from __future__ import annotations

from anki_auto.web_server import main

if __name__ == "__main__":
    main()
