from __future__ import annotations

import sys

from ...config import Settings
from ...services.stages import StageError, run_verify


def cmd_verify(args, settings: Settings) -> int:
    batch = args.batch
    try:
        outcome = run_verify(
            batch,
            settings,
            accepted_path=getattr(args, "accepted", None),
            out=getattr(args, "out", None),
        )
    except StageError as exc:
        print(f"验证失败：{exc}", file=sys.stderr)
        for error in exc.errors:
            print(f"  - {error}", file=sys.stderr)
        return 1

    print(f"验证：{'通过' if outcome.validation.ok else '失败'}")
    for error in outcome.validation.errors:
        print(f"  - {error}")
    print(f"报告：{outcome.markdown_path}")
    print(f"JSON：{outcome.json_path}")
    return 0 if outcome.validation.ok else 1
