from __future__ import annotations

import argparse
from pathlib import Path

import pytest

from anki_auto.cli import cmd_build, cmd_review
from anki_auto.config import Settings
from anki_auto.deferred import DeferredQueue
from anki_auto.models import (
    CandidateExample,
    CandidatesFile,
    DraftsFile,
    LLMDecision,
    ReviewDecision,
    Sense,
    WordCandidates,
    WordDraft,
)
from anki_auto.review import (
    ReviewError,
    accept_with_review,
    apply_decision,
    pending_items,
    record_decision,
    review_reasons,
    save_review,
    validate_review_decision,
)
from anki_auto.review_cli import run_interactive

BATCH = "2026-01-01"


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        project_root=tmp_path,
        master_path=tmp_path / "master.csv",
        deferred_path=tmp_path / "deferred.json",
        raw_root=tmp_path / "raw",
        accepted_root=tmp_path / "accepted",
        runs_root=tmp_path / "runs",
        out_root=tmp_path / "out",
        prompts_root=tmp_path / "prompts",
    )


def _candidate(example_id: str, english: str, chinese: str = "译文。") -> CandidateExample:
    return CandidateExample(
        example_id=example_id,
        source="2020年考研英语一、阅读",
        priority=1,
        year=2020,
        en=english,
        zh=chinese,
        ordinal=1,
    )


def _word_candidates(
    word: str = "alpha",
    ids: tuple[str, ...] = ("ex_0001",),
    *,
    flags: list[str] | None = None,
) -> WordCandidates:
    candidates = [
        _candidate(example_id, f"{word.title()} sentence {example_id} is long enough.")
        for example_id in ids
    ]
    if flags and candidates:
        candidates[0].flags = flags
    return WordCandidates(
        word=word,
        senses=[Sense(num=1, pos="N", zh="阿尔法")],
        candidates=candidates,
    )


def _decision(
    *,
    word: str = "alpha",
    recommendation: str = "create",
    primary_id: str | None = "ex_0001",
    meaning: str = "n. 阿尔法",
    confidence: str = "high",
    needs_review: bool = False,
    uncommon: bool = False,
    sup_action: str = "none",
    sup_id: str | None = None,
    sup_meaning: str | None = None,
    example_quality: str | None = None,
    target_usage_clarity: str | None = None,
    decoupled: bool | None = None,
    candidate_assessments: list[dict] | None = None,
) -> LLMDecision:
    primary: dict = {
        "example_id": primary_id,
        "meaning": meaning,
        "uncommon_sense": uncommon,
        "confidence": confidence,
        "needs_review": needs_review,
        "reason": "test",
    }
    if example_quality is not None:
        primary["example_quality"] = example_quality
    if target_usage_clarity is not None:
        primary["target_usage_clarity"] = target_usage_clarity
    if decoupled is not None:
        primary["decoupled"] = decoupled
    data: dict = {
        "word": word,
        "recommendation": recommendation,
        "primary": primary,
        "supplement": {
            "action": sup_action,
            "example_id": sup_id,
            "meaning": sup_meaning,
            "reason": "test supplement",
        },
    }
    if candidate_assessments is not None:
        data["candidate_assessments"] = candidate_assessments
    return LLMDecision.model_validate(data)


def _drafts(*word_drafts: WordDraft, model: str = "mock") -> DraftsFile:
    return DraftsFile(
        batch=BATCH,
        prompt_version="card_decision_v1",
        model=model,
        words=list(word_drafts),
    )


def _candidates(*words: WordCandidates) -> CandidatesFile:
    return CandidatesFile(batch=BATCH, words=list(words))


def _prepare(tmp_path: Path, *, draft: LLMDecision, item: WordCandidates):
    drafts = _drafts(WordDraft(word=item.word, decision=draft))
    candidates = _candidates(item)
    accepted, review, warnings = accept_with_review(
        BATCH, drafts, candidates, _settings(tmp_path), enabled=True
    )
    return drafts, candidates, accepted, review, warnings


def test_review_reasons_auto_accepts_safe_high_confidence():
    item = _word_candidates()
    assert review_reasons(WordDraft(word="alpha", decision=_decision()), item) == []


