from __future__ import annotations

from pathlib import Path

import pytest

from anki_auto.config import Settings
from anki_auto.deferred import load_queue
from anki_auto.llm_client import MockLLMClient
from anki_auto.llm_decision import (
    LLMDecisionError,
    accept_drafts,
    build_payload,
    run_drafts,
    validate_decision,
)
from anki_auto.models import (
    CandidateExample,
    CandidatesFile,
    DraftsFile,
    Example,
    ExcludedExample,
    LLMDecision,
    MasterRecord,
    Sense,
    WordCandidates,
    WordDraft,
    WordRecord,
)

BATCH = "2026-01-01"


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
    excluded: list[ExcludedExample] | None = None,
) -> WordCandidates:
    return WordCandidates(
        word=word,
        senses=[Sense(num=1, pos="N", zh="阿尔法")],
        candidates=[
            _candidate(example_id, f"This {word} sentence {example_id} is long enough.")
            for example_id in ids
        ],
        excluded=excluded or [],
    )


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


def _decision(
    *,
    word: str = "alpha",
    recommendation: str = "create",
    primary_id: str | None = "ex_0001",
    meaning: str = "n. 阿尔法",
    uncommon: bool = False,
    needs_review: bool = False,
    sup_action: str = "none",
    sup_trigger: str = "none",
    sup_id: str | None = None,
    sup_meaning: str | None = None,
    example_quality: str | None = None,
    example_issues: list[str] | None = None,
    target_usage_clarity: str | None = None,
    sentence_complexity: str | None = None,
    decoupled: bool | None = None,
    candidate_assessments: list[dict] | None = None,
) -> LLMDecision:
    primary: dict = {
        "example_id": primary_id,
        "meaning": meaning,
        "uncommon_sense": uncommon,
        "confidence": "high",
        "needs_review": needs_review,
        "reason": "test",
    }
    if example_quality is not None:
        primary["example_quality"] = example_quality
    if example_issues is not None:
        primary["example_issues"] = example_issues
    if target_usage_clarity is not None:
        primary["target_usage_clarity"] = target_usage_clarity
    if sentence_complexity is not None:
        primary["sentence_complexity"] = sentence_complexity
    if decoupled is not None:
        primary["decoupled"] = decoupled
    data: dict = {
        "word": word,
        "recommendation": recommendation,
        "primary": primary,
        "supplement": {
            "action": sup_action,
            "trigger": sup_trigger,
            "example_id": sup_id,
            "meaning": sup_meaning,
            "reason": "test supplement",
        },
    }
    if candidate_assessments is not None:
        data["candidate_assessments"] = candidate_assessments
    return LLMDecision.model_validate(data)


def test_payload_uses_full_english_and_no_forbidden_fields():
    item = _word_candidates(ids=("ex_0001",))
    long_english = "This alpha sentence is intentionally long. " * 8
    item.candidates[0].en = long_english
    record = WordRecord(
        word="alpha",
        batch=BATCH,
        cet_definition_raw='media_title="2020年考研英语一、阅读"> An example. 例句。',
        collins_senses=[Sense(num=1, pos="N", zh="阿尔法")],
    )

    payload = build_payload(item, record, [])

    assert payload["candidates"][0]["en"] == long_english
    assert "exam_tags" not in payload
    assert "excluded" not in payload
    assert payload["dictionary"]["eudic_sense"] == ""


def test_payload_includes_pure_eudic_sense_when_no_media_title():
    item = _word_candidates()
    record = WordRecord(
        word="alpha",
        batch=BATCH,
        cet_definition_raw="n. 阿尔法；度量标准",
        collins_senses=[],
    )
    payload = build_payload(item, record, [])
    assert "阿尔法" in payload["dictionary"]["eudic_sense"]


def test_previous_senses_exclude_previous_fronts():
    item = _word_candidates()
    record = WordRecord(word="alpha", batch=BATCH)
    master = [
        MasterRecord(
            word="alpha",
            batch="2025-12-01",
            type="常规",
            meaning="n. 阿尔法",
            front_en="An old sentence.",
        )
    ]
    payload = build_payload(item, record, master)
    assert payload["previous_senses"] == [
        {"batch": "2025-12-01", "type": "常规", "meaning": "n. 阿尔法"}
    ]


