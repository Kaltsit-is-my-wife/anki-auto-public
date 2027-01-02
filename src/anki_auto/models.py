"""中间数据与事实来源的统一 schema（规则手册 §4、§9、§10）。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

CardType = Literal["primary", "supplement", "fallback"]
Confidence = Literal["high", "medium", "low"]
ExampleQuality = Literal["clear", "acceptable", "poor"]
SenseFit = Literal["strong", "partial", "none"]
SentenceComplexity = Literal["simple", "moderate", "complex"]

# Machine-contract version for accepted.json and review.json. Version 2 adds
# the optional P1c clarity/fallback fields; files without the field remain
# readable because those fields are optional.
SCHEMA_VERSION = 2


class Sense(BaseModel):
    num: int
    pos: str
    zh: str


class Example(BaseModel):
    example_id: str
    source: str
    priority: int
    year: int
    en: str
    zh: str
    ordinal: int


class WordRecord(BaseModel):
    word: str
    batch: str
    cet_definition_raw: str = ""
    collins_definition_raw: str = ""
    collins_senses: list[Sense] = Field(default_factory=list)
    examples: list[Example] = Field(default_factory=list)
    fallback_examples: list[Example] = Field(default_factory=list)
    source_files: dict[str, str] = Field(default_factory=dict)


class FileInspection(BaseModel):
    path: str
    role: str
    sha256: str
    size_bytes: int
    header: list[str]
    column_count: int
    row_count: int
    word_column: int
    definition_column: int
    unique_words: int
    duplicate_words: list[str] = Field(default_factory=list)
    empty_definition_count: int = 0
    has_media_title: bool = False
    has_collins_markers: bool = False
    ok: bool = True
    warnings: list[str] = Field(default_factory=list)


class InspectionReport(BaseModel):
    batch: str
    files: list[FileInspection]
    word_count: int
    ok: bool
    warnings: list[str] = Field(default_factory=list)


class MasterRecord(BaseModel):
    word: str
    batch: str
    type: str
    meaning: str = ""
    front_en: str = ""
    translation: str = ""
    source_file: str = ""


class WordPlan(BaseModel):
    word: str
    status: Literal["new", "processed"]
    recommendation: Literal["process", "skip", "review"] = "process"
    previous: list[MasterRecord] = Field(default_factory=list)
    note: str = ""


class ReplacementRecord(BaseModel):
    """An old master row that a forced re-run intends to replace."""

    word: str
    old_batch: str
    old_type: str = ""
    old_front_en: str = ""
    old_meaning: str = ""
    classification: Literal["same_word_replacement"] = "same_word_replacement"


class Plan(BaseModel):
    batch: str
    input_words: int
    new_words: list[str]
    processed_words: list[str]
    words: list[WordPlan]
    deferred_revisits: list[str] = Field(default_factory=list)
    deferred_waiting: list[str] = Field(default_factory=list)
    replacements: list[ReplacementRecord] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class CandidateExample(Example):
    flags: list[str] = Field(default_factory=list)


class ExcludedExample(BaseModel):
    """A candidate example dropped before selection, with the reason."""

    example_id: str
    source: str
    en: str
    zh: str = ""
    reason: str
    detail: str = ""
    owner_word: str | None = None
    owner_batch: str | None = None
    owner_type: str | None = None


class WordCandidates(BaseModel):
    word: str
    senses: list[Sense] = Field(default_factory=list)
    candidates: list[CandidateExample] = Field(default_factory=list)
    excluded: list[ExcludedExample] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    fallback_used: bool = False
    fallback_source: str = ""


class CandidatesFile(BaseModel):
    batch: str
    words: list[WordCandidates]
    warnings: list[str] = Field(default_factory=list)


class BlockedExample(BaseModel):
    """A good example currently owned by an earlier card."""

    example_id: str
    owner_word: str
    owner_batch: str
    owner_type: str = ""
    source: str = ""
    en: str = ""


class DeferredEntry(BaseModel):
    word: str
    deferred_from: str
    reason: str = "no_clean_example"
    blocked_by: list[BlockedExample] = Field(default_factory=list)
    available_candidates: list[str] = Field(default_factory=list)
    status: Literal["open", "resolved"] = "open"
    resolved_in: str | None = None
    resolved_card_id: str | None = None
    note: str = ""
    updated_at: str = ""


class DeferredQueue(BaseModel):
    version: int = 1
    words: list[DeferredEntry] = Field(default_factory=list)


class LLMCandidateAssessment(BaseModel):
    example_id: str
    sense_fit: SenseFit = "partial"
    clarity: ExampleQuality = "acceptable"
    issues: list[str] = Field(default_factory=list)


class AcceptedCard(BaseModel):
    """最终词卡的结构化事实来源（规则手册 §10.2）。"""

    card_id: str
    batch: str
    word: str
    type: CardType
    example_id: str | None = None
    meaning: str = ""
    uncommon_sense: bool = False
    front_en_plain: str = ""
    translation: str = ""
    confidence: Confidence = "high"
    needs_review: bool = False
    llm_decision: str = ""
    human_override: dict | None = None
    authored_by: Literal["human", "claude", "llm"] | None = None
    reviewed_by: str | None = None
    review_status: Literal[
        "unreviewed", "auto-accepted", "approved", "overridden"
    ] = "unreviewed"
    prompt_version: str = "p0_manual"
    model: str = "manual"
    example_quality: ExampleQuality | None = None
    example_issues: list[str] = Field(default_factory=list)
    target_usage_clarity: ExampleQuality | None = None
    sentence_complexity: SentenceComplexity | None = None
    decoupled: bool | None = None
    candidate_assessments: list[LLMCandidateAssessment] = Field(default_factory=list)


class AcceptedFile(BaseModel):
    schema_version: int = SCHEMA_VERSION
    batch: str
    cards: list[AcceptedCard]
    notes: list[str] = Field(default_factory=list)


class LLMPrimary(BaseModel):
    example_id: str | None = None
    meaning: str = ""
    uncommon_sense: bool = False
    confidence: Confidence = "high"
    needs_review: bool = False
    reason: str = ""
    example_quality: ExampleQuality | None = None
    example_issues: list[str] = Field(default_factory=list)
    target_usage_clarity: ExampleQuality | None = None
    sentence_complexity: SentenceComplexity | None = None
    decoupled: bool | None = None


class LLMSupplement(BaseModel):
    action: Literal["none", "create", "no_suitable_example", "needs_review"] = "none"
    trigger: Literal["none", "uncommon_sense", "common_polysemy"] = "none"
    example_id: str | None = None
    meaning: str | None = None
    reason: str = ""


class SupplementRepairDecision(BaseModel):
    """Second-pass decision for a supplement when Longman evidence is supplied."""

    word: str
    action: Literal["create", "no_suitable_example"] = "no_suitable_example"
    example_id: str | None = None
    meaning: str | None = None
    reason: str = ""


class LLMDecision(BaseModel):
    word: str
    recommendation: Literal["create", "defer", "needs_review", "fallback"]
    primary: LLMPrimary
    supplement: LLMSupplement = Field(default_factory=LLMSupplement)
    candidate_assessments: list[LLMCandidateAssessment] = Field(default_factory=list)


class LLMUsage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


class WordDraft(BaseModel):
    word: str
    decision: LLMDecision
    usage: LLMUsage = Field(default_factory=LLMUsage)
    attempts: int = 1
    cached: bool = False
    raw_path: str = ""


class DraftsFile(BaseModel):
    batch: str
    prompt_version: str
    model: str
    words: list[WordDraft] = Field(default_factory=list)
    usage: LLMUsage = Field(default_factory=LLMUsage)
    cached_usage: LLMUsage = Field(default_factory=LLMUsage)
    warnings: list[str] = Field(default_factory=list)
    failures: list[str] = Field(default_factory=list)


ReviewAction = Literal[
    "approve", "approve_primary", "change", "defer", "skip", "fallback"
]


class ReviewDecision(BaseModel):
    """A human decision for one queued word.

    `approve` accepts the draft as-is (including a draft deferral).
    `change` requires a primary candidate; `fallback` produces a sense-only card.
    """

    action: ReviewAction
    primary_example_id: str | None = None
    primary_meaning: str | None = None
    supplement_example_id: str | None = None
    supplement_meaning: str | None = None
    drop_supplement: bool = False
    comment: str = ""
    decided_at: str = ""


class ReviewItem(BaseModel):
    word: str
    reasons: list[str] = Field(default_factory=list)
    draft: LLMDecision
    candidates: list[CandidateExample] = Field(default_factory=list)
    senses: list[Sense] = Field(default_factory=list)
    previous: list[MasterRecord] = Field(default_factory=list)
    status: Literal["pending", "done"] = "pending"
    decision: ReviewDecision | None = None


class ReviewFile(BaseModel):
    schema_version: int = SCHEMA_VERSION
    batch: str
    prompt_version: str
    model: str
    items: list[ReviewItem] = Field(default_factory=list)
    auto_accepted: list[str] = Field(default_factory=list)
    created_at: str = ""
    updated_at: str = ""


class CardLine(BaseModel):
    card_id: str
    word: str
    type: CardType
    front: str
    back: str
    front_en_plain: str = ""
    translation: str = ""


class MasterDelta(BaseModel):
    batch: str
    records: list[MasterRecord] = Field(default_factory=list)


class ValidationResult(BaseModel):
    ok: bool
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    stats: dict[str, int] = Field(default_factory=dict)
