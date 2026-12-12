"""Private word notebook for deferred lookup/card processing.

The notebook is an input list, not a source of truth. `accepted.json` remains
the card fact source. Words are added explicitly; `lookup` does not mutate the
notebook by default. Processing is deferred and uses the existing per-word LLM
pipeline.
"""

from __future__ import annotations

import os
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from .config import Settings
from .corpus.models import normalize_word

NotebookStatus = Literal[
    "pending",
    "processed",
    "skipped",
    "deferred",
    "failed",
    "review_pending",
]
NOTEBOOK_VERSION = 1


class NotebookError(Exception):
    """The notebook file cannot be read or written."""


class NotebookEntry(BaseModel):
    word: str
    added_at: str = ""
    status: NotebookStatus = "pending"
    batch: str = ""
    note: str = ""
    updated_at: str = ""


class NotebookFile(BaseModel):
    version: int = NOTEBOOK_VERSION
    words: list[NotebookEntry] = Field(default_factory=list)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class NotebookRepository:
    """Repository managing the private word notebook lifecycle and atomic persistence."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.path = settings.notebook_path

    def load(self) -> NotebookFile:
        if not self.path.exists():
            return NotebookFile()
        try:
            return NotebookFile.model_validate_json(self.path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise NotebookError(f"生词本读取失败：{self.path}：{exc}") from exc

    def save(self, notebook: NotebookFile) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_name(self.path.name + ".tmp")
        temp.write_text(notebook.model_dump_json(indent=2) + "\n", encoding="utf-8")
        os.replace(temp, self.path)

    @staticmethod
    def _find(notebook: NotebookFile, word: str) -> NotebookEntry | None:
        key = normalize_word(word)
        for entry in notebook.words:
            if normalize_word(entry.word) == key:
                return entry
        return None

    def add(self, words: list[str]) -> tuple[list[str], list[str]]:
        notebook = self.load()
        added: list[str] = []
        existing: list[str] = []
        now = _now()
        for raw in words:
            word = raw.strip()
            if not word:
                continue
            entry = self._find(notebook, word)
            if entry is not None:
                existing.append(entry.word)
                continue
            notebook.words.append(
                NotebookEntry(word=word, added_at=now, updated_at=now)
            )
            added.append(word)
        if added:
            self.save(notebook)
        return added, existing

    def remove(self, words: list[str]) -> list[str]:
        notebook = self.load()
        keys = {normalize_word(word) for word in words if word.strip()}
        removed = [
            entry.word
            for entry in notebook.words
            if normalize_word(entry.word) in keys
        ]
        if removed:
            notebook.words = [
                entry
                for entry in notebook.words
                if normalize_word(entry.word) not in keys
            ]
            self.save(notebook)
        return removed

    def list_entries(self, status: NotebookStatus | None = None) -> list[NotebookEntry]:
        notebook = self.load()
        if status is None:
            return list(notebook.words)
        return [entry for entry in notebook.words if entry.status == status]

    def set_status(
        self,
        word: str,
        status: NotebookStatus,
        *,
        batch: str = "",
        note: str = "",
    ) -> NotebookEntry | None:
        notebook = self.load()
        entry = self._find(notebook, word)
        if entry is None:
            return None
        entry.status = status
        entry.batch = batch
        entry.note = note
        entry.updated_at = _now()
        self.save(notebook)
        return entry

    def update_statuses(
        self, updates: dict[str, tuple[NotebookStatus, str, str]]
    ) -> None:
        """Apply normalized-word → (status, batch, note) updates in one write."""
        if not updates:
            return
        notebook = self.load()
        now = _now()
        changed = False
        for entry in notebook.words:
            update = updates.get(normalize_word(entry.word))
            if update is None:
                continue
            status, batch, note = update
            entry.status = status
            entry.batch = batch
            entry.note = note
            entry.updated_at = now
            changed = True
        if changed:
            self.save(notebook)

    def stats(self) -> dict[str, int]:
        notebook = self.load()
        counts = Counter(entry.status for entry in notebook.words)
        result = {"total": len(notebook.words)}
        for status in (
            "pending",
            "review_pending",
            "processed",
            "skipped",
            "deferred",
            "failed",
        ):
            result[status] = counts.get(status, 0)
        return result


def load_notebook(path: Path) -> NotebookFile:
    if not path.exists():
        return NotebookFile()
    try:
        return NotebookFile.model_validate_json(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise NotebookError(f"生词本读取失败：{path}：{exc}") from exc


def save_notebook(path: Path, notebook: NotebookFile) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(
        notebook.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )
    os.replace(temp, path)


def _find(notebook: NotebookFile, word: str) -> NotebookEntry | None:
    return NotebookRepository._find(notebook, word)


def add_words(
    settings: Settings, words: list[str]
) -> tuple[list[str], list[str]]:
    return NotebookRepository(settings).add(words)


def remove_words(settings: Settings, words: list[str]) -> list[str]:
    return NotebookRepository(settings).remove(words)


def list_entries(
    settings: Settings, status: NotebookStatus | None = None
) -> list[NotebookEntry]:
    return NotebookRepository(settings).list_entries(status)


def pending_entries(settings: Settings) -> list[NotebookEntry]:
    return list_entries(settings, "pending")


def set_status(
    settings: Settings,
    word: str,
    status: NotebookStatus,
    *,
    batch: str = "",
    note: str = "",
) -> NotebookEntry | None:
    return NotebookRepository(settings).set_status(
        word, status, batch=batch, note=note
    )


def update_statuses(
    settings: Settings,
    updates: dict[str, tuple[NotebookStatus, str, str]],
) -> None:
    """Apply normalized-word → (status, batch, note) updates in one write."""
    NotebookRepository(settings).update_statuses(updates)


def entries_for_batch(settings: Settings, batch: str) -> list[NotebookEntry]:
    return [
        entry
        for entry in list_entries(settings)
        if entry.batch == batch
    ]


def stats(settings: Settings) -> dict[str, int]:
    return NotebookRepository(settings).stats()