def test_validate_create_requires_example_and_meaning():
    with pytest.raises(LLMDecisionError):
        validate_decision(_decision(primary_id=None), "alpha", {"ex_0001"})
    with pytest.raises(LLMDecisionError):
        validate_decision(_decision(meaning=""), "alpha", {"ex_0001"})


def test_validate_defer_rejects_example_id():
    with pytest.raises(LLMDecisionError):
        validate_decision(
            _decision(recommendation="defer", primary_id="ex_0001"),
            "alpha",
            {"ex_0001"},
        )


def test_validate_supplement_rejects_same_example():
    with pytest.raises(LLMDecisionError):
        validate_decision(
            _decision(sup_action="create", sup_id="ex_0001", sup_meaning="n. 常见义"),
            "alpha",
            {"ex_0001"},
        )


def test_validate_rejects_unknown_example_id():
    with pytest.raises(LLMDecisionError):
        validate_decision(_decision(primary_id="ex_9999"), "alpha", {"ex_0001"})


def test_validate_create_rejects_poor_example():
    with pytest.raises(LLMDecisionError):
        validate_decision(
            _decision(example_quality="poor"),
            "alpha",
            {"ex_0001"},
        )


def test_validate_fallback_shape():
    assessment = {
        "example_id": "ex_0001",
        "sense_fit": "strong",
        "clarity": "poor",
        "issues": ["fronted_structure"],
    }
    validate_decision(
        _decision(
            recommendation="fallback",
            primary_id=None,
            meaning="n. 阿尔法",
            example_quality="poor",
            candidate_assessments=[assessment],
        ),
        "alpha",
        {"ex_0001"},
    )
    with pytest.raises(LLMDecisionError):
        validate_decision(
            _decision(
                recommendation="fallback",
                primary_id="ex_0001",
                meaning="n. 阿尔法",
                example_quality="poor",
            ),
            "alpha",
            {"ex_0001"},
        )
    with pytest.raises(LLMDecisionError):
        validate_decision(
            _decision(
                recommendation="fallback",
                primary_id=None,
                meaning="",
                example_quality="poor",
            ),
            "alpha",
            {"ex_0001"},
        )
    with pytest.raises(LLMDecisionError):
        validate_decision(
            _decision(
                recommendation="fallback",
                primary_id=None,
                meaning="n. 阿尔法",
                example_quality="clear",
            ),
            "alpha",
            {"ex_0001"},
        )


def test_validate_requires_assessments_for_quality_decision():
    with pytest.raises(LLMDecisionError):
        validate_decision(
            _decision(
                example_quality="clear",
                candidate_assessments=[
                    {
                        "example_id": "ex_0001",
                        "sense_fit": "strong",
                        "clarity": "clear",
                    }
                ],
            ),
            "alpha",
            {"ex_0001", "ex_0002"},
        )


def test_validate_candidate_assessment_ids():
    with pytest.raises(LLMDecisionError):
        validate_decision(
            _decision(
                candidate_assessments=[
                    {"example_id": "ex_9999", "sense_fit": "none", "clarity": "poor"}
                ]
            ),
            "alpha",
            {"ex_0001"},
        )
    with pytest.raises(LLMDecisionError):
        validate_decision(
            _decision(
                candidate_assessments=[
                    {"example_id": "ex_0001", "sense_fit": "strong", "clarity": "clear"},
                    {"example_id": "ex_0001", "sense_fit": "partial", "clarity": "acceptable"},
                ]
            ),
            "alpha",
            {"ex_0001"},
        )


def test_accept_creates_primary_and_supplement(tmp_path: Path):
    candidates = CandidatesFile(
        batch=BATCH, words=[_word_candidates(ids=("ex_0001", "ex_0002"))]
    )
    drafts = DraftsFile(
        batch=BATCH,
        prompt_version="v1",
        model="mock",
        words=[
            WordDraft(
                word="alpha",
                decision=_decision(
                    uncommon=True,
                    sup_action="create",
                    sup_id="ex_0002",
                    sup_meaning="adj. 常见义",
                ),
            )
        ],
    )

    accepted, warnings = accept_drafts(BATCH, drafts, candidates, _settings(tmp_path))

    assert warnings == []
    assert [card.type for card in accepted.cards] == ["primary", "supplement"]
    assert accepted.cards[1].meaning == "adj. 常见义"
    assert accepted.cards[1].uncommon_sense is False
    assert accepted.cards[0].front_en_plain.startswith("This alpha sentence")
    assert accepted.cards[0].prompt_version == "v1"
    assert accepted.cards[0].model == "mock"
    assert accepted.cards[0].authored_by == "llm"
    assert accepted.cards[0].review_status == "auto-accepted"
    assert accepted.cards[0].reviewed_by is None


