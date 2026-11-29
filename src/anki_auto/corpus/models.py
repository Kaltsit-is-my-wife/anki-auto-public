"""Corpus data models shared by adapters, inspect, build, and lookup."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any

CORPUS_SCHEMA_VERSION = 1


class CorpusError(Exception):
    """A dictionary or corpus operation cannot continue."""


@dataclass(frozen=True)
class RawEntry:
    dict_id: str
    word: str
    word_norm: str
    entry_html: str
    entry_hash: str


@dataclass
class SourceInfo:
    dict_id: str
    display_name: str
    format: str
    path: str
    source_hash: str
    size_bytes: int
    entry_count: int
    parser_version: str
    ok: bool = True
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "dict_id": self.dict_id,
            "display_name": self.display_name,
            "format": self.format,
            "path": self.path,
            "source_hash": self.source_hash,
            "size_bytes": self.size_bytes,
            "entry_count": self.entry_count,
            "parser_version": self.parser_version,
            "ok": self.ok,
            "warnings": list(self.warnings),
        }


@dataclass
class InspectReport:
    generated_at: str
    dictionaries_root: str
    corpus_path: str
    ok: bool
    sources: list[SourceInfo]
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "generated_at": self.generated_at,
            "dictionaries_root": self.dictionaries_root,
            "corpus_path": self.corpus_path,
            "ok": self.ok,
            "sources": [source.to_dict() for source in self.sources],
            "warnings": list(self.warnings),
        }


@dataclass
class DictionaryBuild:
    dict_id: str
    display_name: str
    format: str
    priority: int
    enabled: bool
    source_hash: str
    entry_count: int
    parser_version: str
    source_path: str
    duplicate_word_norms: int = 0
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "dict_id": self.dict_id,
            "display_name": self.display_name,
            "format": self.format,
            "priority": self.priority,
            "enabled": self.enabled,
            "source_hash": self.source_hash,
            "entry_count": self.entry_count,
            "parser_version": self.parser_version,
            "source_path": self.source_path,
            "duplicate_word_norms": self.duplicate_word_norms,
            "warnings": list(self.warnings),
        }


@dataclass
class BuildReport:
    generated_at: str
    corpus_path: str
    schema_version: int
    dictionaries: list[DictionaryBuild]
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "generated_at": self.generated_at,
            "corpus_path": self.corpus_path,
            "schema_version": self.schema_version,
            "dictionaries": [item.to_dict() for item in self.dictionaries],
            "warnings": list(self.warnings),
        }


def normalize_word(word: str) -> str:
    """Normalize a headword for lookup while keeping internal punctuation."""
    return " ".join(word.strip().lower().split())


def entry_hash(entry_html: str) -> str:
    return hashlib.sha256(entry_html.encode("utf-8")).hexdigest()
