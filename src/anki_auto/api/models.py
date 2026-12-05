"""Stable request, result, and progress contracts for UI adapters."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Literal

from pydantic import BaseModel, Field

from ..models import AcceptedFile, DraftsFile, ReviewFile


class WeeklyRequest(BaseModel):
    """Inputs for one weekly run; settings/home are supplied separately."""

    cet: str | None = None
    collins: str | None = None
    batch: str | None = None
    merge: bool = False
    no_merge: bool = False
    no_review: bool = False
    resume: bool = False
    concurrency: int = 10


class ProgressEvent(BaseModel):
    """A UI-agnostic event emitted while a weekly run proceeds."""

    event: Literal[
        "stage_start", "stage_end", "warning", "review_pending", "result"
    ]
    stage: str = ""
    message: str = ""
    data: dict[str, Any] = Field(default_factory=dict)


class WeeklyResult(BaseModel):
    batch: str = ""
    status: Literal["completed", "review_pending", "failed"] = "failed"
    exit_code: int = 1
    message: str = ""
    cards: int = 0
    review_pending: int = 0
    review_total: int = 0
    review_decided: int = 0
    deferred_open: list[str] = Field(default_factory=list)
    llm_failures: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    inputs: dict[str, Any] = Field(default_factory=dict)
    stages: dict[str, int] = Field(default_factory=dict)
    tokens: dict[str, int] = Field(default_factory=dict)
    cached_tokens: dict[str, int] = Field(default_factory=dict)
    api_calls: int = 0
    cache_hits: int = 0
    master_merged: bool = False
    master_records_for_batch: int = 0
    output: str = ""
    report: str = ""
    summary: dict[str, Any] = Field(default_factory=dict)
    accepted: AcceptedFile | None = None
    review: ReviewFile | None = None
    drafts: DraftsFile | None = None

    def public_summary(self) -> dict[str, Any]:
        """Result without the full accepted/drafts/review payloads."""
        return self.model_dump(
            exclude={"accepted", "review", "drafts"}, mode="json"
        )


ProgressCallback = Callable[[ProgressEvent], None]
