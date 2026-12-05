"""Read-only lookup and conversion into the existing card-pipeline records."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..config import Settings
from ..dedup import grouped_by_word, load_master
from ..eudic_parser import parse_collins_senses
from ..examples import priority_for, year_for
from ..models import Example, MasterRecord, Sense, WordRecord
from ..wordforms import IRREGULAR_PLURALS
from .adapters.base import strip_html
from .adapters.eudic import parse_html_examples
from .adapters.longman import parse_longman_examples
from .models import CorpusError, normalize_word
from .registry import role_for
from .store import open_readonly


@dataclass
class LookupResult:
    word: str
    matched_word: str = ""
    found: bool = False
    cet_examples: list[Example] = field(default_factory=list)
    collins_senses: list[Sense] = field(default_factory=list)
    fallback_examples: list[Example] = field(default_factory=list)
    dictionaries: list[str] = field(default_factory=list)
    master_records: list[MasterRecord] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "word": self.word,
            "matched_word": self.matched_word,
            "found": self.found,
            "cet_examples": [item.model_dump() for item in self.cet_examples],
            "collins_senses": [item.model_dump() for item in self.collins_senses],
            "fallback_examples": [
                item.model_dump() for item in self.fallback_examples
            ],
            "dictionaries": list(self.dictionaries),
            "master_records": [item.model_dump() for item in self.master_records],
            "notes": list(self.notes),
        }


def _lookup_variants(word: str) -> list[str]:
    """Conservative forms for a query: irregular plurals and simple suffixes."""
    variants: list[str] = [word]
    for base, forms in IRREGULAR_PLURALS.items():
        if word in {form.lower() for form in forms}:
            variants.append(base)
    if word.endswith("ies") and len(word) > 3:
        variants.append(word[:-3] + "y")
    if word.endswith("es") and len(word) > 2:
        variants.append(word[:-2])
    if word.endswith("s") and not word.endswith("ss") and len(word) > 1:
        variants.append(word[:-1])
    if word.endswith("ied") and len(word) > 3:
        variants.append(word[:-3] + "y")
    if word.endswith("ed") and len(word) > 2:
        variants.append(word[:-2])
    if word.endswith("ing") and len(word) > 4:
        variants.append(word[:-3])
    return list(dict.fromkeys(item for item in variants if item))


def _parse_cet(entry_html: str) -> list[Example]:
    raw_examples = parse_html_examples(entry_html)
    seen: set[tuple[str, str]] = set()
    items: list[tuple[str, str, str, int]] = []
    for index, item in enumerate(raw_examples, start=1):
        en = (item.get("en") or "").strip()
        zh = (item.get("zh") or "").strip()
        source = (item.get("src") or "").strip()
        if not en:
            continue
        key = (en.lower(), zh)
        if key in seen:
            continue
        seen.add(key)
        items.append((source, en, zh, index))
    items.sort(
        key=lambda value: (priority_for(value[0]), -year_for(value[0]), value[3])
    )
    return [
        Example(
            example_id=f"ex_{index:04d}",
            source=source,
            priority=priority_for(source),
            year=year_for(source),
            en=en,
            zh=zh,
            ordinal=index,
        )
        for index, (source, en, zh, _) in enumerate(items, start=1)
    ]


def _parse_collins(entry_html: str) -> list[Sense]:
    senses = parse_collins_senses(strip_html(entry_html))
    seen: set[tuple[int, str, str]] = set()
    result: list[Sense] = []
    for sense in senses:
        key = (sense.num, sense.pos, sense.zh)
        if key in seen or not sense.zh.strip():
            continue
        seen.add(key)
        result.append(sense)
    return result


def lookup_word(settings: Settings, word: str) -> LookupResult:
    query = normalize_word(word)
    if not query:
        raise CorpusError("查询单词为空")
    variants = _lookup_variants(query)
    master_by_word = grouped_by_word(load_master(settings.master_path))
    master_records = master_by_word.get(query, [])
    result = LookupResult(word=query, master_records=master_records)
    if master_records:
        result.notes.append("master_exists")

    conn = open_readonly(settings.corpus_path)
    try:
        for variant in variants:
            rows = conn.execute(
                "SELECT d.dict_id, d.display_name, d.format, e.entry_html "
                "FROM entries e JOIN dictionaries d ON d.dict_id=e.dict_id "
                "WHERE e.word_norm=? AND d.enabled=1 "
                "ORDER BY d.priority, e.id",
                (variant,),
            ).fetchall()
            if not rows:
                continue
            result.matched_word = variant
            by_dict: dict[str, tuple[str, str, str]] = {}
            for dict_id, display_name, fmt, entry_html in rows:
                by_dict[dict_id] = (display_name, fmt, entry_html)
            for dict_id, (display_name, fmt, entry_html) in by_dict.items():
                result.dictionaries.append(dict_id)
                role = role_for(dict_id, fmt)
                if role == "cet":
                    result.cet_examples.extend(_parse_cet(entry_html))
                elif role == "collins":
                    result.collins_senses.extend(_parse_collins(entry_html))
                else:
                    result.fallback_examples.extend(
                        parse_longman_examples(
                            entry_html, source=display_name
                        )
                    )
            result.found = bool(
                result.cet_examples
                or result.collins_senses
                or result.fallback_examples
            )
            break
    finally:
        conn.close()

    if result.matched_word and result.matched_word != query:
        result.notes.append(f"matched_variant:{result.matched_word}")
        if not result.master_records:
            result.master_records = master_by_word.get(result.matched_word, [])
            if result.master_records:
                result.notes.append("master_exists")
    if not result.found:
        result.notes.append("not_in_corpus")
    return result


def lookup_words(settings: Settings, words: list[str]) -> list[LookupResult]:
    return [lookup_word(settings, word) for word in words]


def record_from_lookup(result: LookupResult, *, batch: str) -> WordRecord | None:
    """Convert parsed lookup material to the existing pipeline record shape."""
    if not result.found:
        return None
    return WordRecord(
        word=result.matched_word or result.word,
        batch=batch,
        collins_senses=list(result.collins_senses),
        examples=list(result.cet_examples),
        fallback_examples=list(result.fallback_examples),
        source_files={dict_id: dict_id for dict_id in result.dictionaries},
    )
