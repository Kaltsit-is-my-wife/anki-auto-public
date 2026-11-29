from __future__ import annotations

from ...config import Settings
from .candidates import cmd_candidates
from .inspect import cmd_inspect
from .plan import cmd_plan


def cmd_run(args, settings: Settings) -> int:
    for command in (cmd_inspect, cmd_plan, cmd_candidates):
        code = command(args, settings)
        if code != 0:
            return code
    return 0
