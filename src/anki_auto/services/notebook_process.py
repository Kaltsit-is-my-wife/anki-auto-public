"""Process pending notebook words through the existing per-word LLM pipeline."""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from datetime import datetime

from ..config import Settings, quality_rule_source
from ..corpus.lookup import lookup_word, record_from_lookup
from ..corpus.models import normalize_word
from ..dedup import load_master, unmerged_accepted_records
from ..deferred import load_queue, open_words
from ..llm_client import LLMError, build_client
from ..models import AcceptedFile, DraftsFile, Plan, ReplacementRecord, WordPlan
from ..notebook import (
    NotebookEntry,
    entries_for_batch,
    list_entries,
    pending_entries,
    update_statuses,
)
from ..planner import build_candidates, load_skip_rules
from ..review import load_review, pending_items
from .exports import ExportError, write_export_manifest
from .stages import (
    ReviewPendingError,
    StageError,
    run_build,
    run_draft,
    run_verify,
    write_model,
)


@dataclass
class NotebookProcessResult:
    batch: str
    status: str
    exit_code: int
    message: str = ""
    processed: int = 0
    skipped: int = 0
    failed: int = 0
    review_pending: int = 0
    deferred: int = 0
    output: str = ""
    report: str = ""

    def to_dict(self) -> dict:
        return {
            "batch": self.batch,
            "status": self.status,
            "exit_code": self.exit_code,
            "message": self.message,
            "processed": self.processed,
            "skipped": self.skipped,
            "failed": self.failed,
            "review_pending": self.review_pending,
            "deferred": self.deferred,
            "output": self.output,
            "report": self.report,
        }


def _batch_id() -> str:
    return datetime.now().strftime("%Y-%m-%d-%H%M%S") + "-notebook"


def _failure_words(failures: list[str]) -> dict[str, str]:
    result: dict[str, str] = {}
    for failure in failures:
        word = failure.split(":", 1)[0].strip()
        if word:
            result[normalize_word(word)] = failure
    return result


