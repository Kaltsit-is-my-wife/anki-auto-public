from __future__ import annotations

import sys
from pathlib import Path

from ...config import Settings
from ...models import AcceptedFile, CandidatesFile, DraftsFile
from ...review import load_review
from ..helpers import read_model, require, review_path


def cmd_review(args, settings: Settings) -> int:
    batch = args.batch
    current_review_path = review_path(settings, batch)
    if not current_review_path.exists():
        print(f"没有复核队列：{current_review_path}")
        return 0
    review = load_review(current_review_path)
    if getattr(args, "list", False):
        from ...review_cli import print_review_list

        print_review_list(review)
        return 0

    runs_dir = settings.runs_dir(batch)
    require(runs_dir / "drafts.json", "draft")
    require(runs_dir / "candidates.json", "candidates")
    accepted_path = (
        Path(args.accepted)
        if getattr(args, "accepted", None)
        else settings.accepted_path(batch)
    )
    if not accepted_path.exists():
        print(f"缺少 accepted.json：{accepted_path}", file=sys.stderr)
        return 1

    drafts = read_model(runs_dir / "drafts.json", DraftsFile)
    candidates = read_model(runs_dir / "candidates.json", CandidatesFile)
    accepted = read_model(accepted_path, AcceptedFile)
    if getattr(args, "gui", False):
        from ...review_gui import run_review_gui

        return run_review_gui(
            batch,
            review,
            drafts,
            candidates,
            accepted,
            settings,
            accepted_path=accepted_path,
            include_done=getattr(args, "all", False),
            deferred_only=getattr(args, "deferred", False),
            word=getattr(args, "word", None),
            view_only=getattr(args, "view_only", False),
        )

    from ...review_cli import run_interactive

    return run_interactive(
        batch,
        review,
        drafts,
        candidates,
        accepted,
        settings,
        word=getattr(args, "word", None),
        include_done=getattr(args, "all", False),
        accepted_path=accepted_path,
    )
