"""Build LLM payloads, validate decisions, and turn drafts into accepted cards."""

from __future__ import annotations

import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from .dedup import grouped_by_word
from .deferred import load_queue, save_queue, upsert_entry
from .examples import quality_flags
from .llm_client import (
    LLMAuthError,
    LLMClient,
    LLMConfigurationError,
    LLMError,
    LLMResponse,
)
from .models import (
    AcceptedCard,
    AcceptedFile,
    BlockedExample,
    CandidateExample,
    CandidatesFile,
    DraftsFile,
    ExampleQuality,
    LLMCandidateAssessment,
    LLMDecision,
    LLMPrimary,
    LLMSupplement,
    LLMUsage,
    MasterRecord,
    SentenceComplexity,
    SupplementRepairDecision,
    WordCandidates,
    WordDraft,
    WordRecord,
)

PROMPT_VERSION = "card_decision_v3"
SUPPLEMENT_REPAIR_PROMPT_VERSION = "supplement_repair_v1"
EUDIC_SENSE_LIMIT = 800
PREVIOUS_SENSE_LIMIT = 3
MAX_SCHEMA_RETRIES = 1
RISK_FLAGS = frozenset(
    {
        "possible_proper_noun",
        "possible_fragment",
        "possible_option_fragment",
        "possible_context_dependency",
        "possible_unbalanced_quote",
        "empty_translation",
    }
)


class LLMDecisionError(Exception):
    """The model returned a structurally valid JSON object with invalid semantics."""


def _trim(text: str, limit: int) -> str:
    collapsed = re.sub(r"\s+", " ", text).strip()
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[:limit].rstrip() + "…"


def eudic_sense_text(record: WordRecord | None) -> str:
    """Return pure Eudic dictionary text only when it contains no example blocks."""
    if record is None:
        return ""
    raw = record.cet_definition_raw.strip()
    if not raw or "media_title" in raw:
        return ""
    return _trim(raw, EUDIC_SENSE_LIMIT)


def previous_senses(records: list[MasterRecord]) -> list[dict[str, str]]:
    values: list[dict[str, str]] = []
    for record in records[-PREVIOUS_SENSE_LIMIT:]:
        if record.meaning.strip():
            values.append(
                {"batch": record.batch, "type": record.type, "meaning": record.meaning}
            )
    return values


def build_payload(
    word_candidates: WordCandidates,
    record: WordRecord | None,
    master_records: list[MasterRecord],
) -> dict[str, Any]:
    return {
        "word": word_candidates.word,
        "dictionary": {
            "collins_senses": [sense.model_dump() for sense in word_candidates.senses],
            "eudic_sense": eudic_sense_text(record),
        },
        "previous_senses": previous_senses(master_records),
        "candidates": [
            {
                "example_id": candidate.example_id,
                "source": candidate.source,
                "year": candidate.year,
                "en": candidate.en,
                "zh": candidate.zh,
                "flags": candidate.flags,
            }
            for candidate in word_candidates.candidates
        ],
    }


def build_user_message(payload: dict[str, Any]) -> str:
    return "输入：\n" + json.dumps(payload, ensure_ascii=False, indent=2)


def build_supplement_repair_payload(
    item: WordCandidates,
    record: WordRecord | None,
    draft: WordDraft,
) -> dict[str, Any]:
    primary = draft.decision.primary
    evidence = list(record.fallback_examples[:8]) if record else []
    return {
        "word": item.word,
        "primary": {
            "example_id": primary.example_id,
            "meaning": primary.meaning,
            "uncommon_sense": primary.uncommon_sense,
            "reason": primary.reason,
        },
        "collins_senses": [
            {"num": sense.num, "pos": sense.pos, "zh": sense.zh}
            for sense in item.senses
        ],
        "evidence": [
            {
                "example_id": example.example_id,
                "source": example.source,
                "en": example.en,
                "zh": example.zh,
            }
            for example in evidence
        ],
    }


