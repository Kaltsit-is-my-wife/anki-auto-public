"""Scan dictionary folders and inspect their formats before building."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from ..config import Settings
from .adapters.base import DictionaryAdapter
from .models import CorpusError, InspectReport, SourceInfo
from .registry import filter_sources, scan_dictionary_root


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def inspect_corpus(
    settings: Settings,
    *,
    dict_ids: list[str] | None = None,
    adapters: tuple[DictionaryAdapter, ...] | list[DictionaryAdapter] | None = None,
) -> InspectReport:
    sources = scan_dictionary_root(settings.dictionaries_root, adapters)
    sources = filter_sources(sources, dict_ids)
    infos: list[SourceInfo] = []
    for source in sources:
        try:
            info = source.adapter.inspect(
                source.path,
                dict_id=source.dict_id,
                display_name=source.display_name,
            )
        except CorpusError as exc:
            info = SourceInfo(
                dict_id=source.dict_id,
                display_name=source.display_name,
                format=source.format,
                path=str(source.path),
                source_hash="",
                size_bytes=source.path.stat().st_size if source.path.exists() else 0,
                entry_count=0,
                parser_version=source.adapter.parser_version,
                ok=False,
                warnings=[str(exc)],
            )
        infos.append(info)

    report = InspectReport(
        generated_at=datetime.now().isoformat(timespec="seconds"),
        dictionaries_root=str(settings.dictionaries_root),
        corpus_path=str(settings.corpus_path),
        ok=all(info.ok for info in infos),
        sources=infos,
        warnings=[f"{info.dict_id}: {warning}" for info in infos for warning in info.warnings],
    )
    _write_json(
        settings.corpus_path.parent / "inspect_report.json", report.to_dict()
    )
    return report
