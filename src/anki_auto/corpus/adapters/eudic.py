"""Eudic official .eudic dictionary adapter.

The format is a proprietary container: an encrypted/obscured header, a stream of
16 KiB zlib blocks containing concatenated entry HTML, and a resource index at
the tail. This adapter reconstructs the data stream and extracts entries; it
does not use the encrypted header index.
"""

from __future__ import annotations

import re
import zlib
from collections.abc import Iterator
from pathlib import Path

from ..models import CorpusError, RawEntry, SourceInfo, entry_hash, normalize_word
from .base import file_sha256, strip_html

PARSER_VERSION = "anki-auto-eudic-v1"
BLOCK_SIZE = 16384
MAX_COMPRESSED_BLOCK = 120000
ENTRY_SEP = b'<script src="eures://en_tiku.js">'
WORD_HEADER_PAT = re.compile(r"eudic_tiku_wordrepeat[^>]*>(.*?)</p>", re.DOTALL)
WORD_END_PAT = re.compile(r"(?:在历年|共出现)", re.DOTALL)
EXAMPLE_BLOCK_PAT = re.compile(r'media_title="([^"]*)"(.*?)(?=media_title="|$)', re.DOTALL)
LINE_PAT = re.compile(r'<p class="line">(.*?)</p>', re.DOTALL)
EXP_PAT = re.compile(r'<p class="exp">(.*?)</p>', re.DOTALL)


def _scan_blocks(data: bytes) -> list[tuple[int, int, bytes]]:
    """Find complete 16 KiB zlib blocks, filtering false signatures."""
    candidates: list[int] = []
    for signature in (b"\x78\x01", b"\x78\x9c", b"\x78\xda"):
        offset = 0
        while True:
            offset = data.find(signature, offset)
            if offset < 0:
                break
            candidates.append(offset)
            offset += 2
    candidates.sort()

    blocks: list[tuple[int, int, bytes]] = []
    size = len(data)
    for offset in candidates:
        decompressor = zlib.decompressobj()
        try:
            payload = decompressor.decompress(
                data[offset : offset + MAX_COMPRESSED_BLOCK], BLOCK_SIZE + 1
            )
            if len(payload) == BLOCK_SIZE and decompressor.eof:
                consumed = min(size - offset, MAX_COMPRESSED_BLOCK) - len(
                    decompressor.unused_data
                )
                blocks.append((offset, consumed, payload))
        except zlib.error:
            continue
    return blocks


def _reconstruct(path: Path) -> tuple[bytes, int, int, list[str]]:
    data = path.read_bytes()
    blocks = _scan_blocks(data)
    if not blocks:
        raise CorpusError(f"未找到有效 zlib 块，格式可能不同：{path}")

    gaps: dict[int, int] = {}
    for index in range(len(blocks) - 1):
        gap = blocks[index + 1][0] - (blocks[index][0] + blocks[index][1])
        gaps[gap] = gaps.get(gap, 0) + 1
    seamless = gaps.get(0, 0)
    warnings: list[str] = []
    if seamless < (len(blocks) - 1) * 0.99:
        warnings.append(f"存在非零块间隙：{sorted(gaps.items())[:5]}")
    stream = b"".join(block[2] for block in blocks)
    return stream, len(blocks), seamless, warnings


def _iter_parts(stream: bytes) -> Iterator[str]:
    for part in stream.split(ENTRY_SEP):
        if part.strip():
            yield part.decode("utf-8", errors="replace")


def _extract_word(entry_html: str) -> str | None:
    match = WORD_HEADER_PAT.search(entry_html)
    if match is None:
        return None
    header = strip_html(match.group(1)).lstrip("*").strip()
    header = WORD_END_PAT.split(header, maxsplit=1)[0].strip()
    return header or None


def parse_html_examples(entry_html: str) -> list[dict[str, str]]:
    """Parse native English/Chinese example pairs from a eudic entry."""
    examples: list[dict[str, str]] = []
    for match in EXAMPLE_BLOCK_PAT.finditer(entry_html):
        source = match.group(1).strip()
        body = match.group(2)
        line = LINE_PAT.search(body)
        exp = EXP_PAT.search(body)
        examples.append(
            {
                "src": source,
                "en": strip_html(line.group(1)) if line else "",
                "zh": strip_html(exp.group(1)) if exp else "",
            }
        )
    return examples


class EudicAdapter:
    format = "eudic"
    extensions = (".eudic",)
    parser_version = PARSER_VERSION

    def inspect(
        self, path: Path, *, dict_id: str, display_name: str
    ) -> SourceInfo:
        warnings: list[str] = []
        stream, blocks, seamless, block_warnings = _reconstruct(path)
        warnings.extend(block_warnings)
        entries = 0
        failed = 0
        for entry in _iter_parts(stream):
            entries += 1
            if _extract_word(entry) is None:
                failed += 1
        if entries == 0:
            raise CorpusError(f"未提取到词条：{path}")
        if failed:
            warnings.append(f"{failed} 个词条词头提取失败")
        warnings.append(
            f"zlib 块 {blocks}（无缝 {seamless}），HTML 流 {len(stream):,} B"
        )
        return SourceInfo(
            dict_id=dict_id,
            display_name=display_name,
            format=self.format,
            path=str(path),
            source_hash=file_sha256(path),
            size_bytes=path.stat().st_size,
            entry_count=entries,
            parser_version=self.parser_version,
            ok=entries > 0,
            warnings=warnings,
        )

    def iter_entries(self, path: Path, *, dict_id: str) -> Iterator[RawEntry]:
        stream, _, _, _ = _reconstruct(path)
        for entry in _iter_parts(stream):
            word = _extract_word(entry)
            if word is None:
                continue
            yield RawEntry(
                dict_id=dict_id,
                word=word,
                word_norm=normalize_word(word),
                entry_html=entry,
                entry_hash=entry_hash(entry),
            )
