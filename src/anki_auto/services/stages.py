"""UI-agnostic stage implementations used by the CLI and future GUI.

These functions read/write the documented artifacts but never print. Callers
receive structured outcomes and decide how to present them.
"""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from pydantic import TypeAdapter

from ..card_builder import (
    build_card,
    build_fallback,
    render_cards_text,
    write_cards_text,
)
from ..config import Settings, quality_rule_source
from ..dedup import (
    find_duplicate_fronts,
    load_master,
    master_front_owners,
    unmerged_accepted_records,
)
from ..deferred import load_queue, open_words, resolve_entry, save_queue
from ..eudic_parser import build_records, inspect_batch
from ..examples import front_key
from ..llm_client import load_prompt
from ..llm_decision import (
    PROMPT_VERSION,
    SUPPLEMENT_REPAIR_PROMPT_VERSION,
    run_drafts,
)
from ..master import build_delta, merge_delta, save_delta
from ..models import (
    AcceptedCard,
    AcceptedFile,
    CandidatesFile,
    CardLine,
    DraftsFile,
    InspectionReport,
    MasterDelta,
    Plan,
    ReviewFile,
    ValidationResult,
    WordRecord,
)
from ..planner import build_candidates, build_plan, load_skip_rules
from ..reports import build_report, git_commit, write_reports
from ..review import accept_with_review, load_review, pending_items
from ..validators import validate_cards_file

TAG_PAT = re.compile(r"<[^>]+>")
MAX_STAGE_CANDIDATES = 5


class StageError(Exception):
    """A stage could not produce its artifacts."""

    def __init__(self, message: str, *, errors: list[str] | None = None) -> None:
        super().__init__(message)
        self.errors = errors or [message]


class ReviewPendingError(StageError):
    """Build was requested before the review queue was empty."""

    def __init__(self, pending) -> None:
        super().__init__("复核未完成")
        self.pending = pending


@dataclass
class DraftOutcome:
    drafts: DraftsFile
    accepted: AcceptedFile | None
    review: ReviewFile | None
    warnings: list[str] = field(default_factory=list)
    accepted_path: Path | None = None
    review_path: Path | None = None


@dataclass
class BuildOutcome:
    batch: str
    accepted: AcceptedFile
    cards: list[CardLine]
    delta: MasterDelta
    out_path: Path
    warnings: list[str] = field(default_factory=list)
    resolved: list[str] = field(default_factory=list)


@dataclass
class VerifyOutcome:
    validation: ValidationResult
    report: dict
    json_path: Path
    markdown_path: Path
    cards: list[CardLine]
    accepted: AcceptedFile
    warnings: list[str] = field(default_factory=list)


def write_model(path: Path, model) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(model.model_dump_json(indent=2) + "\n", encoding="utf-8")


def read_model(path: Path, model_type):
    return model_type.model_validate_json(path.read_text(encoding="utf-8"))


def read_records(path: Path) -> list[WordRecord]:
    return TypeAdapter(list[WordRecord]).validate_json(path.read_text(encoding="utf-8"))


def require(path: Path, hint: str) -> None:
    if not path.exists():
        raise StageError(f"缺少 {path}，请先运行 {hint}")


def cards_output_path(settings: Settings, batch: str) -> Path:
    return settings.out_dir(batch) / f"Anki真题词汇卡_{batch}_例句版.txt"


def review_path(settings: Settings, batch: str) -> Path:
    return settings.runs_dir(batch) / "review.json"


def find_candidate(candidates: CandidatesFile, word: str, example_id: str | None):
    if example_id is None:
        return None
    for item in candidates.words:
        if item.word != word:
            continue
        for candidate in item.candidates:
            if candidate.example_id == example_id:
                return candidate
    return None


def source_file_for(inspection: InspectionReport) -> str:
    for item in inspection.files:
        if item.role == "cet":
            return Path(item.path).name
    return Path(inspection.files[0].path).name if inspection.files else "unknown"


