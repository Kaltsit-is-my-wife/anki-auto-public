from __future__ import annotations

from pathlib import Path

from anki_auto.deferred import (
    is_open,
    load_queue,
    open_words,
    resolve_entry,
    save_queue,
    upsert_entry,
)
from anki_auto.models import (
    BlockedExample,
    DeferredEntry,
    DeferredQueue,
    WordRecord,
)
from anki_auto.planner import build_plan


def test_queue_roundtrip_and_resolve(tmp_path: Path):
    path = tmp_path / "deferred.json"
    queue = load_queue(path)
    assert queue.words == []

    upsert_entry(
        queue,
        word="metric",
        batch="2026-11-28",
        reason="no_clean_example",
        blocked_by=[
            BlockedExample(
                example_id="ex_0001", owner_word="merit", owner_batch="2026-11-21"
            )
        ],
        available_candidates=["ex_0004"],
        note="wait for a clean example",
        today="2026-11-28",
    )
    save_queue(path, queue)

    loaded = load_queue(path)
    assert is_open(loaded, "metric")
    assert open_words(loaded) == {"metric"}
    assert resolve_entry(
        loaded,
        word="metric",
        batch="2026-12-05",
        card_id="2026-12-05:metric:primary",
        today="2026-12-05",
    )
    assert not is_open(loaded, "metric")
    assert loaded.words[0].resolved_in == "2026-12-05"

    save_queue(path, loaded)
    assert load_queue(path).words[0].status == "resolved"


def test_reopening_a_resolved_entry():
    queue = DeferredQueue()
    upsert_entry(queue, word="alpha", batch="b1", reason="old", today="2026-01-01")
    resolve_entry(queue, word="alpha", batch="b2", card_id="card", today="2026-02-01")
    upsert_entry(queue, word="alpha", batch="b3", reason="new", today="2026-03-01")

    entry = queue.words[0]
    assert entry.status == "open"
    assert entry.deferred_from == "b3"
    assert entry.resolved_in is None
    assert entry.resolved_card_id is None


def test_plan_marks_deferred_revisits_and_waiting():
    records = [WordRecord(word="alpha", batch="2026-02-01")]
    queue = DeferredQueue(
        words=[
            DeferredEntry(word="alpha", deferred_from="2026-01-01"),
            DeferredEntry(word="beta", deferred_from="2026-01-01"),
        ]
    )
    plan = build_plan(records, [], "2026-02-01", deferred_queue=queue)

    assert plan.deferred_revisits == ["alpha"]
    assert plan.deferred_waiting == ["beta"]
    assert "延迟队列" in plan.words[0].note
