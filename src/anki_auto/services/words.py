"""Corpus-backed pure-word batch: CSV → notebook → per-word LLM pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ..config import Settings
from ..notebook import add_words
from ..wordlist import infer_batch_from_path, prepare_word_input, read_word_csv
from .notebook_process import NotebookProcessResult, process_notebook


@dataclass
class WordBatchResult:
    batch: str
    words: list[str]
    added: list[str]
    existing: list[str]
    input_path: str
    process: NotebookProcessResult
    notes: list[str] = field(default_factory=list)


def import_words_csv(
    settings: Settings,
    csv_path: Path,
    *,
    batch: str | None = None,
    concurrency: int = 10,
    no_review: bool = False,
    force: bool = False,
    client=None,
) -> WordBatchResult:
    words = read_word_csv(csv_path)
    resolved = infer_batch_from_path(csv_path, batch)
    snapshot = prepare_word_input(csv_path, resolved, settings)
    added, existing = add_words(settings, words)
    result = process_notebook(
        settings,
        batch=resolved,
        force=force,
        no_review=no_review,
        concurrency=concurrency,
        only_words=words,
        client=client,
    )
    notes = []
    if existing:
        notes.append(f"已在生词本中、未重复添加：{', '.join(existing)}")
    return WordBatchResult(
        batch=resolved,
        words=words,
        added=added,
        existing=existing,
        input_path=str(snapshot),
        process=result,
        notes=notes,
    )
