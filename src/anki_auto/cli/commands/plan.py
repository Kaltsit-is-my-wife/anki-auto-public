from __future__ import annotations

import sys

from ...config import Settings
from ...services.stages import StageError, run_plan


def cmd_plan(args, settings: Settings) -> int:
    batch = args.batch
    try:
        plan = run_plan(batch, settings)
    except (OSError, ValueError, StageError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1

    print(
        f"输入 {plan.input_words} 词：新词 {len(plan.new_words)}，"
        f"老词 {len(plan.processed_words)}"
    )
    if plan.processed_words:
        print(f"  老词跳过：{', '.join(plan.processed_words)}")
    if plan.deferred_revisits:
        print(f"  延迟词重试：{', '.join(plan.deferred_revisits)}")
    if plan.deferred_waiting:
        print(f"  仍在延迟队列：{', '.join(plan.deferred_waiting)}")
    return 0