def is_llm_authored(card: AcceptedCard) -> bool:
    if card.authored_by is not None:
        return card.authored_by == "llm"
    return card.model != "manual" or card.prompt_version != "p0_manual"


DATE_SUFFIX_PAT = re.compile(r"\s*\[\d{4}-\d{2}-\d{2}\]\s*$")


def pairs_from_cards_file(path: Path) -> list[tuple[str, str]]:
    text = path.read_text(encoding="utf-8")
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines = lines[:-1]
    pairs: list[tuple[str, str]] = []
    for line in lines[2:]:
        if line.count("\t") != 1:
            continue
        front, back = line.split("\t")
        word = back.split(":", 1)[0].strip()
        plain = DATE_SUFFIX_PAT.sub("", TAG_PAT.sub("", front))
        pairs.append((word, plain))
    return pairs


def run_inspect(batch: str, raw_dir: Path, settings: Settings) -> InspectionReport:
    inspection = inspect_batch(batch, raw_dir)
    records, warnings = build_records(batch, raw_dir)
    inspection.warnings.extend(warnings)
    runs_dir = settings.runs_dir(batch)
    write_model(runs_dir / "inspection_report.json", inspection)
    (runs_dir / "words.json").write_text(
        json.dumps(
            [record.model_dump() for record in records], ensure_ascii=False, indent=2
        )
        + "\n",
        encoding="utf-8",
    )
    return inspection


def run_plan(batch: str, settings: Settings) -> Plan:
    runs_dir = settings.runs_dir(batch)
    words_path = runs_dir / "words.json"
    require(words_path, "inspect")
    records = read_records(words_path)
    master = load_master(settings.master_path)
    plan_master = master + unmerged_accepted_records(
        settings.accepted_root, master, exclude_batch=batch
    )
    plan = build_plan(
        records,
        plan_master,
        batch,
        limit=settings.max_example_chars,
        deferred_queue=load_queue(settings.deferred_path),
    )
    write_model(runs_dir / "plan.json", plan)
    return plan


def run_candidates(
    batch: str, settings: Settings, *, limit: int = MAX_STAGE_CANDIDATES
) -> CandidatesFile:
    runs_dir = settings.runs_dir(batch)
    words_path = runs_dir / "words.json"
    plan_path = runs_dir / "plan.json"
    require(words_path, "inspect")
    require(plan_path, "plan")
    records = read_records(words_path)
    plan = read_model(plan_path, Plan)
    master = load_master(settings.master_path)
    dedup_master = master + unmerged_accepted_records(
        settings.accepted_root, master, exclude_batch=batch
    )
    skip_rules = load_skip_rules(quality_rule_source(settings))
    candidates = build_candidates(
        records,
        plan,
        dedup_master,
        skip_rules,
        limit=limit,
        max_chars=settings.max_example_chars,
    )
    write_model(runs_dir / "candidates.json", candidates)
    return candidates


