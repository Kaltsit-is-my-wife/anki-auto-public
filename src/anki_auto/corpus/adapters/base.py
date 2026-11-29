"""Adapter contract and shared helpers for dictionary formats."""

from __future__ import annotations

import hashlib
import html
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Protocol

from ..models import RawEntry, SourceInfo

TAG_PAT = re.compile(r"<[^>]+>")
SPACE_PAT = re.compile(r"\s+")


class DictionaryAdapter(Protocol):
    format: str
    extensions: tuple[str, ...]
    parser_version: str

    def inspect(
        self, path: Path, *, dict_id: str, display_name: str
    ) -> SourceInfo: ...

    def iter_entries(self, path: Path, *, dict_id: str) -> Iterator[RawEntry]: ...


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def strip_html(text: str) -> str:
    """Remove tags/entities and collapse whitespace for parser input."""
    return SPACE_PAT.sub(" ", TAG_PAT.sub(" ", html.unescape(text))).strip()
