"""MDict .mdx adapter used for the Collins dictionary.

The reader is the project's independent MDX 2.x implementation in
`mdx_reader.py`; no GPL-licensed mdict-utils code is imported or distributed.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from ..models import RawEntry, SourceInfo, entry_hash, normalize_word
from .base import file_sha256
from .mdx_reader import MdxReader

PARSER_VERSION = "anki-auto-mdx-v2"


class MdxAdapter:
    format = "mdx"
    extensions = (".mdx",)
    parser_version = PARSER_VERSION

    def inspect(
        self, path: Path, *, dict_id: str, display_name: str
    ) -> SourceInfo:
        reader = MdxReader(path)
        warnings = [
            (
                f"engine={reader.version} encoding={reader.encoding} "
                f"encrypted={reader.encrypted}"
            )
        ]
        return SourceInfo(
            dict_id=dict_id,
            display_name=display_name,
            format=self.format,
            path=str(path),
            source_hash=file_sha256(path),
            size_bytes=path.stat().st_size,
            entry_count=reader.entry_count,
            parser_version=self.parser_version,
            ok=reader.entry_count > 0,
            warnings=warnings,
        )

    def iter_entries(self, path: Path, *, dict_id: str) -> Iterator[RawEntry]:
        reader = MdxReader(path)
        for key, entry_html in reader.iter_entries():
            word = key.strip()
            if not word:
                continue
            yield RawEntry(
                dict_id=dict_id,
                word=word,
                word_norm=normalize_word(word),
                entry_html=entry_html,
                entry_hash=entry_hash(entry_html),
            )