def test_accept_defer_enqueues_word(tmp_path: Path):
    excluded = ExcludedExample(
        example_id="ex_0001",
        source="2020年考研英语一、阅读",
        en="An alpha sentence already used.",
        reason="cross_batch_duplicate",
        owner_word="merit",
        owner_batch="2025-12-01",
        owner_type="常规",
    )
    candidates = CandidatesFile(
        batch=BATCH,
        words=[_word_candidates(ids=("ex_0002",), excluded=[excluded])],
    )
    decision = _decision(
        recommendation="defer",
        primary_id=None,
        meaning="n. 指标",
    )
    drafts = DraftsFile(
        batch=BATCH,
        prompt_version="v1",
        model="mock",
        words=[WordDraft(word="alpha", decision=decision)],
    )

    accepted, _ = accept_drafts(BATCH, drafts, candidates, _settings(tmp_path))
    queue = load_queue(tmp_path / "deferred.json")

    assert accepted.cards == []
    assert len(queue.words) == 1
    entry = queue.words[0]
    assert entry.word == "alpha"
    assert entry.status == "open"
    assert entry.reason == "no_suitable_example"
    assert entry.blocked_by[0].owner_word == "merit"
    assert entry.available_candidates == ["ex_0002"]


def test_accept_needs_review_keeps_flag(tmp_path: Path):
    candidates = CandidatesFile(batch=BATCH, words=[_word_candidates()])
    drafts = DraftsFile(
        batch=BATCH,
        prompt_version="v1",
        model="mock",
        words=[
            WordDraft(
                word="alpha",
                decision=_decision(recommendation="needs_review"),
            )
        ],
    )

    accepted, _ = accept_drafts(BATCH, drafts, candidates, _settings(tmp_path))
    assert accepted.cards[0].needs_review is True


def test_accept_fallback_creates_sense_only_card(tmp_path: Path):
    candidates = CandidatesFile(batch=BATCH, words=[_word_candidates()])
    decision = _decision(
        recommendation="fallback",
        primary_id=None,
        meaning="n. 阿尔法",
        example_quality="poor",
        example_issues=["fronted_structure"],
        target_usage_clarity="poor",
        sentence_complexity="complex",
        decoupled=False,
        candidate_assessments=[
            {
                "example_id": "ex_0001",
                "sense_fit": "strong",
                "clarity": "poor",
                "issues": ["fronted_structure"],
            }
        ],
    )
    drafts = DraftsFile(
        batch=BATCH,
        prompt_version="card_decision_v2",
        model="mock",
        words=[WordDraft(word="alpha", decision=decision)],
    )

    accepted, _ = accept_drafts(BATCH, drafts, candidates, _settings(tmp_path))

    assert len(accepted.cards) == 1
    card = accepted.cards[0]
    assert card.type == "fallback"
    assert card.example_id is None
    assert card.meaning == "n. 阿尔法"
    assert card.example_quality == "poor"
    assert card.decoupled is False
    assert card.needs_review is True
    assert card.candidate_assessments[0].example_id == "ex_0001"


def test_accept_create_carries_clarity_fields(tmp_path: Path):
    candidates = CandidatesFile(batch=BATCH, words=[_word_candidates()])
    decision = _decision(
        example_quality="clear",
        target_usage_clarity="clear",
        sentence_complexity="complex",
        decoupled=True,
        candidate_assessments=[
            {
                "example_id": "ex_0001",
                "sense_fit": "strong",
                "clarity": "clear",
                "issues": [],
            }
        ],
    )
    drafts = DraftsFile(
        batch=BATCH,
        prompt_version="card_decision_v2",
        model="mock",
        words=[WordDraft(word="alpha", decision=decision)],
    )

    accepted, _ = accept_drafts(BATCH, drafts, candidates, _settings(tmp_path))

    card = accepted.cards[0]
    assert card.example_quality == "clear"
    assert card.target_usage_clarity == "clear"
    assert card.sentence_complexity == "complex"
    assert card.decoupled is True
    assert card.candidate_assessments[0].clarity == "clear"


