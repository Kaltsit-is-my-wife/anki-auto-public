"""SQLite storage for the local multi-dictionary corpus."""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterable
from pathlib import Path

from .models import (
    CORPUS_SCHEMA_VERSION,
    BuildReport,
    CorpusError,
    DictionaryBuild,
    SourceInfo,
)
from .registry import DictionarySource

SCHEMA_SQL = """
CREATE TABLE dictionaries (
    dict_id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    format TEXT NOT NULL,
    priority INTEGER NOT NULL,
    enabled INTEGER NOT NULL,
    source_hash TEXT NOT NULL,
    entry_count INTEGER NOT NULL,
    parser_version TEXT NOT NULL,
    built_at TEXT NOT NULL
);

CREATE TABLE entries (
    id INTEGER PRIMARY KEY,
    dict_id TEXT NOT NULL REFERENCES dictionaries(dict_id),
    word TEXT NOT NULL,
    word_norm TEXT NOT NULL,
    entry_html TEXT NOT NULL,
    entry_hash TEXT NOT NULL
);

CREATE INDEX idx_entries_lookup ON entries(dict_id, word_norm);
CREATE INDEX idx_entries_word ON entries(word_norm);

CREATE TABLE meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def create_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_SQL)


def open_readonly(path: Path) -> sqlite3.Connection:
    if not path.exists():
        raise CorpusError(f"语料库不存在：{path}")
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)


def _flush(
    conn: sqlite3.Connection, batch: list[tuple[str, str, str, str, str]]
) -> None:
    if not batch:
        return
    conn.executemany(
        "INSERT INTO entries(dict_id, word, word_norm, entry_html, entry_hash) "
        "VALUES(?,?,?,?,?)",
        batch,
    )
    batch.clear()


def _replace_corpus(temp_path: Path, corpus_path: Path) -> None:
    """Replace the live corpus, with a Windows-friendly fallback.

    A direct `os.replace` is atomic. Some Windows scanners/handles reject
    replacing an existing large file; in that case move the old file aside,
    move the new file in, and delete the backup. If both attempts fail, keep
    the complete temporary database for a manual retry.
    """
    try:
        os.replace(temp_path, corpus_path)
        return
    except OSError as first:
        backup = corpus_path.with_name(corpus_path.name + ".old")
        try:
            if backup.exists():
                backup.unlink()
            if corpus_path.exists():
                os.replace(corpus_path, backup)
            os.replace(temp_path, corpus_path)
            backup.unlink(missing_ok=True)
        except OSError as second:
            if not corpus_path.exists() and backup.exists():
                try:
                    os.replace(backup, corpus_path)
                except OSError:
                    pass
            raise CorpusError(
                f"无法替换语料库（{first}; {second}）；"
                f"临时库保留在 {temp_path}，请关闭占用程序后重试"
            ) from second


def build_database(
    corpus_path: Path,
    sources: Iterable[DictionarySource],
    source_infos: dict[str, SourceInfo],
    *,
    built_at: str,
) -> list[DictionaryBuild]:
    """Build a new corpus in a temporary file, then atomically replace it."""
    corpus_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = corpus_path.with_name(corpus_path.name + ".tmp")
    if temp_path.exists():
        temp_path.unlink()

    conn = sqlite3.connect(temp_path)
    builds: list[DictionaryBuild] = []
    try:
        create_schema(conn)
        conn.execute(
            "INSERT INTO meta(key, value) VALUES(?, ?)",
            ("schema_version", str(CORPUS_SCHEMA_VERSION)),
        )
        conn.execute(
            "INSERT INTO meta(key, value) VALUES(?, ?)", ("built_at", built_at)
        )
        for source in sources:
            info = source_infos.get(source.dict_id)
            if info is None:
                raise CorpusError(f"缺少词典探查结果：{source.dict_id}")
            conn.execute(
                "INSERT INTO dictionaries("
                "dict_id, display_name, format, priority, enabled, source_hash, "
                "entry_count, parser_version, built_at"
                ") VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    source.dict_id,
                    source.display_name,
                    source.format,
                    source.priority,
                    1 if source.enabled else 0,
                    info.source_hash,
                    0,
                    info.parser_version,
                    built_at,
                ),
            )
            batch: list[tuple[str, str, str, str, str]] = []
            entry_count = 0
            seen_norms: set[str] = set()
            duplicate_norms = 0
            for entry in source.adapter.iter_entries(
                source.path, dict_id=source.dict_id
            ):
                if entry.word_norm in seen_norms:
                    duplicate_norms += 1
                else:
                    seen_norms.add(entry.word_norm)
                batch.append(
                    (
                        entry.dict_id,
                        entry.word,
                        entry.word_norm,
                        entry.entry_html,
                        entry.entry_hash,
                    )
                )
                entry_count += 1
                if len(batch) >= 500:
                    _flush(conn, batch)
            _flush(conn, batch)
            if entry_count == 0:
                raise CorpusError(f"词典没有词条：{source.dict_id}")
            conn.execute(
                "UPDATE dictionaries SET entry_count=? WHERE dict_id=?",
                (entry_count, source.dict_id),
            )
            builds.append(
                DictionaryBuild(
                    dict_id=source.dict_id,
                    display_name=source.display_name,
                    format=source.format,
                    priority=source.priority,
                    enabled=source.enabled,
                    source_hash=info.source_hash,
                    entry_count=entry_count,
                    parser_version=info.parser_version,
                    source_path=str(source.path),
                    duplicate_word_norms=duplicate_norms,
                    warnings=list(info.warnings),
                )
            )
        conn.commit()
    except Exception:
        conn.close()
        temp_path.unlink(missing_ok=True)
        raise
    conn.close()
    _replace_corpus(temp_path, corpus_path)
    return builds


def dictionary_rows(conn: sqlite3.Connection) -> list[dict]:
    cursor = conn.execute(
        "SELECT dict_id, display_name, format, priority, enabled, source_hash, "
        "entry_count, parser_version, built_at FROM dictionaries "
        "ORDER BY priority, dict_id"
    )
    keys = [item[0] for item in cursor.description]
    return [dict(zip(keys, row, strict=True)) for row in cursor.fetchall()]


def build_report(
    *, corpus_path: Path, built_at: str, dictionaries: list[DictionaryBuild]
) -> BuildReport:
    warnings = [
        f"{item.dict_id}: {warning}"
        for item in dictionaries
        for warning in item.warnings
    ]
    return BuildReport(
        generated_at=built_at,
        corpus_path=str(corpus_path),
        schema_version=CORPUS_SCHEMA_VERSION,
        dictionaries=dictionaries,
        warnings=warnings,
    )
