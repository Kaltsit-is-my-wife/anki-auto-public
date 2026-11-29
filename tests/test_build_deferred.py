from __future__ import annotations

import argparse
from pathlib import Path

from anki_auto.cli import cmd_build
from anki_auto.config import Settings
from anki_auto.deferred import load_queue, save_queue, upsert_entry
from anki_auto.models import (
    AcceptedCard,
    AcceptedFile,
    CandidateExample,
    CandidatesFile,
    DeferredQueue,
    Plan,
    WordCandidates,
)

BATCH = "2026-01-01"


def _candidate(word: str, english: str, chinese: str) -> CandidateExample:
    return CandidateExample(
        example_id="ex_0001",
        source="2020年考研英语一、阅读",
        priority=1,
        year=2020,
        en=english,
        zh=chinese,
        ordinal=1,
    )


def test_deferred_card_is_appended_last_and_queue_is_resolved(tmp_path: Path):
    settings = Settings(
        project_root=tmp_path,
        master_path=tmp_path / "master.csv",
        deferred_path=tmp_path / "deferred.json",
        raw_root=tmp_path / "raw",
        accepted_root=tmp_path / "accepted",
        runs_root=tmp_path / "runs",
        out_root=tmp_path / "out",
    )
    runs = settings.runs_dir(BATCH)
    runs.mkdir(parents=True)

    candidates = CandidatesFile(
        batch=BATCH,
        words=[
            WordCandidates(
                word="beta",
                candidates=[_candidate("beta", "This beta sentence is long enough.", "贝塔。")],
            ),
            WordCandidates(
                word="alpha",
                candidates=[
                    _candidate("alpha", "This alpha sentence is long enough.", "阿尔法。")
                ],
            ),
        ],
    )
    (runs / "candidates.json").write_text(
        candidates.model_dump_json(indent=2), encoding="utf-8"
    )
    plan = Plan(
        batch=BATCH,
        input_words=2,
        new_words=["beta", "alpha"],
        processed_words=[],
        words=[],
    )
    (runs / "plan.json").write_text(plan.model_dump_json(indent=2), encoding="utf-8")

    accepted = AcceptedFile(
        batch=BATCH,
        cards=[
            AcceptedCard(
                card_id=f"{BATCH}:alpha:primary",
                batch=BATCH,
                word="alpha",
                type="primary",
                example_id="ex_0001",
                meaning="n. 阿尔法",
            ),
            AcceptedCard(
                card_id=f"{BATCH}:beta:primary",
                batch=BATCH,
                word="beta",
                type="primary",
                example_id="ex_0001",
                meaning="n. 贝塔",
            ),
        ],
    )
    accepted_path = settings.accepted_path(BATCH)
    accepted_path.parent.mkdir(parents=True)
    accepted_path.write_text(accepted.model_dump_json(indent=2), encoding="utf-8")

    queue = DeferredQueue()
    upsert_entry(
        queue, word="alpha", batch="2025-12-01", reason="no_clean_example"
    )
    save_queue(settings.deferred_path, queue)

    code = cmd_build(
        argparse.Namespace(batch=BATCH, accepted=str(accepted_path), out=None),
        settings,
    )
    assert code == 0

    out_path = settings.out_dir(BATCH) / f"Anki真题词汇卡_{BATCH}_例句版.txt"
    lines = out_path.read_text(encoding="utf-8").splitlines()
    assert "beta" in lines[2]
    assert "alpha" in lines[3]

    loaded = load_queue(settings.deferred_path)
    assert loaded.words[0].status == "resolved"
    assert loaded.words[0].resolved_in == BATCH
    assert loaded.words[0].resolved_card_id == f"{BATCH}:alpha:primary"
