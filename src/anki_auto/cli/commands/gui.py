from __future__ import annotations

from ...config import Settings


def cmd_gui(args, settings: Settings) -> int:
    if getattr(args, "studio", False):
        from ...web_server import run_web_studio

        run_web_studio(settings)
        return 0
    from ...gui import run_gui

    run_gui(settings)
    return 0