def validate_decision(
    decision: LLMDecision, word: str, candidate_ids: set[str]
) -> None:
    if decision.word.strip().lower() != word.strip().lower():
        raise LLMDecisionError(
            f"word 不匹配：期望 {word!r}，实际 {decision.word!r}"
        )

    primary = decision.primary
    supplement = decision.supplement

    assessment_ids = [item.example_id for item in decision.candidate_assessments]
    if len(set(assessment_ids)) != len(assessment_ids):
        raise LLMDecisionError("candidate_assessments 中存在重复的 example_id")
    for assessment in decision.candidate_assessments:
        if assessment.example_id not in candidate_ids:
            raise LLMDecisionError(
                f"candidate_assessments 中的 {assessment.example_id!r} 不在候选中"
            )
    if primary.example_quality is not None and candidate_ids:
        missing = candidate_ids - set(assessment_ids)
        if missing:
            raise LLMDecisionError(
                "candidate_assessments 缺少候选："
                + ", ".join(sorted(missing))
            )

    if decision.recommendation == "create":
        if not primary.example_id:
            raise LLMDecisionError("recommendation=create 但 primary.example_id 为空")
        if not primary.meaning.strip():
            raise LLMDecisionError("recommendation=create 但 primary.meaning 为空")
        if primary.example_quality == "poor":
            raise LLMDecisionError(
                "recommendation=create 不能使用 example_quality=poor；请改用 fallback"
            )
    if decision.recommendation == "fallback":
        if primary.example_id is not None:
            raise LLMDecisionError("recommendation=fallback 但 primary.example_id 非空")
        if not primary.meaning.strip():
            raise LLMDecisionError("recommendation=fallback 但 primary.meaning 为空")
        if primary.example_quality in ("clear", "acceptable"):
            raise LLMDecisionError(
                "recommendation=fallback 的 example_quality 不能是 clear/acceptable"
            )
        if supplement.action != "none":
            raise LLMDecisionError("recommendation=fallback 时 supplement.action 必须为 none")
        if supplement.example_id is not None or (supplement.meaning or "").strip():
            raise LLMDecisionError(
                "recommendation=fallback 时 supplement 不应带例句或义项"
            )
    if decision.recommendation == "defer":
        if primary.example_id is not None:
            raise LLMDecisionError("recommendation=defer 但 primary.example_id 非空")
        if supplement.action == "create":
            raise LLMDecisionError("defer 时不应创建补卡")

    if primary.example_id is None and supplement.example_id is not None:
        raise LLMDecisionError("没有主卡例句时不应创建补卡")

    # Supplements normally train the common sense when the primary is uncommon.
    # An explicit common_polysemy trigger allows two distinct, high-value common
    # senses (for example trial: 审判 vs 试验/测试). Without that trigger, the
    # reverse-supplement guard still applies.
    if (
        supplement.action in ("create", "needs_review")
        and supplement.example_id is not None
        and not primary.uncommon_sense
        and supplement.trigger != "common_polysemy"
    ):
        raise LLMDecisionError(
            "补卡方向错误：主卡 uncommon_sense=false 时不应创建补卡；"
            "两个常见义项拆分必须设置 supplement.trigger=common_polysemy"
        )

    if primary.example_id is not None:
        if primary.example_id not in candidate_ids:
            raise LLMDecisionError(
                f"primary.example_id {primary.example_id!r} 不在候选中"
            )
        if not primary.meaning.strip():
            raise LLMDecisionError("primary.example_id 存在但 primary.meaning 为空")

    if supplement.action == "create":
        if not supplement.example_id:
            raise LLMDecisionError("supplement.action=create 但 example_id 为空")
        if not (supplement.meaning or "").strip():
            raise LLMDecisionError("supplement.action=create 但 meaning 为空")
        if supplement.example_id not in candidate_ids:
            raise LLMDecisionError(
                f"supplement.example_id {supplement.example_id!r} 不在候选中"
            )
        if supplement.example_id == primary.example_id:
            raise LLMDecisionError("补卡与主卡使用了同一 example_id")
    elif supplement.action in ("none", "no_suitable_example"):
        if supplement.example_id is not None or (supplement.meaning or "").strip():
            raise LLMDecisionError(
                f"supplement.action={supplement.action} 但 example_id/meaning 非空"
            )
    elif supplement.action == "needs_review" and supplement.example_id is not None:
        if supplement.example_id not in candidate_ids:
            raise LLMDecisionError(
                f"supplement.example_id {supplement.example_id!r} 不在候选中"
            )
        if not (supplement.meaning or "").strip():
            raise LLMDecisionError(
                "supplement.action=needs_review 且 example_id 非空，但 meaning 为空"
            )
        if supplement.example_id == primary.example_id:
            raise LLMDecisionError("补卡与主卡使用了同一 example_id")


