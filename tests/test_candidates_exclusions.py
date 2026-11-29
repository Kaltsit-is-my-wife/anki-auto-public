from __future__ import annotations

from anki_auto.models import Example, MasterRecord, Plan, WordRecord
from anki_auto.planner import build_candidates


def _example(number: int, english: str) -> Example:
    return Example(
        example_id=f"ex_{number:04d}",
        source="2020年考研英语一、阅读",
        priority=1,
        year=2020,
        en=english,
        zh="译文。",
        ordinal=number,
    )


def test_exclusion_reasons_are_recorded():
    records = [
        WordRecord(
            word="alpha",
            batch="2026-01-01",
            examples=[
                _example(1, "A good alpha sentence with enough context."),
                _example(2, "A forbidden alpha sentence that hits the skip rule."),
                _example(3, "Nothing relevant in this sentence."),
                _example(
                    4, "Another alpha sentence that is already in the master table."
                ),
                _example(5, "A second alpha sentence for the over-limit check."),
            ],
        )
    ]
    plan = Plan(
        batch="2026-01-01",
        input_words=1,
        new_words=["alpha"],
        processed_words=[],
        words=[],
    )
    master = [
        MasterRecord(
            word="beta",
            batch="2025-01-01",
            type="常规",
            front_en="Another alpha sentence that is already in the master table.",
        )
    ]
    rules = [{"word": "alpha", "contains": "forbidden", "reason": "历史黑名单"}]

    result = build_candidates(records, plan, master, rules, limit=1)
    word = result.words[0]
    assert [candidate.example_id for candidate in word.candidates] == ["ex_0001"]

    reasons = {item.example_id: item.reason for item in word.excluded}
    assert reasons == {
        "ex_0002": "skip_rule",
        "ex_0003": "not_usable_after_truncation",
        "ex_0004": "cross_batch_duplicate",
        "ex_0005": "over_limit",
    }
    owner = next(item for item in word.excluded if item.example_id == "ex_0004")
    assert owner.owner_word == "beta"
    assert owner.owner_batch == "2025-01-01"
    skip = next(item for item in word.excluded if item.example_id == "ex_0002")
    assert skip.detail == "历史黑名单"


def test_empty_english_is_recorded():
    records = [
        WordRecord(
            word="alpha",
            batch="2026-01-01",
            examples=[_example(1, ""), _example(2, "A valid alpha sentence here.")],
        )
    ]
    plan = Plan(
        batch="2026-01-01",
        input_words=1,
        new_words=["alpha"],
        processed_words=[],
        words=[],
    )
    result = build_candidates(records, plan, [], [], limit=5)
    reasons = {item.reason for item in result.words[0].excluded}
    assert "empty_english" in reasons
