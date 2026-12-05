from __future__ import annotations

import sys
from pathlib import Path

from ...config import Settings
from ...llm_client import LLMAuthError, LLMConfigurationError, build_client
from ...models import AcceptedFile, DraftsFile, ReviewFile
from ...services.stages import StageError, run_draft
from ..helpers import print_drafts, print_review_pending


def _draft_stage(
    batch: str,
    settings: Settings,
    client,
    *,
    limit: int | None = None,
    word: str | None = None,
    no_cache: bool = False,
    accepted_out: str | None = None,
    accept: bool = True,
    review: bool = True,
    concurrency: int = 10,
) -> tuple[DraftsFile, AcceptedFile | None, list[str], ReviewFile | None]:
    outcome = run_draft(
        batch,
        settings,
        client,
        limit=limit,
        word=word,
        no_cache=no_cache,
        accepted_out=accepted_out,
        accept=accept,
        review=review,
        concurrency=concurrency,
    )
    return outcome.drafts, outcome.accepted, outcome.warnings, outcome.review


def cmd_draft(args, settings: Settings) -> int:
    batch = args.batch
    try:
        client = build_client(settings)
    except LLMConfigurationError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1

    review_mode = not getattr(args, "no_review", False)
    try:
        drafts, accepted, warnings, review_file = _draft_stage(
            batch,
            settings,
            client,
            limit=args.limit,
            word=args.word,
            no_cache=args.no_cache,
            accepted_out=args.accepted_out,
            accept=not args.no_accept,
            review=review_mode,
            concurrency=getattr(args, "concurrency", 10),
        )
    except (LLMAuthError, LLMConfigurationError, StageError, ValueError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    finally:
        close = getattr(client, "close", None)
        if callable(close):
            close()

    print_drafts(drafts)
    if args.no_accept:
        print(f"已停止在草稿阶段：{settings.runs_dir(batch) / 'drafts.json'}")
        return 2 if drafts.failures else 0

    accepted_path = (
        Path(args.accepted_out)
        if args.accepted_out
        else settings.accepted_path(batch)
    )
    print(f"自动接受 {len(accepted.cards)} 张卡 → {accepted_path}")
    for warning in warnings:
        print(f"  - {warning}")
    if review_mode:
        print_review_pending(settings, batch, review_file)
    return 2 if drafts.failures else 0
