from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path

from ...config import Settings
from ...models import CandidatesFile, DraftsFile
from ...review import accept_with_review
from ..helpers import (
    print_review_pending,
    read_model,
    require,
    review_path,
    write_model,
)


def cmd_accept(args, settings: Settings) -> int:
    batch = args.batch
    runs_dir = settings.runs_dir(batch)
    require(runs_dir / "drafts.json", "draft")
    require(runs_dir / "candidates.json", "candidates")

    drafts = read_model(runs_dir / "drafts.json", DraftsFile)
    candidates = read_model(runs_dir / "candidates.json", CandidatesFile)
    review_mode = not getattr(args, "no_review", False)
    accepted, review_file, warnings = accept_with_review(
        batch, drafts, candidates, settings, enabled=review_mode
    )
    current_review_path = review_path(settings, batch)
    if current_review_path.exists():
        backup = runs_dir / f"review_before_accept_{datetime.now():%Y%m%d_%H%M%S}.json"
        shutil.copy2(current_review_path, backup)
    write_model(current_review_path, review_file)
    accepted_path = (
        Path(args.accepted_out)
        if getattr(args, "accepted_out", None)
        else settings.accepted_path(batch)
    )
    if accepted_path.exists():
        backup = runs_dir / f"accepted_before_accept_{datetime.now():%Y%m%d_%H%M%S}.json"
        shutil.copy2(accepted_path, backup)
    write_model(accepted_path, accepted)
    print(f"接受 {len(accepted.cards)} 张卡 → {accepted_path}")
    for warning in warnings:
        print(f"  - {warning}")
    if review_mode:
        pending = print_review_pending(settings, batch, review_file)
        return 3 if pending else 0
    return 0
