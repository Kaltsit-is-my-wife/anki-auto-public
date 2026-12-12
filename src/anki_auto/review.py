"""P1b review queue and human-decision application.

The review file is the machine contract between the draft stage and any review
interface. CLI, GUI, or a future web page may present it; all decisions are
applied here so business rules stay in one place.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from .config import Settings
from .dedup import grouped_by_word, load_master
from .deferred import DeferredQueueRepository, close_entry, load_queue, save_queue
from .llm_decision import (
    RISK_FLAGS,
    accept_drafts,
    cards_from_decision,
    enqueue_defer,
    make_accepted_card,
)
from .models import (
    AcceptedCard,
    AcceptedFile,
    CandidateExample,
    CandidatesFile,
    DeferredQueue,
    DraftsFile,
    LLMDecision,
    MasterRecord,
    ReviewDecision,
    ReviewFile,
    ReviewItem,
    WordCandidates,
    WordDraft,
)


class ReviewError(Exception):
    """A human decision cannot be applied to the current draft/candidates."""


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class ReviewGatePolicy:
    """Policy determining which drafts require human review vs auto-acceptance."""

    def __init__(self, *, risk_flags: frozenset[str] = RISK_FLAGS) -> None:
        self.risk_flags = risk_flags

    def evaluate(self, draft: WordDraft, item: WordCandidates) -> list[str]:
        """Return why a draft must go to human review; empty means auto-accept."""
        reasons: list[str] = []

        def add(reason: str) -> None:
            if reason not in reasons:
                reasons.append(reason)

        decision = draft.decision
        primary = decision.primary
        supplement = decision.supplement
        candidate_map = {candidate.example_id: candidate for candidate in item.candidates}

        if decision.recommendation == "defer":
            add("defer")
        if decision.recommendation == "needs_review":
            add("llm_needs_review")
        if primary.needs_review:
            add("primary_needs_review")
        if primary.confidence != "high":
            add(f"confidence_{primary.confidence}")
        if primary.example_id:
            candidate = candidate_map.get(primary.example_id)
            if candidate is None:
                add("primary_example_missing")
            else:
                for flag in candidate.flags:
                    if flag in self.risk_flags:
                        add(f"risk_{flag}")
        elif decision.recommendation == "create":
            add("primary_missing")
        if supplement.action != "none":
            add(f"supplement_{supplement.action}")
        if supplement.example_id and supplement.example_id not in candidate_map:
            add("supplement_example_missing")
        if decision.recommendation == "fallback":
            add("fallback")
        else:
            if primary.example_quality == "poor":
                add("example_poor")
            if primary.target_usage_clarity == "poor":
                add("target_usage_poor")
            if primary.decoupled is False:
                add("not_decoupled")
        if item.fallback_used:
            add("fallback_example")
        if not item.candidates:
            add("no_candidates")
        return reasons

    def needs_review(self, draft: WordDraft, item: WordCandidates) -> bool:
        return bool(self.evaluate(draft, item))


_DEFAULT_REVIEW_POLICY = ReviewGatePolicy()


def review_reasons(draft: WordDraft, item: WordCandidates) -> list[str]:
    """Return why a draft must go to human review; empty means auto-accept.

    Without a calibrated A/B-vs-C/D judge, P1b uses conservative structural
    rules: only high-confidence, risk-free, single-card creates auto-accept.
    """
    return _DEFAULT_REVIEW_POLICY.evaluate(draft, item)


def validate_review_decision(
    decision: ReviewDecision,
    draft: LLMDecision,
    item: WordCandidates,
) -> None:
    ids = {candidate.example_id for candidate in item.candidates}
    if decision.action == "approve":
        example_id = draft.primary.example_id
        if example_id is not None and example_id not in ids:
            raise ReviewError("草稿主卡例句不存在，不能直接批准")
        if draft.recommendation == "create" and not example_id:
            raise ReviewError("草稿主卡缺少例句，不能直接批准")
        return

    if decision.action == "change":
        if not decision.primary_example_id:
            raise ReviewError("change 必须选择主卡例句")
        if decision.primary_example_id not in ids:
            raise ReviewError(f"主卡例句 {decision.primary_example_id} 不在候选中")
        meaning = (decision.primary_meaning or draft.primary.meaning).strip()
        if not meaning:
            raise ReviewError("change 必须提供主卡义项")
        if decision.supplement_example_id:
            if decision.supplement_example_id not in ids:
                raise ReviewError(f"补卡例句 {decision.supplement_example_id} 不在候选中")
            if decision.supplement_example_id == decision.primary_example_id:
                raise ReviewError("补卡不能使用与主卡相同的例句")
            supplement_meaning = (
                decision.supplement_meaning or draft.supplement.meaning or ""
            ).strip()
            if not supplement_meaning:
                raise ReviewError("change 指定了补卡例句，但没有补卡义项")
        return

    if decision.action == "fallback":
        if decision.primary_example_id:
            raise ReviewError("fallback 不应带主卡例句")
        meaning = (decision.primary_meaning or draft.primary.meaning).strip()
        if not meaning:
            raise ReviewError("fallback 必须提供主卡义项")
        return

    # defer / skip need no candidate fields.


def _carry_decision(
    previous: ReviewFile | None,
    draft: WordDraft,
    item: WordCandidates,
) -> ReviewDecision | None:
    if previous is None:
        return None
    for old in previous.items:
        if old.word.strip().lower() != draft.word.strip().lower():
            continue
        if old.decision is None or old.draft != draft.decision:
            return None
        try:
            validate_review_decision(old.decision, draft.decision, item)
        except ReviewError:
            return None
        return old.decision
    return None


def build_review_file(
    batch: str,
    drafts: DraftsFile,
    candidates: CandidatesFile,
    master_records: list[MasterRecord],
    *,
    previous: ReviewFile | None = None,
) -> ReviewFile:
    candidates_by_word = {item.word.lower(): item for item in candidates.words}
    master_by_word = grouped_by_word(master_records)
    items: list[ReviewItem] = []
    auto_accepted: list[str] = []

    for draft in drafts.words:
        item = candidates_by_word.get(draft.word.lower())
        if item is None:
            continue
        reasons = review_reasons(draft, item)
        if not reasons:
            auto_accepted.append(draft.word)
            continue
        decision = _carry_decision(previous, draft, item)
        items.append(
            ReviewItem(
                word=draft.word,
                reasons=reasons,
                draft=draft.decision,
                candidates=item.candidates,
                senses=item.senses,
                previous=master_by_word.get(draft.word.lower(), []),
                status="done" if decision is not None else "pending",
                decision=decision,
            )
        )

    now = _now()
    return ReviewFile(
        batch=batch,
        prompt_version=drafts.prompt_version,
        model=drafts.model,
        items=items,
        auto_accepted=auto_accepted,
        created_at=previous.created_at if previous is not None and previous.created_at else now,
        updated_at=now,
    )


def load_review(path: Path) -> ReviewFile:
    return ReviewFile.model_validate_json(path.read_text(encoding="utf-8"))


def save_review(path: Path, review: ReviewFile) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(review.model_dump_json(indent=2) + "\n", encoding="utf-8")


def save_accepted(path: Path, accepted: AcceptedFile) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(accepted.model_dump_json(indent=2) + "\n", encoding="utf-8")


def pending_items(review: ReviewFile | None) -> list[ReviewItem]:
    if review is None:
        return []
    return [item for item in review.items if item.decision is None]


def record_decision(review: ReviewFile, item: ReviewItem, decision: ReviewDecision) -> None:
    item.decision = decision
    item.status = "done"
    review.updated_at = _now()


def _remove_word_cards(accepted: AcceptedFile, word: str) -> None:
    key = word.strip().lower()
    accepted.cards = [card for card in accepted.cards if card.word.strip().lower() != key]


def _supplement_card_from_draft(
    *,
    batch: str,
    word: str,
    draft: LLMDecision,
    drafts: DraftsFile,
    candidate: CandidateExample,
    meaning: str,
    review_status: str,
    human_override: dict | None = None,
) -> AcceptedCard:
    return make_accepted_card(
        batch=batch,
        word=word,
        card_type="supplement",
        candidate=candidate,
        meaning=meaning,
        uncommon_sense=False,
        confidence=draft.primary.confidence,
        needs_review=False,
        reason=draft.supplement.reason,
        drafts=drafts,
        review_status=review_status,
        reviewed_by="user",
        human_override=human_override,
    )


def apply_decision(
    *,
    batch: str,
    item: ReviewItem,
    drafts: DraftsFile,
    candidates: CandidatesFile,
    accepted: AcceptedFile,
    queue: DeferredQueue,
    decision: ReviewDecision | None = None,
) -> tuple[list[AcceptedCard], list[str]]:
    """Apply one human decision to accepted cards and the deferred queue.

    Cards for the word are removed first, so re-deciding an item is safe.
    Build still resolves the deferred entry when a card is produced.
    """
    decision = decision if decision is not None else item.decision
    if decision is None:
        raise ReviewError(f"{item.word}: 没有复核决定")
    candidates_by_word = {value.word.lower(): value for value in candidates.words}
    candidate_item = candidates_by_word.get(item.word.lower())
    if candidate_item is None:
        raise ReviewError(f"{item.word}: 不在候选文件中")
    validate_review_decision(decision, item.draft, candidate_item)

    draft = item.draft
    candidate_map = {candidate.example_id: candidate for candidate in candidate_item.candidates}
    _remove_word_cards(accepted, item.word)
    warnings: list[str] = []
    cards: list[AcceptedCard] = []

    if decision.action == "approve":
        if draft.recommendation == "fallback":
            cards, warnings = cards_from_decision(
                batch=batch,
                word=item.word,
                item=candidate_item,
                decision=draft,
                drafts=drafts,
                reviewed=True,
                review_status="approved",
                reviewed_by="user",
            )
            accepted.cards.extend(cards)
            return cards, warnings

        if draft.recommendation == "defer" or draft.primary.example_id is None:
            reason = (
                "no_suitable_example"
                if draft.recommendation == "defer"
                else "needs_review_no_example"
            )
            enqueue_defer(
                queue,
                batch=batch,
                item=candidate_item,
                reason=reason,
                note=decision.comment or "human approved deferral",
            )
            warnings.append(f"{item.word}: 批准延迟（{reason}）")
            return cards, warnings

        cards, warnings = cards_from_decision(
            batch=batch,
            word=item.word,
            item=candidate_item,
            decision=draft,
            drafts=drafts,
            reviewed=True,
            review_status="approved",
            reviewed_by="user",
        )
        if not cards:
            warnings.append(f"{item.word}: 批准后没有生成卡片")
        accepted.cards.extend(cards)
        return cards, warnings

    if decision.action == "change":
        primary_id = decision.primary_example_id or ""
        primary_candidate = candidate_map.get(primary_id)
        if primary_candidate is None:
            raise ReviewError(f"{item.word}: 主卡例句 {primary_id} 不存在")
        meaning = (decision.primary_meaning or draft.primary.meaning).strip()
        if not meaning:
            raise ReviewError(f"{item.word}: 主卡义项为空")
        override = {
            "action": "change",
            "comment": decision.comment,
            "reviewed_at": decision.decided_at,
            "old": {
                "example_id": draft.primary.example_id,
                "meaning": draft.primary.meaning,
                "supplement_example_id": draft.supplement.example_id,
                "supplement_meaning": draft.supplement.meaning,
            },
            "new": {
                "example_id": primary_id,
                "meaning": meaning,
            },
        }
        cards.append(
            make_accepted_card(
                batch=batch,
                word=item.word,
                card_type="primary",
                candidate=primary_candidate,
                meaning=meaning,
                uncommon_sense=draft.primary.uncommon_sense,
                confidence=draft.primary.confidence,
                needs_review=False,
                reason=draft.primary.reason,
                drafts=drafts,
                review_status="overridden",
                reviewed_by="user",
                human_override=override,
                candidate_assessments=draft.candidate_assessments,
            )
        )

        supplement = draft.supplement
        if decision.drop_supplement:
            pass
        elif decision.supplement_example_id:
            suppress_reverse = not draft.primary.uncommon_sense and supplement.example_id is None
            if suppress_reverse:
                warnings.append(f"{item.word}: 反向补卡（主卡 uncommon_sense=false），已跳过补卡")
            else:
                supplement_id = decision.supplement_example_id
                if supplement_id == primary_id:
                    warnings.append(f"{item.word}: 补卡例句与主卡相同，已跳过补卡")
                else:
                    supplement_candidate = candidate_map.get(supplement_id)
                    if supplement_candidate is None:
                        warnings.append(f"{item.word}: 补卡例句不存在，已跳过补卡")
                    else:
                        supplement_meaning = (
                            decision.supplement_meaning or supplement.meaning or ""
                        ).strip()
                        if not supplement_meaning:
                            warnings.append(f"{item.word}: 补卡义项为空，已跳过补卡")
                        else:
                            cards.append(
                                _supplement_card_from_draft(
                                    batch=batch,
                                    word=item.word,
                                    draft=draft,
                                    drafts=drafts,
                                    candidate=supplement_candidate,
                                    meaning=supplement_meaning,
                                    review_status="overridden",
                                    human_override={
                                        "action": "change_supplement",
                                        "comment": decision.comment,
                                        "reviewed_at": decision.decided_at,
                                        "old_example_id": supplement.example_id,
                                        "new_example_id": supplement_id,
                                    },
                                )
                            )
        elif supplement.action in ("create", "needs_review") and supplement.example_id:
            if supplement.example_id == primary_id:
                warnings.append(f"{item.word}: 补卡例句与主卡相同，已跳过补卡")
            else:
                supplement_candidate = candidate_map.get(supplement.example_id)
                if supplement_candidate is None:
                    warnings.append(f"{item.word}: 补卡例句不存在，已跳过补卡")
                elif (supplement.meaning or "").strip():
                    cards.append(
                        _supplement_card_from_draft(
                            batch=batch,
                            word=item.word,
                            draft=draft,
                            drafts=drafts,
                            candidate=supplement_candidate,
                            meaning=supplement.meaning or "",
                            review_status="approved",
                        )
                    )
                else:
                    warnings.append(f"{item.word}: 补卡义项为空，已跳过补卡")
        accepted.cards.extend(cards)
        return cards, warnings

    if decision.action == "fallback":
        meaning = (decision.primary_meaning or draft.primary.meaning).strip()
        cards.append(
            AcceptedCard(
                card_id=f"{batch}:{item.word}:fallback",
                batch=batch,
                word=item.word,
                type="fallback",
                example_id=None,
                meaning=meaning,
                uncommon_sense=False,
                front_en_plain="",
                translation="",
                confidence=draft.primary.confidence,
                needs_review=False,
                llm_decision="human fallback",
                human_override={
                    "action": "fallback",
                    "comment": decision.comment,
                    "reviewed_at": decision.decided_at,
                    "old_example_id": draft.primary.example_id,
                    "old_meaning": draft.primary.meaning,
                    "new_meaning": meaning,
                },
                authored_by="llm",
                reviewed_by="user",
                review_status="overridden",
                prompt_version=drafts.prompt_version,
                model=drafts.model,
                example_quality=draft.primary.example_quality,
                example_issues=draft.primary.example_issues,
                target_usage_clarity=draft.primary.target_usage_clarity,
                sentence_complexity=draft.primary.sentence_complexity,
                decoupled=draft.primary.decoupled,
                candidate_assessments=draft.candidate_assessments,
            )
        )
        accepted.cards.extend(cards)
        return cards, warnings

    if decision.action == "defer":
        enqueue_defer(
            queue,
            batch=batch,
            item=candidate_item,
            reason="review_defer",
            note=decision.comment or "human review defer",
        )
        warnings.append(f"{item.word}: 进入延迟队列（review_defer）")
        return cards, warnings

    if decision.action == "skip":
        close_entry(
            queue,
            word=item.word,
            batch=batch,
            note=decision.comment or "human skip",
        )
        warnings.append(f"{item.word}: 已跳过（不出卡）")
        return cards, warnings

    raise ReviewError(f"{item.word}: 未知复核动作 {decision.action}")


def accept_with_review(
    batch: str,
    drafts: DraftsFile,
    candidates: CandidatesFile,
    settings,
    *,
    enabled: bool = True,
) -> tuple[AcceptedFile, ReviewFile, list[str]]:
    """Split drafts into auto-accepted cards and a review queue.

    With `enabled=False`, behaves like P1a: every draft is accepted and the
    returned review file is empty.
    """
    if not enabled:
        accepted, warnings = accept_drafts(batch, drafts, candidates, settings)
        now = _now()
        review = ReviewFile(
            batch=batch,
            prompt_version=drafts.prompt_version,
            model=drafts.model,
            items=[],
            auto_accepted=[draft.word for draft in drafts.words],
            created_at=now,
            updated_at=now,
        )
        return accepted, review, warnings

    runs_dir = settings.runs_dir(batch)
    previous = (
        load_review(runs_dir / "review.json") if (runs_dir / "review.json").exists() else None
    )
    master = load_master(settings.master_path)
    review = build_review_file(batch, drafts, candidates, master, previous=previous)
    candidates_by_word = {item.word.lower(): item for item in candidates.words}
    auto_words = {word.lower() for word in review.auto_accepted}
    accepted = AcceptedFile(batch=batch, cards=[])
    warnings: list[str] = []
    card_ids: set[str] = set()

    for draft in drafts.words:
        if draft.word.lower() not in auto_words:
            continue
        item = candidates_by_word.get(draft.word.lower())
        if item is None:
            warnings.append(f"{draft.word}: 不在候选文件中，跳过")
            continue
        cards, word_warnings = cards_from_decision(
            batch=batch,
            word=draft.word,
            item=item,
            decision=draft.decision,
            drafts=drafts,
            reviewed=False,
            review_status="auto-accepted",
        )
        warnings.extend(word_warnings)
        for card in cards:
            if card.card_id not in card_ids:
                accepted.cards.append(card)
                card_ids.add(card.card_id)

    queue = load_queue(settings.deferred_path)
    for item in review.items:
        if item.decision is None:
            continue
        cards, word_warnings = apply_decision(
            batch=batch,
            item=item,
            drafts=drafts,
            candidates=candidates,
            accepted=accepted,
            queue=queue,
        )
        warnings.extend(word_warnings)
    save_queue(settings.deferred_path, queue)

    accepted.notes = [
        f"P1b review gate; model={drafts.model}; prompt={drafts.prompt_version}",
        (f"auto-accepted={len(review.auto_accepted)}; review-total={len(review.items)}"),
    ]
    if drafts.failures:
        accepted.notes.append(f"LLM failures: {len(drafts.failures)}")
    return accepted, review, warnings


class ReviewService:
    """Application/domain service managing review queues and human review decisions."""

    def __init__(
        self,
        settings: Settings,
        *,
        policy: ReviewGatePolicy | None = None,
        deferred_repo: DeferredQueueRepository | None = None,
    ) -> None:
        self.settings = settings
        self.policy = policy or ReviewGatePolicy()
        self.deferred_repo = deferred_repo or DeferredQueueRepository(
            settings.deferred_path
        )

    def review_path(self, batch: str) -> Path:
        return self.settings.runs_dir(batch) / "review.json"

    def load_review(self, batch: str) -> ReviewFile:
        return load_review(self.review_path(batch))

    def save_review(self, batch: str, review: ReviewFile) -> None:
        save_review(self.review_path(batch), review)

    def save_accepted(
        self,
        batch: str,
        accepted: AcceptedFile,
        *,
        accepted_path: Path | None = None,
    ) -> None:
        save_accepted(accepted_path or self.settings.accepted_path(batch), accepted)

    def pending_items(self, review: ReviewFile | None) -> list[ReviewItem]:
        return pending_items(review)

    def validate_decision(
        self, decision: ReviewDecision, draft: LLMDecision, item: WordCandidates
    ) -> None:
        validate_review_decision(decision, draft, item)

    def apply_decision(
        self,
        *,
        batch: str,
        item: ReviewItem,
        drafts: DraftsFile,
        candidates: CandidatesFile,
        accepted: AcceptedFile,
        queue: DeferredQueue,
        decision: ReviewDecision | None = None,
    ) -> tuple[list[AcceptedCard], list[str]]:
        return apply_decision(
            batch=batch,
            item=item,
            drafts=drafts,
            candidates=candidates,
            accepted=accepted,
            queue=queue,
            decision=decision,
        )

    def decide_and_save(
        self,
        *,
        batch: str,
        item: ReviewItem,
        review: ReviewFile,
        drafts: DraftsFile,
        candidates: CandidatesFile,
        accepted: AcceptedFile,
        queue: DeferredQueue,
        decision: ReviewDecision,
        accepted_path: Path | None = None,
    ) -> tuple[list[AcceptedCard], list[str]]:
        cards, warnings = self.apply_decision(
            batch=batch,
            item=item,
            drafts=drafts,
            candidates=candidates,
            accepted=accepted,
            queue=queue,
            decision=decision,
        )
        record_decision(review, item, decision)
        self.save_review(batch, review)
        self.save_accepted(batch, accepted, accepted_path=accepted_path)
        self.deferred_repo.save(queue)
        return cards, warnings

    def accept_batch(
        self,
        batch: str,
        drafts: DraftsFile,
        candidates: CandidatesFile,
        *,
        enabled: bool = True,
    ) -> tuple[AcceptedFile, ReviewFile, list[str]]:
        return accept_with_review(
            batch,
            drafts,
            candidates,
            self.settings,
            enabled=enabled,
        )
