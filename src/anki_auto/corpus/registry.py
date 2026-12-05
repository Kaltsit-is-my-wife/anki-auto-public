"""Dictionary folder discovery and adapter selection."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .adapters import EudicAdapter, MdxAdapter
from .adapters.base import DictionaryAdapter
from .models import CorpusError

DEFAULT_ADAPTERS: tuple[DictionaryAdapter, ...] = (EudicAdapter(), MdxAdapter())
DICT_ID_PAT = re.compile(r"^[a-z0-9][a-z0-9-]*$")
DISPLAY_NAMES = {
    "cet": "四六级/考研真题",
    "collins": "柯林斯高阶英汉双解",
    "longman": "朗文当代高级英语词典6th",
}
DEFAULT_PRIORITIES = {
    "cet": 10,
    "collins": 20,
    "longman": 90,
}
DICT_ROLES = {
    "cet": "cet",
    "collins": "collins",
    "longman": "fallback",
}


def role_for(dict_id: str, fmt: str) -> str:
    """Explicit dictionary role; fall back to the format for legacy catalogs."""
    if dict_id in DICT_ROLES:
        return DICT_ROLES[dict_id]
    return "cet" if fmt == "eudic" else "collins"


@dataclass(frozen=True)
class DictionarySource:
    dict_id: str
    display_name: str
    adapter: DictionaryAdapter
    path: Path
    format: str
    priority: int
    enabled: bool = True


def scan_dictionary_root(
    root: Path, adapters: tuple[DictionaryAdapter, ...] | list[DictionaryAdapter] | None = None
) -> list[DictionarySource]:
    """Discover one primary dictionary file per folder under `root`."""
    if not root.exists():
        raise CorpusError(f"词典目录不存在：{root}")
    selected_adapters = tuple(adapters or DEFAULT_ADAPTERS)
    sources: list[DictionarySource] = []
    for folder in sorted(root.iterdir()):
        if not folder.is_dir() or folder.name.startswith("_"):
            continue
        dict_id = folder.name
        if not DICT_ID_PAT.fullmatch(dict_id):
            raise CorpusError(
                f"词典目录名必须是小写 ASCII slug（字母/数字/连字符）：{folder}"
            )
        matches = []
        for path in sorted(folder.iterdir()):
            if not path.is_file():
                continue
            for adapter in selected_adapters:
                if path.suffix.lower() in adapter.extensions:
                    matches.append((adapter, path))
        if not matches:
            raise CorpusError(f"词典目录没有可识别的主文件：{folder}")
        formats = {adapter.format for adapter, _ in matches}
        if len(formats) > 1:
            raise CorpusError(f"同一词典目录存在多种格式：{folder}")
        if len(matches) > 1:
            raise CorpusError(f"同一词典目录存在多个主文件：{folder}")
        adapter, path = matches[0]
        sources.append(
            DictionarySource(
                dict_id=dict_id,
                display_name=DISPLAY_NAMES.get(dict_id, dict_id),
                adapter=adapter,
                path=path,
                format=adapter.format,
                priority=DEFAULT_PRIORITIES.get(dict_id, 100),
            )
        )
    if not sources:
        raise CorpusError(f"词典目录下没有词典：{root}")
    return sources


def filter_sources(
    sources: list[DictionarySource], dict_ids: list[str] | None
) -> list[DictionarySource]:
    if not dict_ids:
        return sources
    wanted = set(dict_ids)
    selected = [source for source in sources if source.dict_id in wanted]
    missing = wanted - {source.dict_id for source in selected}
    if missing:
        raise CorpusError(f"未知词典：{', '.join(sorted(missing))}")
    return selected
