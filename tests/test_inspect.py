from __future__ import annotations

import csv
from pathlib import Path

import pytest

from anki_auto.eudic_parser import (
    build_records,
    inspect_file,
    parse_collins_senses,
    read_definitions,
)


def _write_csv(path: Path, header: list[str], rows: list[list[str]]) -> Path:
    with open(path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)
    return path


@pytest.mark.parametrize(
    ("header", "row", "word_column", "definition_column"),
    [
        (["#", "单词", "星标", "音标", "释义", "笔记"], ["1", "alpha", "★", "/x/", "d1", ""], 1, 4),
        (["#", "单词", "释义", "笔记"], ["1", "alpha", "d1", ""], 1, 2),
        (["#", "单词", "星标", "释义", "笔记"], ["1", "alpha", "★", "d1", ""], 1, 3),
        (["#", "单词", "释义"], ["1", "alpha", "d1"], 1, 2),
    ],
)
def test_header_driven_columns(
    tmp_path: Path, header: list[str], row: list[str], word_column: int, definition_column: int
):
    path = _write_csv(tmp_path / "x_四六级.csv", header, [row])
    inspection = inspect_file(path)
    assert inspection.ok
    assert inspection.word_column == word_column
    assert inspection.definition_column == definition_column
    assert inspection.unique_words == 1


def test_unknown_header_falls_back_with_warning(tmp_path: Path):
    path = _write_csv(tmp_path / "x.csv", ["a", "b", "c", "d"], [["1", "alpha", "d1", ""]])
    inspection = inspect_file(path)
    assert inspection.word_column == 1
    assert inspection.definition_column == 2
    assert any("回退" in warning for warning in inspection.warnings)


def test_inconsistent_row_lengths_fail(tmp_path: Path):
    path = _write_csv(
        tmp_path / "x_四六级.csv",
        ["#", "单词", "释义", "笔记"],
        [["1", "alpha", "d1", ""], ["2", "beta"]],
    )
    inspection = inspect_file(path)
    assert not inspection.ok
    assert any("列数不一致" in warning for warning in inspection.warnings)


def test_duplicate_words_last_wins(tmp_path: Path):
    path = _write_csv(
        tmp_path / "x_四六级.csv",
        ["#", "单词", "释义"],
        [["1", "alpha", "old"], ["2", "alpha", "new"]],
    )
    inspection = inspect_file(path)
    assert inspection.duplicate_words == ["alpha"]
    definitions = read_definitions(path, inspection)
    assert definitions["alpha"] == "new"


def test_media_title_and_collins_markers_detected(tmp_path: Path):
    path = _write_csv(
        tmp_path / "x_科林斯.csv",
        ["#", "单词", "释义"],
        [["1", "alpha", 'alpha ★★★ 1 [N-COUNT] 阿尔法；media_title="2020年考研英语一"> A sentence. 句子。']],
    )
    inspection = inspect_file(path)
    assert inspection.has_media_title
    assert inspection.has_collins_markers


def test_build_records_merges_sources_and_examples(tmp_path: Path):
    _write_csv(
        tmp_path / "batch_2026-01-01_四六级.csv",
        ["#", "单词", "释义"],
        [
            [
                "1",
                "alpha",
                'media_title="2020年考研英语一、阅读"> This alpha sentence is long enough. 阿尔法句子。',
            ]
        ],
    )
    _write_csv(
        tmp_path / "batch_2026-01-01_科林斯.csv",
        ["#", "单词", "释义"],
        [["1", "alpha", "alpha ★★★ 1 [N-COUNT] 阿尔法；A test."]],
    )
    records, warnings = build_records("2026-01-01", tmp_path)
    assert len(records) == 1
    record = records[0]
    assert record.cet_definition_raw
    assert record.collins_senses[0].zh == "阿尔法"
    assert len(record.examples) == 1
    assert record.examples[0].en == "This alpha sentence is long enough."
    assert warnings == []


def test_parse_collins_see_also_keeps_real_meaning():
    senses = parse_collins_senses(
        "sacrifice ★★★ 1 [VERB] See also:self-sacrifice; 牺牲;舍弃;献出；If you sacrifice something."
    )
    assert senses[0].zh == "牺牲;舍弃;献出"
