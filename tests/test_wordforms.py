from __future__ import annotations

import pytest

from anki_auto.wordforms import find_highlight, make_forms, same_wordform


@pytest.mark.parametrize(
    ("english", "word", "expected"),
    [
        ("She committed a serious crime.", "commit", "committed"),
        ("They are committing to the plan.", "commit", "committing"),
        ("The curricula were revised.", "curriculum", "curricula"),
        ("The curricula were revised.", "curricula", "curricula"),
        ("He had borne the burden.", "bear", "borne"),
        ("The car overtaken by us was red.", "overtake", "overtaken"),
        ("The laymen were confused.", "layman", "laymen"),
        ("She studies linguistics.", "study", "studies"),
        ("Studies have shown this.", "study", "Studies"),
        ("The solution was ABSURD.", "absurd", "ABSURD"),
    ],
)
def test_find_highlight_variants(english: str, word: str, expected: str):
    hit = find_highlight(english, word)
    assert hit is not None
    assert hit[0] == expected


def test_no_match_returns_none():
    assert find_highlight("Nothing relevant here.", "marshal") is None


def test_word_boundary_respected():
    assert find_highlight("The category scattered.", "cat") is None


def test_make_forms_is_lowercase_and_deterministic():
    forms = make_forms("Commit")
    assert "commit" in forms
    assert "committed" in forms
    assert "committing" in forms
    assert forms == make_forms("commit")


def test_same_wordform():
    assert same_wordform("Metrics", "metric")
    assert not same_wordform("metric", "metrics")
