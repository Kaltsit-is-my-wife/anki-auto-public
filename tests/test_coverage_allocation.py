from __future__ import annotations

from anki_auto.examples import front_key
from anki_auto.models import Example, Plan, WordRecord
from anki_auto.planner import build_candidates

BATCH = "2026-01-01"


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


def _record(word: str, examples: list[Example]) -> WordRecord:
    return WordRecord(word=word, batch=BATCH, examples=examples)


def _plan(words: list[str]) -> Plan:
    return Plan(
        batch=BATCH,
        input_words=len(words),
        new_words=words,
        processed_words=[],
        words=[],
    )


def _selected_ids(result, word: str) -> list[str]:
    item = next(entry for entry in result.words if entry.word == word)
    return [candidate.example_id for candidate in item.candidates]


def test_shared_example_goes_to_the_word_with_fewer_alternatives():
    shared = "Both alpha and beta appear in this shared sentence."
    records = [
        _record(
            "alpha",
            [
                _example(1, "An alpha-only sentence with enough context."),
                _example(2, "Another alpha-only sentence with enough context."),
                _example(3, "A third alpha-only sentence with enough context."),
                _example(4, shared),
            ],
        ),
        _record(
            "beta",
            [
                _example(1, "A beta-only sentence with enough context."),
                _example(2, shared),
            ],
        ),
    ]

    result = build_candidates(records, _plan(["alpha", "beta"]), [], [], limit=2)

    assert _selected_ids(result, "beta") == ["ex_0001", "ex_0002"]
    assert _selected_ids(result, "alpha") == ["ex_0001", "ex_0002"]

    alpha = next(entry for entry in result.words if entry.word == "alpha")
    shared_exclusion = next(
        item for item in alpha.excluded if item.example_id == "ex_0004"
    )
    assert shared_exclusion.reason == "shared_not_needed"

    selected_fronts = {
        front_key(candidate.en)
        for item in result.words
        for candidate in item.candidates
    }
    selected_count = sum(len(item.candidates) for item in result.words)
    assert len(selected_fronts) == selected_count


def test_two_needy_words_split_shared_examples_deterministically():
    shared_one = "Both alpha and beta appear in the first shared sentence."
    shared_two = "Alpha and beta also appear in the second shared sentence."
    records = [
        _record("alpha", [_example(1, shared_one), _example(2, shared_two)]),
        _record("beta", [_example(1, shared_one), _example(2, shared_two)]),
    ]

    result = build_candidates(records, _plan(["alpha", "beta"]), [], [], limit=1)

    assert _selected_ids(result, "alpha") == ["ex_0001"]
    assert _selected_ids(result, "beta") == ["ex_0002"]

    beta = next(entry for entry in result.words if entry.word == "beta")
    allocated = next(item for item in beta.excluded if item.example_id == "ex_0001")
    assert allocated.reason == "allocated_to_other_word"
    assert allocated.owner_word == "alpha"
    assert allocated.owner_batch == BATCH


def test_word_with_enough_exclusive_examples_does_not_claim_shared():
    shared = "Both alpha and beta appear in this shared sentence."
    records = [
        _record(
            "alpha",
            [
                _example(1, "An alpha-only sentence with enough context."),
                _example(2, "Another alpha-only sentence with enough context."),
                _example(3, shared),
            ],
        ),
        _record("beta", [_example(1, shared)]),
    ]

    result = build_candidates(records, _plan(["alpha", "beta"]), [], [], limit=1)

    assert _selected_ids(result, "alpha") == ["ex_0001"]
    assert _selected_ids(result, "beta") == ["ex_0001"]
    alpha = next(entry for entry in result.words if entry.word == "alpha")
    lost = next(item for item in alpha.excluded if item.example_id == "ex_0003")
    assert lost.reason == "shared_not_needed"