def test_review_reasons_route_risk_supplement_defer_and_low_confidence():
    risky = _word_candidates(flags=["possible_proper_noun"])
    reasons = review_reasons(WordDraft(word="alpha", decision=_decision()), risky)
    assert "risk_possible_proper_noun" in reasons

    supplement = _word_candidates(ids=("ex_0001", "ex_0002"))
    reasons = review_reasons(
        WordDraft(
            word="alpha",
            decision=_decision(sup_action="create", sup_id="ex_0002", sup_meaning="n. 常见义"),
        ),
        supplement,
    )
    assert "supplement_create" in reasons

    deferred = _word_candidates()
    reasons = review_reasons(
        WordDraft(
            word="alpha",
            decision=_decision(recommendation="defer", primary_id=None),
        ),
        deferred,
    )
    assert "defer" in reasons

    medium = _word_candidates()
    reasons = review_reasons(
        WordDraft(word="alpha", decision=_decision(confidence="medium")), medium
    )
    assert "confidence_medium" in reasons


def test_review_reasons_route_fallback_and_coupled_example():
    item = _word_candidates()
    fallback = _decision(
        recommendation="fallback",
        primary_id=None,
        meaning="n. 阿尔法",
        example_quality="poor",
    )
    reasons = review_reasons(WordDraft(word="alpha", decision=fallback), item)
    assert "fallback" in reasons

    coupled = _decision(example_quality="acceptable", decoupled=False)
    reasons = review_reasons(WordDraft(word="alpha", decision=coupled), item)
    assert "not_decoupled" in reasons


def test_accept_with_review_splits_auto_and_pending(tmp_path: Path):
    safe = WordCandidates(
        word="alpha",
        senses=[Sense(num=1, pos="N", zh="阿尔法")],
        candidates=[_candidate("ex_0001", "Alpha appears in this sentence today.")],
    )
    risky = WordCandidates(
        word="beta",
        senses=[Sense(num=1, pos="N", zh="贝塔")],
        candidates=[
            _candidate(
                "ex_0002",
                "Beta appears in this sentence today.",
                "贝塔。",
            )
        ],
    )
    drafts = _drafts(
        WordDraft(word="alpha", decision=_decision()),
        WordDraft(
            word="beta",
            decision=_decision(
                word="beta", primary_id="ex_0002", meaning="n. 贝塔", confidence="medium"
            ),
        ),
    )
    accepted, review, _ = accept_with_review(
        BATCH, drafts, _candidates(safe, risky), _settings(tmp_path), enabled=True
    )

    assert [card.word for card in accepted.cards] == ["alpha"]
    assert accepted.cards[0].review_status == "auto-accepted"
    assert [item.word for item in pending_items(review)] == ["beta"]
    assert review.auto_accepted == ["alpha"]


def test_fallback_requires_meaning():
    item = _word_candidates()
    draft = _decision(
        recommendation="fallback",
        primary_id=None,
        meaning="",
        example_quality="poor",
    )
    with pytest.raises(ReviewError):
        validate_review_decision(
            ReviewDecision(action="fallback"),
            draft,
            item,
        )


def test_approve_fallback_draft_creates_fallback_card(tmp_path: Path):
    item = _word_candidates()
    fallback = _decision(
        recommendation="fallback",
        primary_id=None,
        meaning="n. 阿尔法",
        example_quality="poor",
        candidate_assessments=[
            {
                "example_id": "ex_0001",
                "sense_fit": "strong",
                "clarity": "poor",
                "issues": ["fronted_structure"],
            }
        ],
    )
    drafts, candidates, accepted, review, _ = _prepare(
        tmp_path, draft=fallback, item=item
    )

    assert review.auto_accepted == []
    review_item = pending_items(review)[0]
    assert "fallback" in review_item.reasons

    cards, _ = apply_decision(
        batch=BATCH,
        item=review_item,
        drafts=drafts,
        candidates=candidates,
        accepted=accepted,
        queue=DeferredQueue(),
        decision=ReviewDecision(action="approve"),
    )

    assert len(cards) == 1
    card = cards[0]
    assert card.type == "fallback"
    assert card.example_id is None
    assert card.review_status == "approved"
    assert card.reviewed_by == "user"
    assert card.needs_review is False
    assert card.example_quality == "poor"
    assert card.candidate_assessments[0].example_id == "ex_0001"


def test_approve_review_card_is_approved(tmp_path: Path):
    item = _word_candidates()
    drafts, candidates, accepted, review, _ = _prepare(
        tmp_path, draft=_decision(needs_review=True), item=item
    )
    assert accepted.cards == []
    review_item = pending_items(review)[0]
    queue = DeferredQueue()

    record_decision(review, review_item, ReviewDecision(action="approve"))
    cards, _ = apply_decision(
        batch=BATCH,
        item=review_item,
        drafts=drafts,
        candidates=candidates,
        accepted=accepted,
        queue=queue,
    )

    assert len(cards) == 1
    assert cards[0].review_status == "approved"
    assert cards[0].reviewed_by == "user"
    assert cards[0].needs_review is False
    assert accepted.cards[0].card_id == f"{BATCH}:alpha:primary"