def run_draft(
    batch: str,
    settings: Settings,
    client,
    *,
    limit: int | None = None,
    word: str | None = None,
    no_cache: bool = False,
    accepted_out: str | Path | None = None,
    accept: bool = True,
    review: bool = True,
    concurrency: int = 10,
) -> DraftOutcome:
    runs_dir = settings.runs_dir(batch)
    require(runs_dir / "candidates.json", "candidates")
    require(runs_dir / "plan.json", "plan")
    require(runs_dir / "words.json", "inspect")

    candidates = read_model(runs_dir / "candidates.json", CandidatesFile)
    records = read_records(runs_dir / "words.json")
    master = load_master(settings.master_path)
    system_prompt = load_prompt(settings.prompts_root / f"{PROMPT_VERSION}.md")
    repair_prompt = load_prompt(
        settings.prompts_root / f"{SUPPLEMENT_REPAIR_PROMPT_VERSION}.md"
    )
    cache_dir = None if no_cache else runs_dir / "llm_cache"
    drafts = run_drafts(
        batch,
        candidates,
        records,
        master,
        client,
        system_prompt,
        model=settings.llm_model,
        temperature=settings.llm_temperature,
        limit=limit,
        word=word,
        cache_dir=cache_dir,
        raw_dir=runs_dir / "llm_raw",
        concurrency=concurrency,
        repair_prompt=repair_prompt,
        max_chars=settings.max_example_chars,
    )
    write_model(runs_dir / "candidates.json", candidates)
    write_model(runs_dir / "drafts.json", drafts)
    if not accept:
        return DraftOutcome(drafts=drafts, accepted=None, review=None)

    accepted, review_file, warnings = accept_with_review(
        batch, drafts, candidates, settings, enabled=review
    )
    review_file_path = review_path(settings, batch)
    if review_file_path.exists():
        backup = runs_dir / f"review_before_accept_{datetime.now():%Y%m%d_%H%M%S}.json"
        shutil.copy2(review_file_path, backup)
        warnings.append(f"已备份旧 review：{backup}")
    write_model(review_file_path, review_file)

    accepted_path = (
        Path(accepted_out) if accepted_out else settings.accepted_path(batch)
    )
    if accepted_path.exists():
        backup = (
            runs_dir / f"accepted_before_auto_{datetime.now():%Y%m%d_%H%M%S}.json"
        )
        shutil.copy2(accepted_path, backup)
        warnings.append(f"已备份旧 accepted：{backup}")
    write_model(accepted_path, accepted)
    return DraftOutcome(
        drafts=drafts,
        accepted=accepted,
        review=review_file,
        warnings=warnings,
        accepted_path=accepted_path,
        review_path=review_file_path,
    )


def _batch_date(batch: str) -> str:
    match = re.search(r"(\d{4}-\d{2}-\d{2})", batch)
    return match.group(1) if match else datetime.now().strftime("%Y-%m-%d")


def build_cards(
    accepted: AcceptedFile,
    candidates: CandidatesFile,
    plan: Plan,
    settings: Settings,
) -> tuple[list[CardLine], list[str], list[str]]:
    cards: list[CardLine] = []
    errors: list[str] = []
    warnings: list[str] = []
    date_suffix = _batch_date(plan.batch)
    new_words = {word.strip().lower() for word in plan.new_words}
    card_ids: set[str] = set()
    primary_examples: dict[str, str | None] = {
        item.word: item.example_id for item in accepted.cards if item.type == "primary"
    }

    for item in accepted.cards:
        if item.card_id in card_ids:
            errors.append(f"重复的 card_id：{item.card_id}")
            continue
        card_ids.add(item.card_id)

        if item.word.strip().lower() not in new_words:
            errors.append(f"{item.word}: 不在本批次新词中（老词默认不出卡）")
            continue

        if item.type == "fallback":
            if item.example_id is not None:
                errors.append(f"{item.card_id}: 兜底卡不应带 example_id")
            cards.append(
                build_fallback(
                    card_id=item.card_id, word=item.word, meaning=item.meaning
                )
            )
            continue

        candidate = find_candidate(candidates, item.word, item.example_id)
        if candidate is None:
            errors.append(f"{item.card_id}: example_id {item.example_id} 不在候选中")
            continue

        if item.front_en_plain and item.front_en_plain.strip() != candidate.en.strip():
            warnings.append(f"{item.card_id}: front_en_plain 与候选不一致，已按候选重建")
        if item.translation and item.translation.strip() != candidate.zh.strip():
            warnings.append(f"{item.card_id}: translation 与候选不一致，已按候选重建")

        if (
            item.type == "supplement"
            and item.example_id is not None
            and primary_examples.get(item.word) == item.example_id
        ):
            errors.append(f"{item.card_id}: 补卡与常规卡使用了同一例句")
            continue

        card = build_card(
            card_id=item.card_id,
            card_type=item.type,
            word=item.word,
            english=candidate.en,
            translation=candidate.zh,
            meaning=item.meaning,
            uncommon_sense=item.uncommon_sense,
            max_chars=settings.max_example_chars,
            date_suffix=date_suffix,
        )
        if card is None:
            errors.append(
                f"{item.card_id}: 截断到 {settings.max_example_chars} 字符后生词消失，例句不可用"
            )
            continue
        if item.needs_review:
            warnings.append(f"{item.card_id}: needs_review=true，需人工确认")
        cards.append(card)

    return cards, errors, warnings


