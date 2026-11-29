from __future__ import annotations

from ...config import Settings


def cmd_gui(args, settings: Settings) -> int:
    from ...gui import run_gui

    run_gui(settings)
    return 0
