"""Deferred-word queue: words whose good examples are already owned by earlier cards."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from .models import BlockedExample, DeferredEntry, DeferredQueue


def _today(today: str | None = None) -> str:
    return today or date.today().isoformat()


def load_queue(path: Path) -> DeferredQueue:
    if not path.exists():
        return DeferredQueue()
    return DeferredQueue.model_validate_json(path.read_text(encoding="utf-8"))


def save_queue(path: Path, queue: DeferredQueue) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(queue.model_dump_json(indent=2) + "\n", encoding="utf-8")


def find_entry(queue: DeferredQueue, word: str) -> DeferredEntry | None:
    key = word.strip().lower()
    for entry in queue.words:
        if entry.word.strip().lower() == key:
            return entry
    return None


def is_open(queue: DeferredQueue, word: str) -> bool:
    entry = find_entry(queue, word)
    return entry is not None and entry.status == "open"


def open_entries(queue: DeferredQueue) -> list[DeferredEntry]:
    return [entry for entry in queue.words if entry.status == "open"]


def open_words(queue: DeferredQueue) -> set[str]:
    return {entry.word.strip().lower() for entry in open_entries(queue)}


def upsert_entry(
    queue: DeferredQueue,
    *,
    word: str,
    batch: str,
    reason: str,
    blocked_by: list[BlockedExample] | None = None,
    available_candidates: list[str] | None = None,
    note: str = "",
    today: str | None = None,
) -> DeferredEntry:
    """Create or refresh a deferred entry. Reopens a resolved word if it is deferred again."""
    entry = find_entry(queue, word)
    if entry is None:
        entry = DeferredEntry(
            word=word,
            deferred_from=batch,
            reason=reason,
            blocked_by=blocked_by or [],
            available_candidates=available_candidates or [],
            note=note,
            updated_at=_today(today),
        )
        queue.words.append(entry)
        return entry

    entry.reason = reason
    entry.blocked_by = blocked_by or []
    entry.available_candidates = available_candidates or []
    entry.note = note
    entry.updated_at = _today(today)
    if entry.status == "resolved":
        entry.status = "open"
        entry.deferred_from = batch
        entry.resolved_in = None
        entry.resolved_card_id = None
    return entry


def resolve_entry(
    queue: DeferredQueue,
    *,
    word: str,
    batch: str,
    card_id: str,
    today: str | None = None,
) -> bool:
    entry = find_entry(queue, word)
    if entry is None or entry.status != "open":
        return False
    entry.status = "resolved"
    entry.resolved_in = batch
    entry.resolved_card_id = card_id
    entry.updated_at = _today(today)
    return True


def close_entry(
    queue: DeferredQueue,
    *,
    word: str,
    batch: str,
    note: str = "",
    today: str | None = None,
) -> bool:
    """Close an open entry without a card (human skip)."""
    entry = find_entry(queue, word)
    if entry is None or entry.status != "open":
        return False
    entry.status = "resolved"
    entry.resolved_in = batch
    entry.resolved_card_id = None
    entry.note = note or "human skip"
    entry.updated_at = _today(today)
    return True