def _load_accepted_for_build(
    batch: str, settings: Settings, accepted_path: str | None
) -> AcceptedFile:
    path = Path(accepted_path) if accepted_path else settings.accepted_path(batch)
    if not path.exists():
        raise StageError(f"缺少事实来源：{path}")
    try:
        accepted = read_model(path, AcceptedFile)
    except Exception as exc:
        raise StageError(f"accepted.json 校验失败：{exc}") from exc
    if accepted.batch != batch:
        raise StageError(
            f"accepted.json 批次为 {accepted.batch}，与 --batch {batch} 不一致"
        )
    return accepted


def run_build(
    batch: str,
    settings: Settings,
    *,
    accepted_path: str | None = None,
    out: str | None = None,
) -> BuildOutcome:
    review = (
        load_review(review_path(settings, batch))
        if review_path(settings, batch).exists()
        else None
    )
    pending = pending_items(review)
    if pending:
        raise ReviewPendingError(pending)

    runs_dir = settings.runs_dir(batch)
    require(runs_dir / "candidates.json", "candidates")
    require(runs_dir / "plan.json", "plan")
    candidates = read_model(runs_dir / "candidates.json", CandidatesFile)
    plan = read_model(runs_dir / "plan.json", Plan)
    accepted = _load_accepted_for_build(batch, settings, accepted_path)

    cards, errors, warnings = build_cards(accepted, candidates, plan, settings)
    if errors:
        raise StageError("构建失败", errors=errors)

    deferred_queue = load_queue(settings.deferred_path)
    deferred_open = open_words(deferred_queue)
    cards.sort(key=lambda card: card.word.strip().lower() in deferred_open)
    out_path = Path(out) if out else cards_output_path(settings, batch)
    write_cards_text(out_path, render_cards_text(cards))

    inspection_path = runs_dir / "inspection_report.json"
    source_file = "unknown"
    if inspection_path.exists():
        source_file = source_file_for(read_model(inspection_path, InspectionReport))
    delta = build_delta(cards, accepted.cards, batch=batch, source_file=source_file)
    save_delta(runs_dir / "master_delta.json", delta)

    resolved: list[str] = []
    for card in cards:
        if card.type in ("primary", "supplement", "fallback") and resolve_entry(
            deferred_queue,
            word=card.word,
            batch=batch,
            card_id=card.card_id,
        ):
            resolved.append(card.word)
    if resolved:
        save_queue(settings.deferred_path, deferred_queue)

    return BuildOutcome(
        batch=batch,
        accepted=accepted,
        cards=cards,
        delta=delta,
        out_path=out_path,
        warnings=warnings,
        resolved=list(dict.fromkeys(resolved)),
    )


