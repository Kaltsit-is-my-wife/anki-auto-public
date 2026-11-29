from __future__ import annotations

import sys
from collections import Counter

from ...config import Settings
from ...services.stages import StageError, run_candidates


def cmd_candidates(args, settings: Settings) -> int:
    batch = args.batch
    try:
        candidates = run_candidates(batch, settings, limit=args.limit)
    except (OSError, ValueError, StageError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1

    no_candidate = [item.word for item in candidates.words if not item.candidates]
    print(f"候选生成完成：{len(candidates.words)} 个新词")
    if no_candidate:
        print(f"  无候选：{', '.join(no_candidate)}")
    exclusion_counts = Counter(
        example.reason for item in candidates.words for example in item.excluded
    )
    if exclusion_counts:
        summary = ", ".join(
            f"{reason}={count}" for reason, count in sorted(exclusion_counts.items())
        )
        print(f"  排除例句：{summary}")
    for warning in candidates.warnings:
        print(f"  - {warning}")
    return 0
