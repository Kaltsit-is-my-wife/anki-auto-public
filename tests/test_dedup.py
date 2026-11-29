from __future__ import annotations

from anki_auto.dedup import (
    find_cross_batch_duplicates,
    find_duplicate_fronts,
    master_front_keys,
)
from anki_auto.models import MasterRecord


def test_batch_duplicate_detection():
    pairs = [
        ("alpha", "The same sentence appears here."),
        ("beta", "The same sentence appears here."),
        ("gamma", "A different sentence appears here."),
    ]
    duplicates = find_duplicate_fronts(pairs)
    assert len(duplicates) == 1
    assert sorted(next(iter(duplicates.values()))) == ["alpha", "beta"]


def test_cross_batch_duplicate_ignores_quote_style():
    master = [
        MasterRecord(
            word="discrimination",
            batch="2026-10-24",
            type="常规",
            front_en='The law violates the "equal protection" guarantee.',
        )
    ]
    pairs = [("constitutional", "The law violates the “equal protection” guarantee.")]
    duplicates = find_cross_batch_duplicates(pairs, master_front_keys(master))
    assert len(duplicates) == 1


def test_no_cross_batch_duplicate_for_new_sentence():
    master = [MasterRecord(word="alpha", batch="2026-10-24", type="常规", front_en="Old sentence.")]
    pairs = [("beta", "A brand new sentence.")]
    assert find_cross_batch_duplicates(pairs, master_front_keys(master)) == []