def run_verify(
    batch: str,
    settings: Settings,
    *,
    accepted_path: str | None = None,
    out: str | None = None,
) -> VerifyOutcome:
    runs_dir = settings.runs_dir(batch)
    candidates_path = runs_dir / "candidates.json"
    plan_path = runs_dir / "plan.json"
    inspection_path = runs_dir / "inspection_report.json"
    require(candidates_path, "candidates")
    require(plan_path, "plan")

    out_path = Path(out) if out else cards_output_path(settings, batch)
    if not out_path.exists():
        raise StageError(f"缺少卡片文件：{out_path}")

    accepted = _load_accepted_for_build(batch, settings, accepted_path)
    candidates = read_model(candidates_path, CandidatesFile)
    plan = read_model(plan_path, Plan)
    inspection = (
        read_model(inspection_path, InspectionReport)
        if inspection_path.exists()
        else None
    )
    master = load_master(settings.master_path)
    dedup_master = master + unmerged_accepted_records(
        settings.accepted_root, master, exclude_batch=batch
    )

    validation = validate_cards_file(
        out_path,
        max_chars=settings.max_example_chars,
        allow_empty=len(accepted.cards) == 0,
    )
    cards, build_errors, build_warnings = build_cards(
        accepted, candidates, plan, settings
    )
    for error in build_errors:
        validation.errors.append(error)
    if build_errors:
        validation.ok = False

    pairs = pairs_from_cards_file(out_path)
    batch_duplicates = find_duplicate_fronts(pairs, settings.max_example_chars)
    # The master merge replaces this batch's rows idempotently, so rows from the
    # current batch are not cross-batch duplicates. Within-batch collisions are
    # already covered by find_duplicate_fronts above. Excluding the current
    # batch also lets a completed resume run again after a successful merge.
    cross_batch_master = [record for record in dedup_master if record.batch != batch]
    owners = master_front_owners(cross_batch_master, settings.max_example_chars)
    replacement_keys = {
        (record.word.strip().lower(), record.old_batch)
        for record in plan.replacements
    }
    cross_duplicates: list[tuple[str, str]] = []
    replacement_duplicates: list[tuple[str, str]] = []
    for word, english in pairs:
        owner = owners.get(front_key(english, settings.max_example_chars))
        if owner is None:
            continue
        key = (owner.word.strip().lower(), owner.batch)
        if (
            owner.word.strip().lower() == word.strip().lower()
            and key in replacement_keys
        ):
            replacement_duplicates.append((word, english))
        else:
            cross_duplicates.append((word, english))
    if cross_duplicates:
        validation.ok = False
        validation.errors.append(f"跨批重复正面 {len(cross_duplicates)} 条")
    if replacement_duplicates:
        validation.warnings.append(
            f"同词替换正面 {len(replacement_duplicates)} 条"
            "（merge 时替换旧 master 记录）"
        )

    llm_accepted = any(is_llm_authored(card) for card in accepted.cards)
    drafts_path = runs_dir / "drafts.json"
    drafts = (
        read_model(drafts_path, DraftsFile)
        if llm_accepted and drafts_path.exists()
        else None
    )
    if drafts is not None:
        build_warnings = build_warnings + drafts.failures

    llm_usage = None
    if drafts is not None:
        llm_usage = {
            **drafts.usage.model_dump(),
            "cached_prompt_tokens": drafts.cached_usage.prompt_tokens,
            "cached_completion_tokens": drafts.cached_usage.completion_tokens,
            "cached_total_tokens": drafts.cached_usage.total_tokens,
            "api_calls": sum(
                1 for item in drafts.words if not item.cached and item.attempts > 0
            ),
            "cache_hits": sum(1 for item in drafts.words if item.cached),
        }

    report = build_report(
        batch=batch,
        inspection=inspection,
        plan=plan,
        candidates=candidates,
        accepted=accepted,
        cards=cards,
        validation=validation,
        batch_duplicates=batch_duplicates,
        cross_batch_duplicates=cross_duplicates,
        replacement_duplicates=replacement_duplicates,
        build_warnings=build_warnings,
        code_commit=git_commit(settings.project_root),
        deferred_queue=load_queue(settings.deferred_path),
        model=drafts.model if drafts is not None else "manual",
        prompt_version=drafts.prompt_version if drafts is not None else "p0_manual",
        llm_usage=llm_usage,
    )
    json_path, markdown_path = write_reports(runs_dir, report)
    return VerifyOutcome(
        validation=validation,
        report=report,
        json_path=json_path,
        markdown_path=markdown_path,
        cards=cards,
        accepted=accepted,
        warnings=build_warnings,
    )


def run_merge(settings: Settings, batch: str, *, no_merge: bool = False) -> int:
    if no_merge:
        return 0
    delta = read_model(settings.runs_dir(batch) / "master_delta.json", MasterDelta)
    return merge_delta(
        settings.master_path,
        delta,
        backup_path=settings.runs_dir(batch) / "master_before_merge.csv",
    )
