from __future__ import annotations

from ...config import Settings


def cmd_studio(args, settings: Settings) -> int:
    from ...web_server import run_web_studio

    demo_context = None
    target_settings = settings
    if getattr(args, "demo", False):
        from ...studio_demo import prepare_demo_workspace

        target_settings, demo_context = prepare_demo_workspace()

    run_web_studio(
        target_settings,
        host=getattr(args, "host", "127.0.0.1"),
        port=int(getattr(args, "port", 0) or 0),
        open_browser=not getattr(args, "no_browser", False),
        demo_context=demo_context,
    )
    return 0
