"""MDict .mdx adapter used for the Collins dictionary.

`mdict-utils` is an optional local dependency, not a core install dependency:
its package metadata says MIT, while the bundled `readmdict.py` header says
GPLv3. Review the license before making it a distributed runtime dependency.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from ..models import CorpusError, RawEntry, SourceInfo, entry_hash, normalize_word
from .base import file_sha256

try:
    from mdict_utils.base.readmdict import MDX
except ImportError:  # pragma: no cover - exercised when the optional extra is absent
    MDX = None

PARSER_VERSION = "anki-auto-mdx-v1"
LICENSE_WARNING = (
    "mdict-utils 元数据为 MIT，但内置 readmdict.py 头为 GPLv3 且包含 Anti-996；"
    "作为运行时依赖前需确认许可证"
)


def _require_reader():
    if MDX is None:
        raise CorpusError(
            "读取 MDX 需要可选依赖 mdict-utils；当前未安装。"
            "请先在本地安装并确认其许可证后再运行。"
        )


class MdxAdapter:
    format = "mdx"
    extensions = (".mdx",)
    parser_version = PARSER_VERSION

    def inspect(
        self, path: Path, *, dict_id: str, display_name: str
    ) -> SourceInfo:
        _require_reader()
        mdx = MDX(str(path))
        header = {
            key.decode("utf-8", "replace"): value.decode("utf-8", "replace")
            for key, value in mdx.header.items()
        }
        warnings = [LICENSE_WARNING]
        engine = header.get("GeneratedByEngineVersion", "unknown")
        encoding = getattr(mdx, "_encoding", "unknown")
        warnings.append(f"engine={engine} encoding={encoding}")
        return SourceInfo(
            dict_id=dict_id,
            display_name=display_name,
            format=self.format,
            path=str(path),
            source_hash=file_sha256(path),
            size_bytes=path.stat().st_size,
            entry_count=len(mdx),
            parser_version=self.parser_version,
            ok=len(mdx) > 0,
            warnings=warnings,
        )

    def iter_entries(self, path: Path, *, dict_id: str) -> Iterator[RawEntry]:
        _require_reader()
        mdx = MDX(str(path))
        for raw_key, raw_value in mdx.items():
            word = raw_key.decode("utf-8", "replace").strip()
            if not word:
                continue
            entry_html = raw_value.decode("utf-8", "replace")
            yield RawEntry(
                dict_id=dict_id,
                word=word,
                word_norm=normalize_word(word),
                entry_html=entry_html,
                entry_hash=entry_hash(entry_html),
            )