def test_approve_primary_drops_supplement(tmp_path: Path):
    item = _word_candidates(ids=("ex_0001", "ex_0002"))
    drafts, candidates, accepted, review, _ = _prepare(
        tmp_path,
        draft=_decision(
            sup_action="create",
            sup_id="ex_0002",
            sup_meaning="n. 补卡义",
        ),
        item=item,
    )
    review_item = pending_items(review)[0]
    queue = DeferredQueue()

    record_decision(review, review_item, ReviewDecision(action="approve_primary"))
    cards, warnings = apply_decision(
        batch=BATCH,
        item=review_item,
        drafts=drafts,
        candidates=candidates,
        accepted=accepted,
        queue=queue,
    )

    assert len(cards) == 1
    assert cards[0].type == "primary"
    assert cards[0].review_status == "overridden"
    assert cards[0].reviewed_by == "user"
    assert cards[0].human_override["action"] == "approve_primary"
    assert cards[0].human_override["dropped_supplement"]["example_id"] == "ex_0002"
    assert any("丢弃补卡" in warning for warning in warnings)
    assert [card.type for card in accepted.cards] == ["primary"]


def test_change_review_applies_selected_example(tmp_path: Path):
    item = _word_candidates(ids=("ex_0001", "ex_0002"))
    drafts, candidates, accepted, review, _ = _prepare(
        tmp_path, draft=_decision(needs_review=True), item=item
    )
    review_item = pending_items(review)[0]
    decision = ReviewDecision(
        action="change",
        primary_example_id="ex_0002",
        primary_meaning="n. 新义",
        comment="更清楚",
    )
    record_decision(review, review_item, decision)
    queue = DeferredQueue()
    cards, _ = apply_decision(
        batch=BATCH,
        item=review_item,
        drafts=drafts,
        candidates=candidates,
        accepted=accepted,
        queue=queue,
    )

    assert len(cards) == 1
    card = cards[0]
    assert card.example_id == "ex_0002"
    assert card.meaning == "n. 新义"
    assert card.review_status == "overridden"
    assert card.reviewed_by == "user"
    assert card.human_override["action"] == "change"
    assert card.human_override["old"]["example_id"] == "ex_0001"
    assert card.human_override["new"]["example_id"] == "ex_0002"
    assert accepted.cards[0].example_id == "ex_0002"


def test_fallback_review_creates_fallback_card(tmp_path: Path):
    item = _word_candidates()
    drafts, candidates, accepted, review, _ = _prepare(
        tmp_path, draft=_decision(needs_review=True), item=item
    )
    review_item = pending_items(review)[0]
    decision = ReviewDecision(action="fallback", primary_meaning="n. 兜底义", comment="例句差")
    record_decision(review, review_item, decision)
    queue = DeferredQueue()

    cards, _ = apply_decision(
        batch=BATCH,
        item=review_item,
        drafts=drafts,
        candidates=candidates,
        accepted=accepted,
        queue=queue,
    )

    assert len(cards) == 1
    card = cards[0]
    assert card.type == "fallback"
    assert card.example_id is None
    assert card.meaning == "n. 兜底义"
    assert card.review_status == "overridden"
    assert card.human_override["action"] == "fallback"


def test_defer_review_enqueues_and_skip_closes_queue(tmp_path: Path):
    item = _word_candidates()
    drafts, candidates, accepted, review, _ = _prepare(
        tmp_path, draft=_decision(needs_review=True), item=item
    )
    review_item = pending_items(review)[0]
    queue = DeferredQueue()

    record_decision(review, review_item, ReviewDecision(action="defer", comment="等例句"))
    cards, _ = apply_decision(
        batch=BATCH,
        item=review_item,
        drafts=drafts,
        candidates=candidates,
        accepted=accepted,
        queue=queue,
    )
    assert cards == []
    assert queue.words[0].word == "alpha"
    assert queue.words[0].reason == "review_defer"
    assert queue.words[0].status == "open"

    # Re-decide the same item as skip: the open entry is closed.
    record_decision(review, review_item, ReviewDecision(action="skip", comment="不需要"))
    cards, _ = apply_decision(
        batch=BATCH,
        item=review_item,
        drafts=drafts,
        candidates=candidates,
        accepted=accepted,
        queue=queue,
    )
    assert cards == []
    assert queue.words[0].status == "resolved"
    assert queue.words[0].resolved_card_id is None


