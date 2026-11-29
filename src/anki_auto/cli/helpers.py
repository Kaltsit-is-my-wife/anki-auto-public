"""Shared CLI presentation and file helpers."""

from __future__ import annotations

import csv
from pathlib import Path

from ..config import Settings
from ..master import MASTER_FIELDS
from ..models import DraftsFile, ReviewFile
from ..review import pending_items


def write_model(path: Path, model) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(model.model_dump_json(indent=2) + "\n", encoding="utf-8")


def read_model(path: Path, model_type):
    return model_type.model_validate_json(path.read_text(encoding="utf-8"))


def require(path: Path, hint: str) -> None:
    if not path.exists():
        raise SystemExit(f"缺少 {path}，请先运行 {hint}")


def review_path(settings: Settings, batch: str) -> Path:
    return settings.runs_dir(batch) / "review.json"


def print_review_pending(
    settings: Settings, batch: str, review: ReviewFile | None
) -> int:
    pending = pending_items(review)
    if not pending:
        print("复核队列：0 项待处理")
        return 0
    print(f"复核队列：{len(pending)} 项待处理 → {review_path(settings, batch)}")
    for item in pending:
        print(f"  - {item.word}（{', '.join(item.reasons)}）")
    print(f"运行复核：anki-auto review --batch {batch}")
    print(f"复核完成后：anki-auto auto --resume --batch {batch}")
    return len(pending)


def ensure_home_layout(settings: Settings) -> None:
    for directory in (
        settings.master_path.parent,
        settings.deferred_path.parent,
        settings.raw_root,
        settings.accepted_root,
        settings.reference_root,
        settings.runs_root,
        settings.out_root,
    ):
        directory.mkdir(parents=True, exist_ok=True)
    if not settings.master_path.exists() or settings.master_path.stat().st_size == 0:
        with open(settings.master_path, "w", encoding="utf-8-sig", newline="") as handle:
            csv.writer(handle).writerow(MASTER_FIELDS)


def tkinter_available() -> bool:
    try:
        import tkinter  # noqa: F401

        return True
    except ImportError:
        return False


def print_drafts(drafts: DraftsFile) -> None:
    cached_count = sum(1 for item in drafts.words if item.cached)
    print(
        f"草稿：{len(drafts.words)} 词（缓存命中 {cached_count}），"
        f"失败 {len(drafts.failures)}"
    )
    api_calls = sum(
        1 for item in drafts.words if not item.cached and item.attempts > 0
    )
    print(
        f"本次 API tokens（{api_calls} 次调用）："
        f"prompt={drafts.usage.prompt_tokens} "
        f"completion={drafts.usage.completion_tokens} "
        f"total={drafts.usage.total_tokens}"
    )
    if cached_count:
        print(
            f"缓存：命中 {cached_count} 词，"
            f"缓存对应 tokens={drafts.cached_usage.total_tokens}"
        )
    for failure in drafts.failures:
        print(f"  - {failure}")
    for warning in drafts.warnings:
        print(f"  - {warning}")
