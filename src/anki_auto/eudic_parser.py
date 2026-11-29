"""欧路 CSV 探查、列定位、双来源合并与科林斯义项解析（规则手册 §3、§4）。"""

from __future__ import annotations

import csv
import hashlib
import re
from collections import Counter
from pathlib import Path

from .examples import parse_examples
from .models import FileInspection, InspectionReport, Sense, WordRecord

BATCH_PAT = re.compile(r"(\d{4}-\d{2}-\d{2})")

WORD_HEADERS = {"单词", "word", "headword"}
DEF_HEADERS = {"释义", "definition", "meaning", "解释"}

FALLBACK_COLUMNS = {
    6: (1, 4),  # 首批：# 单词 星标 音标 释义 笔记
    5: (1, 2),  # 近期 5 列（无星标时）
    4: (1, 2),
    3: (1, 2),
}

SENSE_START_PAT = re.compile(r"(?:^|\s)(\d+)\s+\[([A-Z\-]+)(?:\s+[^\]]+)?\]\s*")
SENSE_PREFIX_PAT = re.compile(r"^[\w\s\-]+?\s*★+")
COLLINS_MARKER_PAT = re.compile(r"\d+\s+\[[A-Z\-]+\]")


def batch_from_path(path: Path) -> str:
    match = BATCH_PAT.search(path.name)
    if not match:
        raise ValueError(f"无法从文件名解析批次日期：{path.name}")
    return match.group(1)


def detect_role(filename: str) -> str:
    if "科林斯" in filename or "collins" in filename.lower():
        return "collins"
    if "四六级" in filename or "cet" in filename.lower():
        return "cet"
    return "unknown"


def _read_rows(path: Path) -> tuple[list[str], list[list[str]]]:
    with open(path, encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.reader(handle))
    if not rows:
        raise ValueError(f"空文件：{path.name}")
    return rows[0], rows[1:]


def locate_columns(header: list[str], column_count: int) -> tuple[int, int, list[str]]:
    normalized = [cell.strip().lower() for cell in header]
    word_column = next((i for i, cell in enumerate(normalized) if cell in WORD_HEADERS), None)
    definition_column = next(
        (i for i, cell in enumerate(normalized) if cell in DEF_HEADERS), None
    )
    warnings: list[str] = []

    if word_column is None or definition_column is None:
        fallback = FALLBACK_COLUMNS.get(column_count)
        if fallback is None:
            raise ValueError(f"无法识别表头，且没有 {column_count} 列的历史索引可用：{header}")
        word_column, definition_column = fallback
        warnings.append(
            f"表头无法识别，按 {column_count} 列历史索引回退："
            f"单词列={word_column}，释义列={definition_column}"
        )

    if max(word_column, definition_column) >= column_count:
        raise ValueError(f"列索引超出范围：header={header}, column_count={column_count}")

    return word_column, definition_column, warnings


def inspect_file(path: Path, role: str | None = None) -> FileInspection:
    role = role or detect_role(path.name)
    header, rows = _read_rows(path)
    warnings: list[str] = []
    ok = True

    counts = Counter(len(row) for row in rows)
    column_count = counts.most_common(1)[0][0] if counts else len(header)
    if len(counts) > 1:
        ok = False
        warnings.append(f"各行列数不一致：{dict(sorted(counts.items()))}")

    word_column, definition_column, column_warnings = locate_columns(header, column_count)
    warnings.extend(column_warnings)

    words: list[str] = []
    duplicate_words: list[str] = []
    seen: set[str] = set()
    empty_definitions = 0
    has_media_title = False
    has_collins_markers = False

    for row in rows:
        if len(row) <= max(word_column, definition_column):
            continue
        word = row[word_column].strip()
        definition = row[definition_column]
        if not word:
            continue
        if word in seen and word not in duplicate_words:
            duplicate_words.append(word)
        seen.add(word)
        words.append(word)
        if not definition.strip():
            empty_definitions += 1
        if "media_title" in definition:
            has_media_title = True
        if COLLINS_MARKER_PAT.search(definition):
            has_collins_markers = True

    if not words:
        ok = False
        warnings.append("没有解析到任何单词")
    if empty_definitions:
        warnings.append(f"空释义 {empty_definitions} 条")
    if duplicate_words:
        warnings.append(f"同文件重复词 {len(duplicate_words)} 个（后者覆盖前者）")

    return FileInspection(
        path=str(path),
        role=role,
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        size_bytes=path.stat().st_size,
        header=header,
        column_count=column_count,
        row_count=len(rows),
        word_column=word_column,
        definition_column=definition_column,
        unique_words=len(seen),
        duplicate_words=duplicate_words,
        empty_definition_count=empty_definitions,
        has_media_title=has_media_title,
        has_collins_markers=has_collins_markers,
        ok=ok,
        warnings=warnings,
    )


