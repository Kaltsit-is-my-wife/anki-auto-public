"""总表增量生成（规则手册 §5、§9.2、§10.2）。"""

from __future__ import annotations

import csv
import json
import shutil
from pathlib import Path

from .models import (
    AcceptedCard,
    CardLine,
    MasterDelta,
    MasterRecord,
    ReplacementRecord,
)

MASTER_FIELDS = (
    "word",
    "batch",
    "type",
    "meaning",
    "front_en",
    "translation",
    "source_file",
)

TYPE_LABELS = {
    "primary": "常规",
    "supplement": "熟义补卡",
    "fallback": "兜底(无例句)",
}


def build_delta(
    cards: list[CardLine],
    accepted: list[AcceptedCard],
    *,
    batch: str,
    source_file: str,
) -> MasterDelta:
    accepted_by_id = {card.card_id: card for card in accepted}
    records: list[MasterRecord] = []

    for card in cards:
        decision = accepted_by_id.get(card.card_id)
        if decision is None:
            continue
        front_en = decision.front_en_plain or card.front_en_plain
        records.append(
            MasterRecord(
                word=card.word,
                batch=batch,
                type=TYPE_LABELS[card.type],
                meaning=decision.meaning,
                front_en=front_en,
                translation=decision.translation or card.translation,
                source_file=source_file,
            )
        )

    return MasterDelta(batch=batch, records=records)


def save_delta(path: Path, delta: MasterDelta) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(delta.model_dump(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def merge_delta(
    master_path: Path,
    delta: MasterDelta,
    *,
    backup_path: Path | None = None,
    replacements: list[ReplacementRecord] | None = None,
) -> int:
    """Replace this batch's rows in the master and append the new delta.

    Idempotent: running the same batch again does not duplicate rows. If
    ``replacements`` is provided, matching old ``(word, batch)`` rows are also
    removed atomically in the same merge (used for forced old-word replacements).
    Returns the number of delta records written.
    """
    if not delta.records:
        return 0

    master_path.parent.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, str]] = []
    fieldnames: list[str] = list(MASTER_FIELDS)
    replace_keys = {
        (record.word.strip().lower(), record.old_batch)
        for record in (replacements or [])
    }

    if master_path.exists() and master_path.stat().st_size > 0:
        if backup_path is not None:
            backup_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(master_path, backup_path)
        with open(master_path, encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            fieldnames = list(reader.fieldnames or MASTER_FIELDS)
            rows = []
            for row in reader:
                row_batch = (row.get("batch") or "").strip()
                row_word = (row.get("word") or "").strip().lower()
                if row_batch == delta.batch:
                    continue
                if (row_word, row_batch) in replace_keys:
                    continue
                rows.append(row)

    for record in delta.records:
        rows.append({field: getattr(record, field, "") for field in fieldnames})

    with open(master_path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    return len(delta.records)


def append_delta_to_master(master_path: Path, delta: MasterDelta) -> None:
    """把增量追加到总表（供 accept 阶段人工确认后调用，P0 默认不调用）。"""
    write_header = not master_path.exists() or master_path.stat().st_size == 0
    master_path.parent.mkdir(parents=True, exist_ok=True)
    with open(master_path, "a", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        if write_header:
            writer.writerow(
                ["word", "batch", "type", "meaning", "front_en", "translation", "source_file"]
            )
        for record in delta.records:
            writer.writerow(
                [
                    record.word,
                    record.batch,
                    record.type,
                    record.meaning,
                    record.front_en,
                    record.translation,
                    record.source_file,
                ]
            )
