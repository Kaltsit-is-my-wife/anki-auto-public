from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

from anki_auto.cli.commands.lookup import cmd_lookup
from anki_auto.config import Settings
from anki_auto.corpus.lookup import lookup_word, record_from_lookup
from anki_auto.corpus.models import entry_hash, normalize_word
from anki_auto.corpus.store import create_schema
from anki_auto.models import Example, Plan, WordRecord
from anki_auto.planner import build_candidates

CET_HTML = (
    '<div class="lj_item" media_title="2017 年 12 月英语四级、阅读">'
    '<p class="line">An <hl>implicit</hl> warning.</p>'
    '<p class="exp">一个隐含的警告。</p></div>'
    '<div class="lj_item" media_title="2020 年 12 月英语六级、阅读">'
    '<p class="line">Implicit gender bias is the topic.</p>'
    '<p class="exp">隐性性别偏见是主题。</p></div>'
)
COLLINS_HTML = (
    "<p>implicit 1 [ADJ-GRADED 能被修饰的形容词] 不言明的;含蓄的； "
    "2 [ADJ] 内含的;固有的；</p>"
)


def _settings(tmp_path: Path) -> Settings:
    home = tmp_path / "home"
    (home / "data" / "master").mkdir(parents=True)
    (home / "data" / "master" / "master.csv").write_text(
        "word,batch,type,meaning,front_en,translation,source_file\n",
        encoding="utf-8",
    )
    return Settings.for_home(home)


def _write_corpus(settings: Settings, *, with_master: bool = False) -> None:
    settings.corpus_path.parent.mkdir(parents=True)
    conn = sqlite3.connect(settings.corpus_path)
    create_schema(conn)
    conn.executemany(
        "INSERT INTO dictionaries(dict_id, display_name, format, priority, "
        "enabled, source_hash, entry_count, parser_version, built_at) "
        "VALUES(?,?,?,?,?,?,?,?,?)",
        [
            ("cet", "CET", "eudic", 10, 1, "sha-cet", 2, "test", "now"),
            ("collins", "Collins", "mdx", 20, 1, "sha-collins", 1, "test", "now"),
        ],
    )
    conn.executemany(
        "INSERT INTO entries(dict_id, word, word_norm, entry_html, entry_hash) "
        "VALUES(?,?,?,?,?)",
        [
            (
                "cet",
                "implicit",
                normalize_word("implicit"),
                CET_HTML,
                entry_hash(CET_HTML),
            ),
            (
                "cet",
                "curriculum",
                normalize_word("curriculum"),
                CET_HTML,
                entry_hash(CET_HTML),
            ),
            (
                "collins",
                "implicit",
                normalize_word("implicit"),
                COLLINS_HTML,
                entry_hash(COLLINS_HTML),
            ),
        ],
    )
    conn.execute(
        "INSERT INTO meta(key, value) VALUES(?, ?)", ("schema_version", "1")
    )
    conn.commit()
    conn.close()
    if with_master:
        (settings.master_path).write_text(
            "word,batch,type,meaning,front_en,translation,source_file\n"
            "implicit,2026-01-01,primary,adj. 隐含的,old front,旧译文,old.csv\n",
            encoding="utf-8",
        )


def test_lookup_returns_cet_examples_and_collins_senses(tmp_path: Path):
    settings = _settings(tmp_path)
    _write_corpus(settings)

    result = lookup_word(settings, "implicit")

    assert result.found is True
    assert result.matched_word == "implicit"
    assert len(result.cet_examples) == 2
    assert len(result.collins_senses) == 2
    assert {item.source for item in result.cet_examples} == {
        "2017 年 12 月英语四级、阅读",
        "2020 年 12 月英语六级、阅读",
    }
    assert result.collins_senses[0].zh == "不言明的;含蓄的"
    assert result.master_records == []


def test_lookup_uses_conservative_plural_fallback(tmp_path: Path):
    settings = _settings(tmp_path)
    _write_corpus(settings)

    result = lookup_word(settings, "curricula")

    assert result.found is True
    assert result.matched_word == "curriculum"
    assert "matched_variant:curriculum" in result.notes
    assert len(result.cet_examples) == 2


def test_lookup_reports_master_record(tmp_path: Path):
    settings = _settings(tmp_path)
    _write_corpus(settings, with_master=True)

    result = lookup_word(settings, "implicit")

    assert result.found is True
    assert len(result.master_records) == 1
    assert "master_exists" in result.notes


def test_lookup_missing_word(tmp_path: Path):
    settings = _settings(tmp_path)
    _write_corpus(settings)

    result = lookup_word(settings, "missing")

    assert result.found is False
    assert "not_in_corpus" in result.notes


def test_record_from_lookup_reuses_word_record_shape(tmp_path: Path):
    settings = _settings(tmp_path)
    _write_corpus(settings)
    result = lookup_word(settings, "implicit")

    record = record_from_lookup(result, batch="2026-01-01-lookup")

    assert record is not None
    assert record.word == "implicit"
    assert len(record.examples) == 2
    assert len(record.collins_senses) == 2
    assert record.batch == "2026-01-01-lookup"


def test_build_candidates_without_limit_keeps_all_examples():
    examples = [
        Example(
            example_id=f"ex_{index:04d}",
            source="2020 年考研英语一、阅读",
            priority=1,
            year=2020,
            en=f"Alpha sentence number {index} is long enough.",
            zh=f"第 {index} 句。",
            ordinal=index,
        )
        for index in range(1, 8)
    ]
    record = WordRecord(word="alpha", batch="2026-01-01", examples=examples)
    plan = Plan(
        batch="2026-01-01",
        input_words=1,
        new_words=["alpha"],
        processed_words=[],
        words=[],
    )

    result = build_candidates([record], plan, [], [], limit=None)

    assert len(result.words[0].candidates) == 7
    assert not any(item.reason == "over_limit" for item in result.words[0].excluded)


def test_lookup_cli_json(tmp_path: Path, capsys):
    settings = _settings(tmp_path)
    _write_corpus(settings)

    code = cmd_lookup(
        argparse.Namespace(word="implicit", json=True),
        settings,
    )

    assert code == 0
    data = json.loads(capsys.readouterr().out)
    assert data["word"] == "implicit"
    assert len(data["cet_examples"]) == 2
    assert len(data["collins_senses"]) == 2