def test_cmd_review_list_reads_queue(tmp_path: Path):
    settings = _settings(tmp_path)
    runs = settings.runs_dir(BATCH)
    runs.mkdir(parents=True)
    item = _word_candidates()
    _, _, _, review, _ = _prepare(tmp_path, draft=_decision(needs_review=True), item=item)
    save_review(runs / "review.json", review)

    code = cmd_review(
        argparse.Namespace(
            batch=BATCH,
            list=True,
            word=None,
            all=False,
            accepted=None,
        ),
        settings,
    )
    assert code == 0


def test_build_refuses_pending_review(tmp_path: Path):
    settings = _settings(tmp_path)
    runs = settings.runs_dir(BATCH)
    runs.mkdir(parents=True)
    item = _word_candidates()
    _, _, _, review, _ = _prepare(tmp_path, draft=_decision(needs_review=True), item=item)
    save_review(runs / "review.json", review)

    code = cmd_build(argparse.Namespace(batch=BATCH, accepted=None, out=None), settings)
    assert code == 3


def test_interactive_review_approves_and_saves(tmp_path: Path):
    settings = _settings(tmp_path)
    item = _word_candidates()
    drafts, candidates, accepted, review, _ = _prepare(
        tmp_path, draft=_decision(needs_review=True), item=item
    )
    code = run_interactive(
        BATCH,
        review,
        drafts,
        candidates,
        accepted,
        settings,
        input_func=lambda _prompt: "a",
    )
    assert code == 0
    assert pending_items(review) == []
    saved = settings.accepted_path(BATCH).read_text(encoding="utf-8")
    assert '"review_status": "approved"' in saved
    assert '"reviewed_by": "user"' in saved


def test_change_review_can_change_supplement(tmp_path: Path):
    item = _word_candidates(ids=("ex_0001", "ex_0002"))
    drafts, candidates, accepted, review, _ = _prepare(
        tmp_path,
        draft=_decision(
            needs_review=True,
            uncommon=True,
            sup_action="create",
            sup_id="ex_0002",
            sup_meaning="n. 常见义",
        ),
        item=item,
    )
    review_item = pending_items(review)[0]
    record_decision(
        review,
        review_item,
        ReviewDecision(
            action="change",
            primary_example_id="ex_0001",
            primary_meaning="adj. 含蓄的",
            supplement_example_id="ex_0002",
            supplement_meaning="n. 新补义",
            comment="补卡也改",
        ),
    )
    cards, _ = apply_decision(
        batch=BATCH,
        item=review_item,
        drafts=drafts,
        candidates=candidates,
        accepted=accepted,
        queue=DeferredQueue(),
    )

    assert [card.type for card in cards] == ["primary", "supplement"]
    assert cards[1].meaning == "n. 新补义"
    assert cards[1].review_status == "overridden"
    assert cards[1].human_override["action"] == "change_supplement"
    assert [card.type for card in accepted.cards] == ["primary", "supplement"]


def test_redecide_card_to_skip_removes_cards(tmp_path: Path):
    item = _word_candidates()
    drafts, candidates, accepted, review, _ = _prepare(
        tmp_path, draft=_decision(needs_review=True), item=item
    )
    review_item = pending_items(review)[0]
    queue = DeferredQueue()

    record_decision(review, review_item, ReviewDecision(action="approve"))
    apply_decision(
        batch=BATCH,
        item=review_item,
        drafts=drafts,
        candidates=candidates,
        accepted=accepted,
        queue=queue,
    )
    assert len(accepted.cards) == 1

    record_decision(review, review_item, ReviewDecision(action="skip", comment="重看后跳过"))
    cards, _ = apply_decision(
        batch=BATCH,
        item=review_item,
        drafts=drafts,
        candidates=candidates,
        accepted=accepted,
        queue=queue,
    )
    assert cards == []
    assert accepted.cards == []


def test_validate_change_rejects_unknown_example():
    item = _word_candidates()
    draft = WordDraft(word="alpha", decision=_decision(needs_review=True))
    decision = ReviewDecision(action="change", primary_example_id="ex_9999")
    try:
        validate_review_decision(decision, draft, item)
    except Exception as exc:  # noqa: BLE001 - assert the public error type
        assert "不在候选中" in str(exc)
    else:
        raise AssertionError("expected validation failure")
