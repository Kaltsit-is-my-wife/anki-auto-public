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
    key = normalize_word(word)
    for entry in notebook.words:
        if normalize_word(entry.word) == key:
            return entry
    return None


def add_words(
    settings: Settings, words: list[str]
) -> tuple[list[str], list[str]]:
    notebook = load_notebook(settings.notebook_path)
    added: list[str] = []
    existing: list[str] = []
    now = _now()
    for raw in words:
        word = raw.strip()
        if not word:
            continue
        entry = _find(notebook, word)
        if entry is not None:
            existing.append(entry.word)
            continue
        notebook.words.append(
            NotebookEntry(word=word, added_at=now, updated_at=now)
        )
        added.append(word)
    if added:
        save_notebook(settings.notebook_path, notebook)
    return added, existing


def remove_words(settings: Settings, words: list[str]) -> list[str]:
    notebook = load_notebook(settings.notebook_path)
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
        save_notebook(settings.notebook_path, notebook)
    return removed


def list_entries(
    settings: Settings, status: NotebookStatus | None = None
) -> list[NotebookEntry]:
    notebook = load_notebook(settings.notebook_path)
    if status is None:
        return list(notebook.words)
    return [entry for entry in notebook.words if entry.status == status]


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
    notebook = load_notebook(settings.notebook_path)
    entry = _find(notebook, word)
    if entry is None:
        return None
    entry.status = status
    entry.batch = batch
    entry.note = note
    entry.updated_at = _now()
    save_notebook(settings.notebook_path, notebook)
    return entry


def update_statuses(
    settings: Settings,
    updates: dict[str, tuple[NotebookStatus, str, str]],
) -> None:
    """Apply normalized-word → (status, batch, note) updates in one write."""
    if not updates:
        return
    notebook = load_notebook(settings.notebook_path)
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
        save_notebook(settings.notebook_path, notebook)


def entries_for_batch(settings: Settings, batch: str) -> list[NotebookEntry]:
    return [
        entry
        for entry in list_entries(settings)
        if entry.batch == batch
    ]


def stats(settings: Settings) -> dict[str, int]:
    notebook = load_notebook(settings.notebook_path)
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