def read_definitions(path: Path, inspection: FileInspection) -> dict[str, str]:
    """按探查结果读取 单词 → 释义原文；同词后者覆盖前者。"""
    _, rows = _read_rows(path)
    definitions: dict[str, str] = {}
    for row in rows:
        if len(row) <= max(inspection.word_column, inspection.definition_column):
            continue
        word = row[inspection.word_column].strip()
        if not word:
            continue
        definitions[word] = row[inspection.definition_column]
    return definitions


def parse_collins_senses(raw: str) -> list[Sense]:
    if not raw:
        return []

    prefix = SENSE_PREFIX_PAT.match(raw)
    body = raw[prefix.end() :] if prefix else raw
    matches = list(SENSE_START_PAT.finditer(body))
    senses: list[Sense] = []

    for index, match in enumerate(matches):
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(body)
        segment = body[start:end].strip()
        # "See also:xxx; 实际义项"：去掉 See also 指引，保留后面的义项
        segment = re.sub(r"^See also\s*[:：]?\s*[^;；]*[;；]\s*", "", segment).strip()
        if segment.startswith("See also"):
            continue
        meaning = re.split(r"；", segment, maxsplit=1)[0].strip()
        if not meaning:
            continue
        senses.append(
            Sense(num=int(match.group(1)), pos=match.group(2), zh=meaning)
        )
    return senses


def inspect_batch(batch: str, raw_dir: Path) -> InspectionReport:
    files = sorted(path for path in raw_dir.glob("*.csv"))
    if not files:
        raise FileNotFoundError(f"目录中没有 CSV：{raw_dir}")

    inspections = [inspect_file(path) for path in files]
    warnings: list[str] = []
    roles = [inspection.role for inspection in inspections]

    if "cet" not in roles:
        warnings.append("没有识别到四六级文件，例句可能为空")
    if "collins" not in roles:
        warnings.append("没有识别到科林斯文件，义项候选可能缺失")
    if roles.count("unknown") and len(files) > 1:
        warnings.append("存在角色未知的 CSV，请在文件名中标注 四六级/科林斯")

    all_words: set[str] = set()
    for path, inspection in zip(files, inspections):
        all_words.update(read_definitions(path, inspection).keys())

    return InspectionReport(
        batch=batch,
        files=inspections,
        word_count=len(all_words),
        ok=all(inspection.ok for inspection in inspections),
        warnings=warnings,
    )


def build_records(batch: str, raw_dir: Path) -> tuple[list[WordRecord], list[str]]:
    """读取一个批次的双 CSV，合并为统一的 WordRecord 列表。"""
    files = sorted(path for path in raw_dir.glob("*.csv"))
    if not files:
        raise FileNotFoundError(f"目录中没有 CSV：{raw_dir}")

    inspections = {path: inspect_file(path) for path in files}
    if len(files) == 1 and inspections[files[0]].role == "unknown":
        inspections[files[0]].role = "cet"

    ordered_roles = {"cet": 0, "collins": 1, "unknown": 2}
    files.sort(key=lambda path: ordered_roles.get(inspections[path].role, 9))

    records: dict[str, WordRecord] = {}
    warnings: list[str] = []

    for path in files:
        inspection = inspections[path]
        definitions = read_definitions(path, inspection)
        for word, raw in definitions.items():
            record = records.get(word)
            if record is None:
                record = WordRecord(word=word, batch=batch)
                records[word] = record
            if inspection.role == "collins":
                record.collins_definition_raw = raw
                record.collins_senses = parse_collins_senses(raw)
                record.source_files["collins"] = path.name
            else:
                record.cet_definition_raw = raw
                record.source_files["cet"] = path.name

    for record in records.values():
        record.examples = parse_examples(
            record.cet_definition_raw, record.collins_definition_raw
        )
        if not record.cet_definition_raw:
            warnings.append(f"{record.word}: 缺少四六级释义")
        if not record.collins_senses:
            warnings.append(f"{record.word}: 缺少科林斯义项")
        if not record.examples:
            warnings.append(f"{record.word}: 没有可用真题例句")

    return list(records.values()), warnings
