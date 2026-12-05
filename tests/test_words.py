from __future__ import annotations

from pathlib import Path

import pytest

from anki_auto.wordlist import (
    WordListError,
    infer_batch_from_path,
    read_word_csv,
)


def test_read_word_csv_with_header(tmp_path: Path):
    path = tmp_path / "待导出DE_2026-12-05_纯单词.csv"
    path.write_bytes(
        "﻿#,单词\n1,whale\n2,perpetuate\n3,whale\n".encode()
    )

    assert read_word_csv(path) == ["whale", "perpetuate"]


def test_read_word_csv_single_column_without_header(tmp_path: Path):
    path = tmp_path / "words.csv"
    path.write_text("alpha\n\nbeta\n", encoding="utf-8")

    assert read_word_csv(path) == ["alpha", "beta"]


def test_read_word_csv_rejects_multicolumn_without_word_header(tmp_path: Path):
    path = tmp_path / "words.csv"
    path.write_text("1,alpha\n2,beta\n", encoding="utf-8")

    with pytest.raises(WordListError, match="单词列"):
        read_word_csv(path)


def test_infer_batch_from_word_csv_name():
    assert (
        infer_batch_from_path(Path("待导出DE_2026-12-05_纯单词.csv"))
        == "2026-12-05"
    )
    with pytest.raises(WordListError, match="批次"):
        infer_batch_from_path(Path("words.csv"))
