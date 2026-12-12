"""Deferred-word queue: words whose good examples are already owned by earlier cards."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from .models import BlockedExample, DeferredEntry, DeferredQueue


def _today(today: str | None = None) -> str:
    return today or date.today().isoformat()


class DeferredQueueRepository:
    """Repository encapsulating persistence and lifecycle transitions for deferred.json."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> DeferredQueue:
        if not self.path.exists():
            return DeferredQueue()
        return DeferredQueue.model_validate_json(self.path.read_text(encoding="utf-8"))

    def save(self, queue: DeferredQueue) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(queue.model_dump_json(indent=2) + "\n", encoding="utf-8")

    def find(self, queue: DeferredQueue, word: str) -> DeferredEntry | None:
        key = word.strip().lower()
        for entry in queue.words:
            if entry.word.strip().lower() == key:
                return entry
        return None

    def is_open(self, queue: DeferredQueue, word: str) -> bool:
        entry = self.find(queue, word)
        return entry is not None and entry.status == "open"

    def open_entries(self, queue: DeferredQueue) -> list[DeferredEntry]:
        return [entry for entry in queue.words if entry.status == "open"]

    def open_words(self, queue: DeferredQueue) -> set[str]:
        return {entry.word.strip().lower() for entry in self.open_entries(queue)}

    def upsert(
        self,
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
        entry = self.find(queue, word)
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

    def resolve(
        self,
        queue: DeferredQueue,
        *,
        word: str,
        batch: str,
        card_id: str,
        today: str | None = None,
    ) -> bool:
        entry = self.find(queue, word)
        if entry is None or entry.status != "open":
            return False
        entry.status = "resolved"
        entry.resolved_in = batch
        entry.resolved_card_id = card_id
        entry.updated_at = _today(today)
        return True

    def close(
        self,
        queue: DeferredQueue,
        *,
        word: str,
        batch: str,
        note: str = "",
        today: str | None = None,
    ) -> bool:
        """Close an open entry without a card (human skip)."""
        entry = self.find(queue, word)
        if entry is None or entry.status != "open":
            return False
        entry.status = "resolved"
        entry.resolved_in = batch
        entry.resolved_card_id = None
        entry.note = note or "human skip"
        entry.updated_at = _today(today)
        return True


def load_queue(path: Path) -> DeferredQueue:
    return DeferredQueueRepository(path).load()


def save_queue(path: Path, queue: DeferredQueue) -> None:
    DeferredQueueRepository(path).save(queue)


def find_entry(queue: DeferredQueue, word: str) -> DeferredEntry | None:
    return DeferredQueueRepository(Path()).find(queue, word)


def is_open(queue: DeferredQueue, word: str) -> bool:
    return DeferredQueueRepository(Path()).is_open(queue, word)


def open_entries(queue: DeferredQueue) -> list[DeferredEntry]:
    return DeferredQueueRepository(Path()).open_entries(queue)


def open_words(queue: DeferredQueue) -> set[str]:
    return DeferredQueueRepository(Path()).open_words(queue)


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
    return DeferredQueueRepository(Path()).upsert(
        queue,
        word=word,
        batch=batch,
        reason=reason,
        blocked_by=blocked_by,
        available_candidates=available_candidates,
        note=note,
        today=today,
    )


def resolve_entry(
    queue: DeferredQueue,
    *,
    word: str,
    batch: str,
    card_id: str,
    today: str | None = None,
) -> bool:
    return DeferredQueueRepository(Path()).resolve(
        queue, word=word, batch=batch, card_id=card_id, today=today
    )


def close_entry(
    queue: DeferredQueue,
    *,
    word: str,
    batch: str,
    note: str = "",
    today: str | None = None,
) -> bool:
    """Close an open entry without a card (human skip)."""
    return DeferredQueueRepository(Path()).close(
        queue, word=word, batch=batch, note=note, today=today
    )