def _write_records(settings: Settings, batch: str, records) -> None:
    runs_dir = settings.runs_dir(batch)
    runs_dir.mkdir(parents=True, exist_ok=True)
    (runs_dir / "words.json").write_text(
        json.dumps(
            [record.model_dump() for record in records],
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def _status_counts(entries: list[NotebookEntry]) -> Counter:
    return Counter(entry.status for entry in entries)


def _build_and_verify(
    settings: Settings, batch: str
) -> tuple[str, str, str | None]:
    """Return (output, report, error). No master merge is performed."""
    try:
        build = run_build(batch, settings)
        verify = run_verify(batch, settings)
    except (StageError, ReviewPendingError) as exc:
        return "", "", str(exc)
    if not verify.validation.ok:
        return str(build.out_path), str(verify.markdown_path), "验证失败"
    try:
        write_export_manifest(settings, batch)
    except ExportError as exc:
        return str(build.out_path), str(verify.markdown_path), str(exc)
    return str(build.out_path), str(verify.markdown_path), None


def _result_for_entries(
    *,
    settings: Settings,
    batch: str,
    status: str,
    exit_code: int,
    message: str,
    output: str = "",
    report: str = "",
) -> NotebookProcessResult:
    entries = entries_for_batch(settings, batch)
    counts = _status_counts(entries)
    return NotebookProcessResult(
        batch=batch,
        status=status,
        exit_code=exit_code,
        message=message,
        processed=counts.get("processed", 0),
        skipped=counts.get("skipped", 0),
        failed=counts.get("failed", 0),
        review_pending=counts.get("review_pending", 0),
        deferred=counts.get("deferred", 0),
        output=output,
        report=report,
    )


def process_notebook(
    settings: Settings,
    *,
    batch: str | None = None,
    force: bool = False,
    no_review: bool = False,
    resume: bool = False,
    retry_failed: bool = False,
    concurrency: int = 10,
    only_words: list[str] | None = None,
    client=None,
) -> NotebookProcessResult:
    if resume:
        return _resume_notebook(settings, batch=batch)

    entries = (
        [entry for entry in list_entries(settings) if entry.status == "failed"]
        if retry_failed
        else pending_entries(settings)
    )
    if only_words:
        allowed = {normalize_word(word) for word in only_words}
        entries = [entry for entry in entries if normalize_word(entry.word) in allowed]
    if not entries:
        return NotebookProcessResult(
            batch=batch or "",
            status="completed",
            exit_code=0,
            message="生词本没有 pending 词",
        )

    batch = (batch or "").strip() or _batch_id()
    master = load_master(settings.master_path)
    records = []
    plan_words: list[WordPlan] = []
    skipped: list[str] = []
    missing: list[str] = []
    replacements: list[ReplacementRecord] = []
    forced_keys: set[str] = set()
    processed_entry_keys: set[str] = set()

    for entry in entries:
        lookup = lookup_word(settings, entry.word)
        if not lookup.found:
            missing.append(entry.word)
            continue
        if lookup.master_records and not force:
            skipped.append(entry.word)
            continue
        record = record_from_lookup(lookup, batch=batch)
        if record is None:
            missing.append(entry.word)
            continue
        records.append(record)
        processed_entry_keys.add(normalize_word(entry.word))
        plan_words.append(
            WordPlan(word=record.word, status="new", recommendation="process")
        )
        if lookup.master_records:
            forced_keys.add(normalize_word(record.word))
            for old in lookup.master_records:
                replacements.append(
                    ReplacementRecord(
                        word=record.word,
                        old_batch=old.batch,
                        old_type=old.type,
                        old_front_en=old.front_en,
                        old_meaning=old.meaning,
                    )
                )

    updates: dict[str, tuple[str, str, str]] = {
        key: ("pending", batch, "") for key in processed_entry_keys
    }
    for word in skipped:
        updates[normalize_word(word)] = ("skipped", batch, "master_exists")
    for word in missing:
        updates[normalize_word(word)] = ("failed", batch, "not_in_corpus")
    update_statuses(settings, updates)

    if not records:
        return _result_for_entries(
            settings=settings,
            batch=batch,
            status="failed" if missing else "completed",
            exit_code=1 if missing else 0,
            message="没有可处理的词",
        )

    plan = Plan(
        batch=batch,
        input_words=len(entries),
        new_words=[record.word for record in records],
        processed_words=skipped,
        words=plan_words,
        replacements=replacements,
    )
    _write_records(settings, batch, records)
    write_model(settings.runs_dir(batch) / "plan.json", plan)
    master_for_dedup = master + unmerged_accepted_records(
        settings.accepted_root, master, exclude_batch=batch
    )
    master_for_dedup = [
        record
        for record in master_for_dedup
        if normalize_word(record.word) not in forced_keys
    ]
    skip_rules = load_skip_rules(quality_rule_source(settings))
    candidates = build_candidates(
        records,
        plan,
        master_for_dedup,
        skip_rules,
        limit=None,
        max_chars=settings.max_example_chars,
    )
    write_model(settings.runs_dir(batch) / "candidates.json", candidates)

    owns_client = client is None
    try:
        if client is None:
            client = build_client(settings)
        outcome = run_draft(
            batch,
            settings,
            client,
            accept=True,
            review=not no_review,
            concurrency=concurrency,
        )
    except (LLMError, StageError, OSError, ValueError) as exc:
        return _result_for_entries(
            settings=settings,
            batch=batch,
            status="failed",
            exit_code=1,
            message=str(exc),
        )
    finally:
        if owns_client:
            close = getattr(client, "close", None)
            if callable(close):
                close()

    accepted_words = {normalize_word(card.word) for card in outcome.accepted.cards}
    failure_map = _failure_words(outcome.drafts.failures)
    review_items = pending_items(outcome.review)
    review_words = {normalize_word(item.word) for item in review_items}
    deferred_open = {normalize_word(word) for word in open_words(load_queue(settings.deferred_path))}
    deferred_words = deferred_open & processed_entry_keys

    updates = {
        key: ("failed", batch, failure_map[key])
        for key in failure_map
        if key in processed_entry_keys
    }
    for key in review_words:
        if key in processed_entry_keys:
            updates[key] = ("review_pending", batch, "review_pending")
    update_statuses(settings, updates)

    if review_words:
        return _result_for_entries(
            settings=settings,
            batch=batch,
            status="review_pending",
            exit_code=3,
            message=f"等待人工复核：{len(review_words)} 项",
        )

    output, report, error = _build_and_verify(settings, batch)
    if error:
        return _result_for_entries(
            settings=settings,
            batch=batch,
            status="failed",
            exit_code=1,
            message=error,
            output=output,
            report=report,
        )

    updates = {}
    for key in accepted_words:
        if key in processed_entry_keys:
            updates[key] = ("processed", batch, "")
    for key in deferred_words:
        updates[key] = ("deferred", batch, "")
    update_statuses(settings, updates)

    result = _result_for_entries(
        settings=settings,
        batch=batch,
        status="completed",
        exit_code=2 if failure_map or missing else 0,
        message="完成",
        output=output,
        report=report,
    )
    return result


def _resume_notebook(
    settings: Settings, *, batch: str | None
) -> NotebookProcessResult:
    if not batch:
        return NotebookProcessResult(
            batch="",
            status="failed",
            exit_code=1,
            message="--resume 需要 --batch",
        )
    entries = entries_for_batch(settings, batch)
    if not entries:
        return NotebookProcessResult(
            batch=batch,
            status="failed",
            exit_code=1,
            message="该批次没有生词本记录",
        )
    review_path = settings.runs_dir(batch) / "review.json"
    review = load_review(review_path) if review_path.exists() else None
    if pending_items(review):
        update_statuses(
            settings,
            {
                normalize_word(item.word): (
                    "review_pending",
                    batch,
                    "review_pending",
                )
                for item in pending_items(review)
            },
        )
        return _result_for_entries(
            settings=settings,
            batch=batch,
            status="review_pending",
            exit_code=3,
            message="复核仍未完成",
        )
    drafts_path = settings.runs_dir(batch) / "drafts.json"
    if not drafts_path.exists():
        return NotebookProcessResult(
            batch=batch,
            status="failed",
            exit_code=1,
            message=f"缺少 drafts.json：{drafts_path}",
        )
    try:
        drafts = DraftsFile.model_validate_json(
            drafts_path.read_text(encoding="utf-8")
        )
        accepted = AcceptedFile.model_validate_json(
            settings.accepted_path(batch).read_text(encoding="utf-8")
        )
    except (OSError, ValueError) as exc:
        return NotebookProcessResult(
            batch=batch,
            status="failed",
            exit_code=1,
            message=f"读取 accepted/drafts 失败：{exc}",
        )

    accepted_words = {normalize_word(card.word) for card in accepted.cards}
    failure_map = _failure_words(drafts.failures)
    review_by_word: dict[str, str] = {}
    if review is not None:
        for item in review.items:
            if item.decision is not None:
                review_by_word[normalize_word(item.word)] = item.decision.action
    deferred_open = {normalize_word(word) for word in open_words(load_queue(settings.deferred_path))}

    output, report, error = _build_and_verify(settings, batch)
    if error:
        return _result_for_entries(
            settings=settings,
            batch=batch,
            status="failed",
            exit_code=1,
            message=error,
            output=output,
            report=report,
        )

    updates: dict[str, tuple[str, str, str]] = {}
    for entry in entries:
        key = normalize_word(entry.word)
        if key in accepted_words:
            updates[key] = ("processed", batch, "")
        elif key in failure_map:
            updates[key] = ("failed", batch, failure_map[key])
        elif key in review_by_word:
            action = review_by_word[key]
            if action in ("change", "fallback") or (
                action == "approve" and key in accepted_words
            ):
                updates[key] = ("processed", batch, "")
            elif action in ("approve", "defer"):
                updates[key] = ("deferred", batch, "review_defer")
            elif action == "skip":
                updates[key] = ("skipped", batch, "review_skip")
        elif key in deferred_open:
            updates[key] = ("deferred", batch, "")
    update_statuses(settings, updates)

    return _result_for_entries(
        settings=settings,
        batch=batch,
        status="completed",
        exit_code=2 if failure_map else 0,
        message="完成",
        output=output,
        report=report,
    )