def _cache_key(
    payload: dict[str, Any], system_prompt: str, model: str, temperature: float
) -> str:
    blob = json.dumps(
        {
            "payload": payload,
            "prompt": system_prompt,
            "model": model,
            "temperature": temperature,
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _load_cached(path: Path) -> LLMResponse | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return LLMResponse(
            content=data["content"],
            data=data["data"],
            usage=LLMUsage(**data.get("usage", {})),
            attempts=0,
        )
    except (KeyError, TypeError, ValueError, json.JSONDecodeError):
        return None


def _save_cached(path: Path, response: LLMResponse) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "content": response.content,
                "data": response.data,
                "usage": response.usage.model_dump(),
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def _save_raw(
    path: Path, word: str, response: LLMResponse, cached: bool
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "word": word,
                "cached": cached,
                "attempts": response.attempts,
                "usage": response.usage.model_dump(),
                "content": response.content,
                "data": response.data,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def _add_usage(left: LLMUsage, right: LLMUsage) -> LLMUsage:
    return LLMUsage(
        prompt_tokens=left.prompt_tokens + right.prompt_tokens,
        completion_tokens=left.completion_tokens + right.completion_tokens,
        total_tokens=left.total_tokens + right.total_tokens,
    )


def _safe_name(word: str) -> str:
    return re.sub(r"[^\w\-]+", "_", word, flags=re.UNICODE)


def draft_one(
    word: str,
    payload: dict[str, Any],
    candidate_ids: set[str],
    client: LLMClient,
    system_prompt: str,
    *,
    max_schema_retries: int = MAX_SCHEMA_RETRIES,
) -> tuple[LLMDecision, LLMResponse, int]:
    base_user = build_user_message(payload)
    total_attempts = 0
    last_error = ""

    for schema_attempt in range(1, max_schema_retries + 2):
        user = base_user
        if schema_attempt > 1:
            user = (
                base_user
                + "\n\n你上一次的输出未通过校验："
                + last_error
                + "\n请只返回修正后的 JSON。"
            )
        response = client.chat_json(system_prompt, user)
        total_attempts += response.attempts
        try:
            decision = LLMDecision.model_validate(response.data)
            validate_decision(decision, word, candidate_ids)
            return decision, response, total_attempts
        except (ValidationError, LLMDecisionError) as exc:
            last_error = str(exc)
            continue

    raise LLMDecisionError(f"{word}: 模型输出未通过校验：{last_error}")


def run_drafts(
    batch: str,
    candidates: CandidatesFile,
    records: list[WordRecord],
    master_records: list[MasterRecord],
    client: LLMClient,
    system_prompt: str,
    *,
    model: str,
    temperature: float = 0.0,
    limit: int | None = None,
    word: str | None = None,
    cache_dir: Path | None = None,
    raw_dir: Path | None = None,
    concurrency: int = 10,
    repair_prompt: str = "",
    max_chars: int = 240,
) -> DraftsFile:
    if not 1 <= concurrency <= 20:
        raise ValueError("concurrency 必须在 1 到 20 之间")
    records_by_word = {record.word.strip().lower(): record for record in records}
    master_by_word = grouped_by_word(master_records)
    selected = candidates.words
    if word:
        selected = [item for item in selected if item.word.lower() == word.lower()]
    if limit is not None:
        selected = selected[:limit]

    def work(item) -> tuple[
        WordDraft | None,
        list[str],
        list[str],
        LLMUsage,
        LLMUsage,
    ]:
        local_warnings: list[str] = []
        local_failures: list[str] = []
        record = records_by_word.get(item.word.strip().lower())
        previous = master_by_word.get(item.word.strip().lower(), [])

        if not item.candidates:
            decision = LLMDecision(
                word=item.word,
                recommendation="defer",
                primary=LLMPrimary(
                    example_id=None, meaning="", reason="no_candidate"
                ),
                supplement=LLMSupplement(),
            )
            local_warnings.append(f"{item.word}: 没有候选例句，直接进入延迟队列")
            return (
                WordDraft(
                    word=item.word,
                    decision=decision,
                    usage=LLMUsage(),
                    attempts=0,
                ),
                local_warnings,
                local_failures,
                LLMUsage(),
                LLMUsage(),
            )

        payload = build_payload(item, record, previous)
        candidate_ids = {candidate.example_id for candidate in item.candidates}
        cache_path = (
            cache_dir / f"{_cache_key(payload, system_prompt, model, temperature)}.json"
            if cache_dir
            else None
        )
        response = _load_cached(cache_path) if cache_path else None
        cached = False
        decision: LLMDecision | None = None
        attempts = 0

        if response is not None:
            try:
                decision = LLMDecision.model_validate(response.data)
                validate_decision(decision, item.word, candidate_ids)
                cached = True
            except (ValidationError, LLMDecisionError):
                # The cached decision predates a validation-rule change; refetch.
                response = None

        if response is None:
            try:
                decision, response, attempts = draft_one(
                    item.word, payload, candidate_ids, client, system_prompt
                )
            except (LLMConfigurationError, LLMAuthError):
                raise
            except (LLMError, LLMDecisionError, ValidationError) as exc:
                local_failures.append(f"{item.word}: {exc}")
                return None, local_warnings, local_failures, LLMUsage(), LLMUsage()

        if decision is None:
            local_failures.append(f"{item.word}: 未产生决策")
            return None, local_warnings, local_failures, LLMUsage(), LLMUsage()

        if cache_path is not None and not cached:
            _save_cached(cache_path, response)

        raw_path = ""
        if raw_dir is not None:
            path = raw_dir / f"{_safe_name(item.word)}.json"
            _save_raw(path, item.word, response, cached)
            raw_path = str(path)

        usage = response.usage if not cached else LLMUsage()
        cached_usage = response.usage if cached else LLMUsage()
        return (
            WordDraft(
                word=item.word,
                decision=decision,
                usage=usage,
                attempts=attempts,
                cached=cached,
                raw_path=raw_path,
            ),
            local_warnings,
            local_failures,
            usage,
            cached_usage,
        )

    if concurrency == 1:
        results = [work(item) for item in selected]
    else:
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            results = list(pool.map(work, selected))

    drafts: list[WordDraft] = []
    warnings: list[str] = []
    failures: list[str] = []
    total = LLMUsage()
    cached_total = LLMUsage()
    for draft, local_warnings, local_failures, usage, cached_usage in results:
        warnings.extend(local_warnings)
        failures.extend(local_failures)
        total = _add_usage(total, usage)
        cached_total = _add_usage(cached_total, cached_usage)
        if draft is not None:
            drafts.append(draft)

    if repair_prompt:
        item_by_word = {item.word.strip().lower(): item for item in selected}
        for draft in drafts:
            decision = draft.decision
            supplement = decision.supplement
            if (
                decision.recommendation not in ("create", "needs_review")
                or not decision.primary.example_id
                or supplement.action not in (
                    "none",
                    "no_suitable_example",
                    "needs_review",
                )
                or supplement.example_id
            ):
                continue
            item = item_by_word.get(draft.word.strip().lower())
            record = records_by_word.get(draft.word.strip().lower())
            if (
                item is None
                or len(item.senses) < 2
                or record is None
                or not record.fallback_examples
            ):
                continue

            payload = build_supplement_repair_payload(item, record, draft)
            repair_cache_path = (
                cache_dir
                / f"{_cache_key(payload, repair_prompt, model, temperature)}.json"
                if cache_dir
                else None
            )
            response = _load_cached(repair_cache_path) if repair_cache_path else None
            repair: SupplementRepairDecision | None = None
            cached_repair = False
            if response is not None:
                try:
                    repair = SupplementRepairDecision.model_validate(response.data)
                    cached_repair = True
                except ValidationError:
                    response = None
            if response is None:
                try:
                    response = client.chat_json(
                        repair_prompt, build_user_message(payload)
                    )
                    repair = SupplementRepairDecision.model_validate(response.data)
                except (LLMConfigurationError, LLMAuthError):
                    raise
                except (LLMError, ValidationError) as exc:
                    warnings.append(
                        f"{draft.word}: supplement repair 调用失败：{exc}"
                    )
                    continue
                if repair_cache_path is not None:
                    _save_cached(repair_cache_path, response)

            if repair is None or repair.action != "create":
                continue
            evidence = {
                example.example_id: example
                for example in record.fallback_examples[:8]
            }
            example = evidence.get(repair.example_id or "")
            meaning = (repair.meaning or "").strip()
            if example is None or not meaning:
                warnings.append(
                    f"{draft.word}: supplement repair 结果无效，保留原草稿"
                )
                continue
            if not any(
                candidate.example_id == example.example_id
                for candidate in item.candidates
            ):
                item.candidates.append(
                    CandidateExample(
                        **example.model_dump(),
                        flags=quality_flags(example, max_chars),
                    )
                )
                item.notes.append("supplement_repair_longman")
            decision.supplement = LLMSupplement(
                action="create",
                trigger=(
                    "uncommon_sense"
                    if decision.primary.uncommon_sense
                    else "common_polysemy"
                ),
                example_id=example.example_id,
                meaning=meaning,
                reason=repair.reason or "Longman supplement repair",
            )
            repair_usage = response.usage
            if cached_repair:
                cached_total = _add_usage(cached_total, repair_usage)
            else:
                total = _add_usage(total, repair_usage)
            warnings.append(
                f"{draft.word}: supplement repaired from {example.source} "
                f"({example.example_id})"
            )

    return DraftsFile(
        batch=batch,
        prompt_version=PROMPT_VERSION,
        model=model,
        words=drafts,
        usage=total,
        cached_usage=cached_total,
        warnings=warnings,
        failures=failures,
    )


def enqueue_defer(
    queue,
    *,
    batch: str,
    item: WordCandidates,
    reason: str,
    note: str,
) -> None:
    blocked: list[BlockedExample] = []
    for excluded in item.excluded:
        if excluded.reason not in ("cross_batch_duplicate", "allocated_to_other_word"):
            continue
        if not excluded.owner_word:
            continue
        blocked.append(
            BlockedExample(
                example_id=excluded.example_id,
                owner_word=excluded.owner_word,
                owner_batch=excluded.owner_batch or "",
                owner_type=excluded.owner_type or "",
                source=excluded.source,
                en=excluded.en,
            )
        )
    upsert_entry(
        queue,
        word=item.word,
        batch=batch,
        reason=reason,
        blocked_by=blocked[:10],
        available_candidates=[candidate.example_id for candidate in item.candidates],
        note=note,
        today=batch,
    )


def make_accepted_card(
    *,
    batch: str,
    word: str,
    card_type: str,
    candidate: CandidateExample,
    meaning: str,
    uncommon_sense: bool,
    confidence: str,
    needs_review: bool,
    reason: str,
    drafts: DraftsFile,
    review_status: str = "auto-accepted",
    reviewed_by: str | None = None,
    human_override: dict | None = None,
    example_quality: ExampleQuality | None = None,
    example_issues: list[str] | None = None,
    target_usage_clarity: ExampleQuality | None = None,
    sentence_complexity: SentenceComplexity | None = None,
    decoupled: bool | None = None,
    candidate_assessments: list[LLMCandidateAssessment] | None = None,
) -> AcceptedCard:
    return AcceptedCard(
        card_id=f"{batch}:{word}:{card_type}",
        batch=batch,
        word=word,
        type=card_type,
        example_id=candidate.example_id,
        meaning=meaning,
        uncommon_sense=uncommon_sense,
        front_en_plain=candidate.en,
        translation=candidate.zh,
        confidence=confidence,
        needs_review=needs_review,
        llm_decision=reason,
        human_override=human_override,
        authored_by="llm",
        reviewed_by=reviewed_by,
        review_status=review_status,
        prompt_version=drafts.prompt_version,
        model=drafts.model,
        example_quality=example_quality,
        example_issues=example_issues or [],
        target_usage_clarity=target_usage_clarity,
        sentence_complexity=sentence_complexity,
        decoupled=decoupled,
        candidate_assessments=candidate_assessments or [],
    )


def make_fallback_card(
    *,
    batch: str,
    word: str,
    decision: LLMDecision,
    drafts: DraftsFile,
    reviewed: bool = False,
    review_status: str = "auto-accepted",
    reviewed_by: str | None = None,
    human_override: dict | None = None,
) -> AcceptedCard:
    primary = decision.primary
    return AcceptedCard(
        card_id=f"{batch}:{word}:fallback",
        batch=batch,
        word=word,
        type="fallback",
        example_id=None,
        meaning=primary.meaning,
        uncommon_sense=False,
        front_en_plain="",
        translation="",
        confidence=primary.confidence,
        needs_review=not reviewed,
        llm_decision=primary.reason,
        human_override=human_override,
        authored_by="llm",
        reviewed_by=reviewed_by,
        review_status=review_status,
        prompt_version=drafts.prompt_version,
        model=drafts.model,
        example_quality=primary.example_quality,
        example_issues=primary.example_issues,
        target_usage_clarity=primary.target_usage_clarity,
        sentence_complexity=primary.sentence_complexity,
        decoupled=primary.decoupled,
        candidate_assessments=decision.candidate_assessments,
    )


def cards_from_decision(
    *,
    batch: str,
    word: str,
    item: WordCandidates,
    decision: LLMDecision,
    drafts: DraftsFile,
    reviewed: bool = False,
    review_status: str = "auto-accepted",
    reviewed_by: str | None = None,
) -> tuple[list[AcceptedCard], list[str]]:
    """Build the primary/supplement cards for one decision.

    The caller decides whether a deferral is enqueued. `reviewed=True` means a
    human approved the draft, so risk flags no longer force `needs_review`.
    """
    cards: list[AcceptedCard] = []
    warnings: list[str] = []
    candidate_map = {candidate.example_id: candidate for candidate in item.candidates}
    primary = decision.primary
    supplement = decision.supplement

    if decision.recommendation == "fallback":
        cards.append(
            make_fallback_card(
                batch=batch,
                word=word,
                decision=decision,
                drafts=drafts,
                reviewed=reviewed,
                review_status=review_status,
                reviewed_by=reviewed_by,
            )
        )
        return cards, warnings

    if decision.recommendation == "defer" or primary.example_id is None:
        return cards, warnings

    candidate = candidate_map.get(primary.example_id)
    if candidate is None:
        warnings.append(f"{word}: 主卡例句 {primary.example_id} 不存在，跳过")
        return cards, warnings

    primary_risk = [flag for flag in candidate.flags if flag in RISK_FLAGS]
    primary_reason = primary.reason
    if primary_risk:
        action = "人工已确认" if reviewed else "已标记复核"
        warnings.append(
            f"{word}: 主卡例句带风险标记 {', '.join(primary_risk)}，{action}"
        )
        primary_reason = f"{primary_reason}；代码复核标记：{', '.join(primary_risk)}"
    primary_needs_review = (
        not reviewed
        and (
            primary.needs_review
            or decision.recommendation == "needs_review"
            or bool(primary_risk)
        )
    )
    cards.append(
        make_accepted_card(
            batch=batch,
            word=word,
            card_type="primary",
            candidate=candidate,
            meaning=primary.meaning,
            uncommon_sense=primary.uncommon_sense,
            confidence=primary.confidence,
            needs_review=primary_needs_review,
            reason=primary_reason,
            drafts=drafts,
            review_status=review_status,
            reviewed_by=reviewed_by,
            example_quality=primary.example_quality,
            example_issues=primary.example_issues,
            target_usage_clarity=primary.target_usage_clarity,
            sentence_complexity=primary.sentence_complexity,
            decoupled=primary.decoupled,
            candidate_assessments=decision.candidate_assessments,
        )
    )

    if (
        supplement.action in ("create", "needs_review")
        and supplement.example_id is not None
        and not primary.uncommon_sense
        and supplement.trigger != "common_polysemy"
    ):
        warnings.append(f"{word}: 反向补卡（主卡 uncommon_sense=false），已跳过补卡")
    elif supplement.action == "create":
        supplement_candidate = candidate_map.get(supplement.example_id or "")
        if (
            supplement_candidate is None
            or supplement.example_id == primary.example_id
            or not (supplement.meaning or "").strip()
        ):
            warnings.append(f"{word}: 补卡例句/义项无效，已跳过补卡")
        else:
            supplement_risk = [
                flag for flag in supplement_candidate.flags if flag in RISK_FLAGS
            ]
            supplement_reason = supplement.reason
            if supplement_risk:
                action = "人工已确认" if reviewed else "已标记复核"
                warnings.append(
                    f"{word}: 补卡例句带风险标记 {', '.join(supplement_risk)}，"
                    f"{action}"
                )
                supplement_reason = (
                    f"{supplement_reason}；代码复核标记："
                    f"{', '.join(supplement_risk)}"
                )
            cards.append(
                make_accepted_card(
                    batch=batch,
                    word=word,
                    card_type="supplement",
                    candidate=supplement_candidate,
                    meaning=supplement.meaning or "",
                    uncommon_sense=False,
                    confidence=primary.confidence,
                    needs_review=(
                        not reviewed
                        and (primary_needs_review or bool(supplement_risk))
                    ),
                    reason=supplement_reason,
                    drafts=drafts,
                    review_status=review_status,
                    reviewed_by=reviewed_by,
                )
            )
    elif supplement.action == "needs_review":
        if supplement.example_id and (supplement.meaning or "").strip():
            supplement_candidate = candidate_map.get(supplement.example_id)
            if (
                supplement_candidate is None
                or supplement.example_id == primary.example_id
            ):
                warnings.append(f"{word}: 待复核补卡例句无效")
            else:
                cards.append(
                    make_accepted_card(
                        batch=batch,
                        word=word,
                        card_type="supplement",
                        candidate=supplement_candidate,
                        meaning=supplement.meaning or "",
                        uncommon_sense=False,
                        confidence=primary.confidence,
                        needs_review=not reviewed,
                        reason=supplement.reason,
                        drafts=drafts,
                        review_status=review_status,
                        reviewed_by=reviewed_by,
                    )
                )
        else:
            warnings.append(f"{word}: 待复核补卡缺少例句或义项，未生成补卡")
    elif supplement.action == "no_suitable_example":
        warnings.append(f"{word}: 补卡缺失（no_suitable_example）")

    return cards, warnings


def accept_drafts(
    batch: str,
    drafts: DraftsFile,
    candidates: CandidatesFile,
    settings,
) -> tuple[AcceptedFile, list[str]]:
    queue = load_queue(settings.deferred_path)
    candidates_by_word = {item.word.lower(): item for item in candidates.words}
    cards: list[AcceptedCard] = []
    warnings: list[str] = []
    card_ids: set[str] = set()

    for draft in drafts.words:
        word = draft.word
        item = candidates_by_word.get(word.lower())
        if item is None:
            warnings.append(f"{word}: 不在候选文件中，跳过")
            continue
        decision = draft.decision
        primary = decision.primary

        if decision.recommendation == "defer" or (
            decision.recommendation != "fallback" and primary.example_id is None
        ):
            reason = (
                "no_suitable_example"
                if decision.recommendation == "defer"
                else "needs_review_no_example"
            )
            enqueue_defer(
                queue,
                batch=batch,
                item=item,
                reason=reason,
                note=primary.reason or reason,
            )
            warnings.append(f"{word}: 进入延迟队列（{reason}）")
            continue

        word_cards, word_warnings = cards_from_decision(
            batch=batch,
            word=word,
            item=item,
            decision=decision,
            drafts=drafts,
        )
        warnings.extend(word_warnings)
        for card in word_cards:
            if card.card_id not in card_ids:
                cards.append(card)
                card_ids.add(card.card_id)

    save_queue(settings.deferred_path, queue)

    notes = [
        f"P1a auto-accept; model={drafts.model}; prompt={drafts.prompt_version}",
    ]
    if drafts.failures:
        notes.append(f"LLM failures: {len(drafts.failures)}")
    return AcceptedFile(batch=batch, cards=cards, notes=notes), warnings
