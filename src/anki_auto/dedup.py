"""总表读取、单词去重与正面撞句检查（规则手册 §5、§13.3）。"""

from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path

from .examples import front_key
from .models import AcceptedFile, MasterRecord

MASTER_FIELDS = ("word", "batch", "type", "meaning", "front_en", "translation", "source_file")


def load_master(path: Path) -> list[MasterRecord]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        records: list[MasterRecord] = []
        for row in reader:
            word = (row.get("word") or "").strip()
            if not word:
                continue
            records.append(
                MasterRecord(
                    word=word,
                    batch=(row.get("batch") or "").strip(),
                    type=(row.get("type") or "").strip(),
                    meaning=(row.get("meaning") or "").strip(),
                    front_en=(row.get("front_en") or "").strip(),
                    translation=(row.get("translation") or "").strip(),
                    source_file=(row.get("source_file") or "").strip(),
                )
            )
    return records


def processed_word_set(records: list[MasterRecord]) -> set[str]:
    return {record.word.strip().lower() for record in records}


def grouped_by_word(records: list[MasterRecord]) -> dict[str, list[MasterRecord]]:
    grouped: dict[str, list[MasterRecord]] = defaultdict(list)
    for record in records:
        grouped[record.word.strip().lower()].append(record)
    return grouped


def master_front_owners(
    records: list[MasterRecord], limit: int = 240
) -> dict[str, MasterRecord]:
    """Map normalized front → the first master record that owns it."""
    owners: dict[str, MasterRecord] = {}
    for record in records:
        if not record.front_en.strip():
            continue
        owners.setdefault(front_key(record.front_en, limit), record)
    return owners


def master_front_keys(records: list[MasterRecord], limit: int = 240) -> set[str]:
    return set(master_front_owners(records, limit))


def find_duplicate_fronts(
    pairs: list[tuple[str, str]], limit: int = 240
) -> dict[str, list[str]]:
    """返回 {规范化正面: [涉及单词...]}，仅保留重复项。"""
    groups: dict[str, list[str]] = defaultdict(list)
    for word, english in pairs:
        key = front_key(english, limit)
        if key:
            groups[key].append(word)
    return {key: words for key, words in groups.items() if len(words) > 1}


def unmerged_accepted_records(
    accepted_root: Path,
    master_records: list[MasterRecord],
    *,
    exclude_batch: str | None = None,
) -> list[MasterRecord]:
    """Load accepted batches that are not yet represented in the master.

    These fronts must participate in candidate allocation and cross-batch
    verification until the batch is explicitly merged.
    """
    master_batches = {record.batch for record in master_records}
    records: list[MasterRecord] = []
    if not accepted_root.exists():
        return records
    for path in sorted(accepted_root.glob("*/accepted.json")):
        batch = path.parent.name
        if batch == exclude_batch or batch in master_batches:
            continue
        try:
            accepted = AcceptedFile.model_validate_json(
                path.read_text(encoding="utf-8")
            )
        except (OSError, ValueError):
            continue
        for card in accepted.cards:
            records.append(
                MasterRecord(
                    word=card.word,
                    batch=batch,
                    type=card.type,
                    meaning=card.meaning,
                    front_en=card.front_en_plain,
                    translation=card.translation,
                    source_file="",
                )
            )
    return records


def find_cross_batch_duplicates(
    pairs: list[tuple[str, str]],
    master_keys: set[str],
    limit: int = 240,
) -> list[tuple[str, str]]:
    duplicates: list[tuple[str, str]] = []
    for word, english in pairs:
        key = front_key(english, limit)
        if key and key in master_keys:
            duplicates.append((word, english))
    return duplicates
