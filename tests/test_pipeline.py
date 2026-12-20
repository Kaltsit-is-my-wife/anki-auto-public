from __future__ import annotations

import csv
from pathlib import Path

from anki_auto.card_builder import render_cards_text
from anki_auto.cli import _build_cards
from anki_auto.config import Settings
from anki_auto.eudic_parser import build_records
from anki_auto.models import AcceptedCard, AcceptedFile, MasterRecord
from anki_auto.planner import build_candidates, build_plan
from anki_auto.services.stages import pairs_from_cards_file
from anki_auto.validators import validate_text

BATCH = "2026-01-01"


def _write_csv(path: Path, header: list[str], rows: list[list[str]]) -> Path:
    with open(path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)
    return path


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        project_root=tmp_path,
        master_path=tmp_path / "master.csv",
        deferred_path=tmp_path / "deferred.json",
        raw_root=tmp_path / "raw",
        accepted_root=tmp_path / "accepted",
        runs_root=tmp_path / "runs",
        out_root=tmp_path / "out",
    )


def _prepare(tmp_path: Path):
    raw = tmp_path / "raw"
    raw.mkdir()
    _write_csv(
        raw / f"batch_{BATCH}_四六级.csv",
        ["#", "单词", "释义"],
        [
            [
                "1",
                "alpha",
                'media_title="2020年考研英语一、阅读"> This alpha sentence is long enough to use. 阿尔法句子。',
            ],
            [
                "2",
                "beta",
                'media_title="2019年考研英语一、阅读"> This beta sentence is also long enough. 贝塔句子。',
            ],
        ],
    )
    _write_csv(
        raw / f"batch_{BATCH}_科林斯.csv",
        ["#", "单词", "释义"],
        [
            ["1", "alpha", "alpha ★★★ 1 [N-COUNT] 阿尔法；A test."],
            ["2", "beta", "beta ★★★ 1 [N-COUNT] 贝塔；A test."],
        ],
    )

    records, _ = build_records(BATCH, raw)
    master = [
        MasterRecord(word="beta", batch="2025-12-01", type="常规", front_en="An old beta sentence.")
    ]
    plan = build_plan(records, master, BATCH)
    candidates = build_candidates(records, plan, master, [])
    return plan, candidates


def _accepted(*cards: AcceptedCard) -> AcceptedFile:
    return AcceptedFile(batch=BATCH, cards=list(cards))


def _card(**overrides) -> AcceptedCard:
    payload = {
        "card_id": f"{BATCH}:alpha:primary",
        "batch": BATCH,
        "word": "alpha",
        "type": "primary",
        "example_id": "ex_0001",
        "meaning": "n. 阿尔法",
    }
    payload.update(overrides)
    return AcceptedCard(**payload)


def test_end_to_end_build_and_validate(tmp_path: Path):
    plan, candidates = _prepare(tmp_path)
    assert plan.new_words == ["alpha"]
    assert plan.processed_words == ["beta"]

    cards, errors, _ = _build_cards(_accepted(_card()), candidates, plan, _settings(tmp_path))
    assert errors == []
    assert len(cards) == 1

    text = render_cards_text(cards)
    result = validate_text(text)
    assert result.ok, result.errors
    assert "alpha" in text
    assert "<span style='color:blue'><b>alpha</b></span>" in text


def test_primary_card_gets_generation_date_only_in_txt(tmp_path: Path):
    plan, candidates = _prepare(tmp_path)
    cards, errors, _ = _build_cards(_accepted(_card()), candidates, plan, _settings(tmp_path))
    assert errors == []

    assert cards[0].front.endswith("[2026-01-01]")
    assert cards[0].front_en_plain == "This alpha sentence is long enough to use."
    assert "[2026-01-01]" not in cards[0].front_en_plain

    out_path = tmp_path / "cards.txt"
    out_path.write_text(render_cards_text(cards), encoding="utf-8")
    pairs = pairs_from_cards_file(out_path)
    assert pairs[0][1] == "This alpha sentence is long enough to use."
    assert "[2026-01-01]" not in pairs[0][1]


def test_build_is_deterministic(tmp_path: Path):
    plan, candidates = _prepare(tmp_path)
    settings = _settings(tmp_path)
    first, _, _ = _build_cards(_accepted(_card()), candidates, plan, settings)
    second, _, _ = _build_cards(_accepted(_card()), candidates, plan, settings)
    assert render_cards_text(first) == render_cards_text(second)


def test_supplement_cannot_reuse_primary_example(tmp_path: Path):
    plan, candidates = _prepare(tmp_path)
    accepted = _accepted(
        _card(),
        _card(
            card_id=f"{BATCH}:alpha:supplement",
            type="supplement",
            meaning="n. 常见义",
        ),
    )
    _, errors, _ = _build_cards(accepted, candidates, plan, _settings(tmp_path))
    assert any("同一例句" in error for error in errors)


def test_old_word_rejected(tmp_path: Path):
    plan, candidates = _prepare(tmp_path)
    accepted = _accepted(
        _card(
            card_id=f"{BATCH}:beta:primary",
            word="beta",
            example_id="ex_0001",
            meaning="n. 贝塔",
        )
    )
    _, errors, _ = _build_cards(accepted, candidates, plan, _settings(tmp_path))
    assert any("老词" in error for error in errors)


def test_missing_example_id_rejected(tmp_path: Path):
    plan, candidates = _prepare(tmp_path)
    accepted = _accepted(_card(example_id="ex_9999"))
    _, errors, _ = _build_cards(accepted, candidates, plan, _settings(tmp_path))
    assert any("不在候选中" in error for error in errors)


def test_fallback_card(tmp_path: Path):
    plan, candidates = _prepare(tmp_path)
    accepted = _accepted(
        _card(card_id=f"{BATCH}:alpha:fallback", type="fallback", example_id=None)
    )
    cards, errors, _ = _build_cards(accepted, candidates, plan, _settings(tmp_path))
    assert errors == []
    assert cards[0].front == "<span style='color:blue'><b>alpha</b></span>"
    assert "<br>" not in cards[0].back
