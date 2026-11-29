from __future__ import annotations

import sys

from ...config import Settings
from ...models import AcceptedFile, CandidatesFile, CardLine, Plan
from ...services.stages import (
    ReviewPendingError,
    StageError,
    run_build,
)
from ...services.stages import (
    build_cards as service_build_cards,
)


def _build_cards(
    accepted: AcceptedFile,
    candidates: CandidatesFile,
    plan: Plan,
    settings: Settings,
) -> tuple[list[CardLine], list[str], list[str]]:
    """Backward-compatible wrapper around the service implementation."""
    return service_build_cards(accepted, candidates, plan, settings)


def cmd_build(args, settings: Settings) -> int:
    batch = args.batch
    try:
        outcome = run_build(
            batch,
            settings,
            accepted_path=getattr(args, "accepted", None),
            out=getattr(args, "out", None),
        )
    except ReviewPendingError as exc:
        print("复核未完成，拒绝构建：", file=sys.stderr)
        for item in exc.pending:
            print(f"  - {item.word}（{', '.join(item.reasons)}）", file=sys.stderr)
        print(f"请先运行：anki-auto review --batch {batch}", file=sys.stderr)
        return 1
    except StageError as exc:
        print("构建失败：", file=sys.stderr)
        for error in exc.errors:
            print(f"  - {error}", file=sys.stderr)
        return 1

    if outcome.resolved:
        print(f"延迟队列已解决：{', '.join(outcome.resolved)}")
    print(f"生成 {len(outcome.cards)} 张卡 → {outcome.out_path}")
    print(
        f"总表增量 {len(outcome.delta.records)} 条 → "
        f"{settings.runs_dir(batch) / 'master_delta.json'}"
    )
    for warning in outcome.warnings:
        print(f"  - {warning}")
    return 0