def test_accept_skips_reverse_supplement(tmp_path: Path):
    candidates = CandidatesFile(
        batch=BATCH, words=[_word_candidates(ids=("ex_0001", "ex_0002"))]
    )
    drafts = DraftsFile(
        batch=BATCH,
        prompt_version="v1",
        model="mock",
        words=[
            WordDraft(
                word="alpha",
                decision=_decision(
                    uncommon=False,
                    sup_action="create",
                    sup_id="ex_0002",
                    sup_meaning="adj. 常见义",
                ),
            )
        ],
    )

    accepted, warnings = accept_drafts(BATCH, drafts, candidates, _settings(tmp_path))
    assert len(accepted.cards) == 1
    assert any("反向补卡" in warning for warning in warnings)


def test_accept_allows_common_polysemy_supplement(tmp_path: Path):
    candidates = CandidatesFile(
        batch=BATCH, words=[_word_candidates(ids=("ex_0001", "ex_0002"))]
    )
    drafts = DraftsFile(
        batch=BATCH,
        prompt_version="card_decision_v3",
        model="mock",
        words=[
            WordDraft(
                word="alpha",
                decision=_decision(
                    uncommon=False,
                    sup_action="create",
                    sup_trigger="common_polysemy",
                    sup_id="ex_0002",
                    sup_meaning="adj. 另一常见义",
                ),
            )
        ],
    )

    accepted, warnings = accept_drafts(BATCH, drafts, candidates, _settings(tmp_path))

    assert [card.type for card in accepted.cards] == ["primary", "supplement"]
    assert not any("反向补卡" in warning for warning in warnings)


def test_accept_forces_review_for_risky_example(tmp_path: Path):
    item = _word_candidates()
    item.candidates[0].flags = ["possible_proper_noun"]
    candidates = CandidatesFile(batch=BATCH, words=[item])
    drafts = DraftsFile(
        batch=BATCH,
        prompt_version="v1",
        model="mock",
        words=[WordDraft(word="alpha", decision=_decision())],
    )

    accepted, warnings = accept_drafts(BATCH, drafts, candidates, _settings(tmp_path))
    assert accepted.cards[0].needs_review is True
    assert any("风险标记" in warning for warning in warnings)


def test_run_drafts_uses_cache_on_second_call(tmp_path: Path):
    candidates = CandidatesFile(batch=BATCH, words=[_word_candidates()])
    records = [WordRecord(word="alpha", batch=BATCH)]
    client = MockLLMClient({"alpha": _decision().model_dump()})

    first = run_drafts(
        BATCH,
        candidates,
        records,
        [],
        client,
        "system",
        model="mock",
        cache_dir=tmp_path / "cache",
        raw_dir=tmp_path / "raw",
    )
    second = run_drafts(
        BATCH,
        candidates,
        records,
        [],
        client,
        "system",
        model="mock",
        cache_dir=tmp_path / "cache",
        raw_dir=tmp_path / "raw",
    )

    assert first.words[0].cached is False
    assert second.words[0].cached is True
    assert second.words[0].attempts == 0
    assert len(client.calls) == 1
    assert (tmp_path / "raw" / "alpha.json").exists()


