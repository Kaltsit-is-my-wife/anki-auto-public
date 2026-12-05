from __future__ import annotations

from anki_auto.corpus.adapters.longman import (
    LONGMAN_SOURCE,
    parse_longman_examples,
)
from anki_auto.corpus.registry import role_for
from anki_auto.models import Example, Plan, WordRecord
from anki_auto.planner import build_candidates

BATCH = "2026-01-01"


def _example(example_id: str, source: str, en: str, zh: str) -> Example:
    return Example(
        example_id=example_id,
        source=source,
        priority=10,
        year=2020,
        en=en,
        zh=zh,
        ordinal=1,
    )


def test_longman_parser_only_keeps_bilingual_examples():
    html = (
        '<span class="example"><expen>They reneged on a pledge.</expen>'
        "<expcn>他们违背了承诺。</expcn></span>"
        '<span class="example"><expen>English only.</expen></span>'
        '<ul class="exas"><li>Corpus example only.</li></ul>'
    )

    examples = parse_longman_examples(html)

    assert len(examples) == 1
    assert examples[0].source == LONGMAN_SOURCE
    assert examples[0].en == "They reneged on a pledge."
    assert examples[0].zh == "他们违背了承诺。"
    assert examples[0].example_id == "longman:ex_0001"


def test_longman_role_is_explicit_fallback():
    assert role_for("longman", "mdx") == "fallback"
    assert role_for("cet", "eudic") == "cet"
    assert role_for("collins", "mdx") == "collins"


def test_planner_uses_fallback_only_when_primary_is_empty():
    fallback = _example(
        "longman:ex_0001",
        LONGMAN_SOURCE,
        "They reneged on a pledge.",
        "他们违背了承诺。",
    )
    no_primary = WordRecord(
        word="renege",
        batch=BATCH,
        fallback_examples=[fallback],
    )
    plan = Plan(
        batch=BATCH,
        input_words=1,
        new_words=["renege"],
        processed_words=[],
        words=[],
    )

    result = build_candidates([no_primary], plan, [], [])
    item = result.words[0]

    assert item.fallback_used is True
    assert item.fallback_source == LONGMAN_SOURCE
    assert [candidate.example_id for candidate in item.candidates] == [
        "longman:ex_0001"
    ]


def test_planner_does_not_use_fallback_when_cet_has_candidate():
    primary = _example(
        "ex_0001",
        "2020年考研英语一、阅读",
        "This renege example is not real.",
        "这是一个测试例句。",
    )
    fallback = _example(
        "longman:ex_0001",
        LONGMAN_SOURCE,
        "They reneged on a pledge.",
        "他们违背了承诺。",
    )
    record = WordRecord(
        word="renege",
        batch=BATCH,
        examples=[primary],
        fallback_examples=[fallback],
    )
    plan = Plan(
        batch=BATCH,
        input_words=1,
        new_words=["renege"],
        processed_words=[],
        words=[],
    )

    result = build_candidates([record], plan, [], [])
    item = result.words[0]

    assert item.fallback_used is False
    assert [candidate.example_id for candidate in item.candidates] == ["ex_0001"]
