"""Build the private multi-dictionary corpus from inspected sources."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from ..config import Settings
from .adapters.base import DictionaryAdapter
from .inspect import inspect_corpus
from .models import BuildReport, CorpusError
from .registry import filter_sources, scan_dictionary_root
from .store import build_database
from .store import build_report as make_build_report


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def build_corpus(
    settings: Settings,
    *,
    dict_ids: list[str] | None = None,
    adapters: tuple[DictionaryAdapter, ...] | list[DictionaryAdapter] | None = None,
) -> BuildReport:
    if dict_ids:
        raise CorpusError(
            "M1 只支持全量建库；请先用 corpus inspect --dict-id 检查单本词典"
        )
    inspection = inspect_corpus(settings, dict_ids=dict_ids, adapters=adapters)
    if not inspection.ok:
        details = "; ".join(inspection.warnings) or "缺少可用词典"
        raise CorpusError(f"词典探查未通过，未建库：{details}")

    sources = filter_sources(
        scan_dictionary_root(settings.dictionaries_root, adapters), dict_ids
    )
    source_infos = {info.dict_id: info for info in inspection.sources}
    built_at = datetime.now().isoformat(timespec="seconds")
    dictionaries = build_database(
        settings.corpus_path,
        sources,
        source_infos,
        built_at=built_at,
    )
    report = make_build_report(
        corpus_path=settings.corpus_path,
        built_at=built_at,
        dictionaries=dictionaries,
    )
    _write_json(
        settings.corpus_path.parent / "build_report.json", report.to_dict()
    )
    return report