def test_supplement_repair_uses_longman_evidence(tmp_path: Path):
    candidates = CandidatesFile(
        batch=BATCH, words=[_word_candidates(ids=("ex_0001",))]
    )
    candidates.words[0].senses.append(Sense(num=2, pos="N", zh="次级常见义"))
    longman = Example(
        example_id="longman:ex_0001",
        source="Longman",
        priority=90,
        year=0,
        en="This alpha example is a clear supplement sentence.",
        zh="这是清晰的补卡例句。",
        ordinal=1,
    )
    records = [
        WordRecord(
            word="alpha",
            batch=BATCH,
            fallback_examples=[longman],
        )
    ]
    repair_calls = {"count": 0}

    def responder(payload):
        if "evidence" in payload:
            repair_calls["count"] += 1
            return {
                "word": "alpha",
                "action": "create",
                "example_id": "longman:ex_0001",
                "meaning": "n. 第二常见义",
                "reason": "Longman evidence",
            }
        return _decision(
            sup_action="none",
            sup_trigger="none",
        ).model_dump()

    client = MockLLMClient(responder)
    drafts = run_drafts(
        BATCH,
        candidates,
        records,
        [],
        client,
        "system",
        model="mock",
        repair_prompt="repair prompt",
        max_chars=240,
    )

    draft = drafts.words[0]
    assert repair_calls["count"] == 1
    assert draft.decision.supplement.action == "create"
    assert draft.decision.supplement.trigger == "common_polysemy"
    assert draft.decision.supplement.example_id == "longman:ex_0001"
    assert draft.decision.supplement.meaning == "n. 第二常见义"
    assert any(
        candidate.example_id == "longman:ex_0001"
        for candidate in candidates.words[0].candidates
    )
    accepted, warnings = accept_drafts(
        BATCH, drafts, candidates, _settings(tmp_path)
    )
    assert [card.type for card in accepted.cards] == ["primary", "supplement"]
    assert not any("反向补卡" in warning for warning in warnings)


def test_run_drafts_concurrency_preserves_order(tmp_path: Path):
    candidates = CandidatesFile(
        batch=BATCH,
        words=[_word_candidates("alpha"), _word_candidates("beta")],
    )
    records = [
        WordRecord(word="alpha", batch=BATCH),
        WordRecord(word="beta", batch=BATCH),
    ]
    client = MockLLMClient(
        {
            "alpha": _decision(word="alpha").model_dump(),
            "beta": _decision(word="beta").model_dump(),
        }
    )

    drafts = run_drafts(
        BATCH,
        candidates,
        records,
        [],
        client,
        "system",
        model="mock",
        concurrency=2,
    )

    assert [draft.word for draft in drafts.words] == ["alpha", "beta"]
    assert drafts.failures == []


def test_run_drafts_concurrency_ten_processes_ten_words_in_order(tmp_path: Path):
    words = [f"word{index}" for index in range(10)]
    candidates = CandidatesFile(
        batch=BATCH,
        words=[_word_candidates(word) for word in words],
    )
    records = [WordRecord(word=word, batch=BATCH) for word in words]
    client = MockLLMClient(
        {word: _decision(word=word).model_dump() for word in words}
    )

    drafts = run_drafts(
        BATCH,
        candidates,
        records,
        [],
        client,
        "system",
        model="mock",
        concurrency=10,
    )

    assert [draft.word for draft in drafts.words] == words
    assert drafts.failures == []


def test_run_drafts_rejects_concurrency_above_twenty(tmp_path: Path):
    candidates = CandidatesFile(batch=BATCH, words=[_word_candidates()])

    with pytest.raises(ValueError, match="1 到 20"):
        run_drafts(
            BATCH,
            candidates,
            [],
            [],
            MockLLMClient({}),
            "system",
            model="mock",
            concurrency=21,
        )


def test_run_drafts_without_candidates_defers_without_llm_call(tmp_path: Path):
    candidates = CandidatesFile(
        batch=BATCH, words=[WordCandidates(word="alpha", candidates=[])]
    )
    client = MockLLMClient({})
    drafts = run_drafts(
        BATCH, candidates, [], [], client, "system", model="mock"
    )

    assert drafts.words[0].decision.recommendation == "defer"
    assert drafts.words[0].attempts == 0
    assert client.calls == []


def test_run_drafts_retries_after_schema_error(tmp_path: Path):
    candidates = CandidatesFile(batch=BATCH, words=[_word_candidates()])
    responses = [
        _decision(primary_id="ex_9999").model_dump(),
        _decision().model_dump(),
    ]
    calls = {"count": 0}

    def responder(payload):
        response = responses[min(calls["count"], len(responses) - 1)]
        calls["count"] += 1
        return response

    client = MockLLMClient(responder)
    drafts = run_drafts(
        BATCH, candidates, [], [], client, "system", model="mock"
    )

    assert drafts.words[0].attempts == 2
    assert drafts.words[0].decision.primary.example_id == "ex_0001"
    assert "未通过校验" in client.calls[1]["user"]
