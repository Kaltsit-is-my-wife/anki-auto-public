"""Weekly pipeline orchestration shared by the CLI and future GUI/sidecar."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from ..api.models import ProgressCallback, ProgressEvent, WeeklyRequest, WeeklyResult
from ..config import Settings
from ..deferred import load_queue, open_words
from ..inputs import infer_batch, prepare_raw_inputs
from ..llm_client import (
    LLMAuthError,
    LLMClient,
    LLMConfigurationError,
    build_client,
)
from ..models import AcceptedFile, DraftsFile, ReviewFile
from ..review import load_review, pending_items
from .exports import ExportError, ExportService
from .stages import (
    BuildOutcome,
    DraftOutcome,
    ReviewPendingError,
    StageError,
    cards_output_path,
    read_model,
    require,
    review_path,
    run_build,
    run_candidates,
    run_draft,
    run_inspect,
    run_plan,
    run_verify,
)


def _emit(
    progress: ProgressCallback | None,
    event: str,
    *,
    stage: str = "",
    message: str = "",
    data: dict | None = None,
) -> None:
    if progress is not None:
        progress(
            ProgressEvent(
                event=event,  # type: ignore[arg-type]
                stage=stage,
                message=message,
                data=data or {},
            )
        )


def _write_run_summary(
    settings: Settings,
    batch: str,
    *,
    inputs: dict,
    stages: dict[str, int],
    accepted: AcceptedFile,
    drafts: DraftsFile,
    review: ReviewFile | None,
    merge_count: int = 0,
    master_merged: bool = False,
    status: str = "completed",
) -> dict:
    runs_dir = settings.runs_dir(batch)
    queue = load_queue(settings.deferred_path)
    pending = pending_items(review)
    summary = {
        "batch": batch,
        "status": status,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "inputs": inputs,
        "stages": stages,
        "cards": len(accepted.cards),
        "tokens": drafts.usage.model_dump(),
        "cached_tokens": drafts.cached_usage.model_dump(),
        "api_calls": sum(
            1 for item in drafts.words if not item.cached and item.attempts > 0
        ),
        "cache_hits": sum(1 for item in drafts.words if item.cached),
        "llm_failures": drafts.failures,
        "deferred_open": sorted(open_words(queue)),
        "review_total": len(review.items) if review is not None else 0,
        "review_pending": len(pending),
        "review_decided": (
            len(review.items) - len(pending) if review is not None else 0
        ),
        "review_path": str(review_path(settings, batch)),
        "master_merged": master_merged,
        "master_records_for_batch": merge_count,
        "output": str(cards_output_path(settings, batch)),
        "report": str(runs_dir / "report.md"),
    }
    summary_path = runs_dir / "run_summary.json"
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return summary


def _result(
    *,
    batch: str,
    status: str,
    exit_code: int,
    drafts: DraftsFile | None = None,
    accepted: AcceptedFile | None = None,
    review: ReviewFile | None = None,
    summary: dict | None = None,
    message: str = "",
    warnings: list[str] | None = None,
    stages: dict[str, int] | None = None,
) -> WeeklyResult:
    deferred_open: list[str] = []
    if summary:
        deferred_open = list(summary.get("deferred_open") or [])
    usage = drafts.usage if drafts is not None else None
    cached = drafts.cached_usage if drafts is not None else None
    review_items = review.items if review is not None else []
    pending = pending_items(review)
    return WeeklyResult(
        batch=batch,
        status=status,  # type: ignore[arg-type]
        exit_code=exit_code,
        message=message,
        cards=len(accepted.cards) if accepted is not None else 0,
        review_pending=len(pending),
        review_total=len(review_items),
        review_decided=len(review_items) - len(pending),
        deferred_open=deferred_open,
        llm_failures=list(drafts.failures) if drafts is not None else [],
        warnings=warnings or [],
        inputs=(summary or {}).get("inputs", {}),
        stages=stages or (summary or {}).get("stages", {}),
        tokens=usage.model_dump() if usage is not None else {},
        cached_tokens=cached.model_dump() if cached is not None else {},
        api_calls=(
            sum(1 for item in drafts.words if not item.cached and item.attempts > 0)
            if drafts is not None
            else 0
        ),
        cache_hits=(
            sum(1 for item in drafts.words if item.cached)
            if drafts is not None
            else 0
        ),
        master_merged=bool((summary or {}).get("master_merged", False)),
        master_records_for_batch=int(
            (summary or {}).get("master_records_for_batch", 0)
        ),
        output=(summary or {}).get("output", ""),
        report=(summary or {}).get("report", ""),
        summary=summary or {},
        accepted=accepted,
        review=review,
        drafts=drafts,
    )


def _finish(
    *,
    settings: Settings,
    batch: str,
    inputs: dict,
    stages: dict[str, int],
    drafts: DraftsFile,
    accepted: AcceptedFile,
    review: ReviewFile | None,
    merge: bool = False,
    no_merge: bool = False,
    warnings: list[str] | None = None,
    progress: ProgressCallback | None = None,
    export_service: ExportService | None = None,
) -> WeeklyResult:
    warnings = list(warnings or [])
    pending = pending_items(review)
    if pending:
        _emit(
            progress,
            "review_pending",
            message="等待人工复核",
            data={"pending": [item.word for item in pending]},
        )
        summary = _write_run_summary(
            settings,
            batch,
            inputs=inputs,
            stages=stages,
            accepted=accepted,
            drafts=drafts,
            review=review,
            status="review_pending",
        )
        return _result(
            batch=batch,
            status="review_pending",
            exit_code=3,
            drafts=drafts,
            accepted=accepted,
            review=review,
            summary=summary,
            stages=stages,
            message="等待人工复核",
        )

    _emit(progress, "stage_start", stage="build")
    try:
        outcome: BuildOutcome = run_build(batch, settings)
    except ReviewPendingError as exc:
        _emit(
            progress,
            "review_pending",
            message="等待人工复核",
            data={"pending": [item.word for item in exc.pending]},
        )
        return _result(
            batch=batch,
            status="review_pending",
            exit_code=3,
            drafts=drafts,
            accepted=accepted,
            review=review,
            stages=stages,
            message="等待人工复核",
            warnings=warnings,
        )
    except StageError as exc:
        _emit(progress, "stage_end", stage="build", message=str(exc))
        return _result(
            batch=batch,
            status="failed",
            exit_code=1,
            drafts=drafts,
            accepted=accepted,
            review=review,
            stages=stages,
            message=str(exc),
            warnings=warnings + list(exc.errors),
        )
    stages["build"] = 0
    _emit(
        progress,
        "stage_end",
        stage="build",
        message=f"{len(outcome.cards)} 张卡",
        data={"cards": len(outcome.cards)},
    )

    _emit(progress, "stage_start", stage="verify")
    try:
        verify = run_verify(batch, settings)
    except StageError as exc:
        _emit(progress, "stage_end", stage="verify", message=str(exc))
        return _result(
            batch=batch,
            status="failed",
            exit_code=1,
            drafts=drafts,
            accepted=accepted,
            review=review,
            stages=stages,
            message=str(exc),
            warnings=warnings + list(exc.errors),
        )
    stages["verify"] = 0 if verify.validation.ok else 1
    _emit(
        progress,
        "stage_end",
        stage="verify",
        message="通过" if verify.validation.ok else "失败",
    )
    warnings.extend(outcome.warnings)
    warnings.extend(verify.warnings)
    if not verify.validation.ok:
        summary = _write_run_summary(
            settings,
            batch,
            inputs=inputs,
            stages=stages,
            accepted=accepted,
            drafts=drafts,
            review=review,
            status="failed",
        )
        return _result(
            batch=batch,
            status="failed",
            exit_code=1,
            drafts=drafts,
            accepted=accepted,
            review=review,
            summary=summary,
            message="验证失败",
            warnings=warnings + verify.validation.errors,
        )

    do_merge = merge and not no_merge and bool(accepted.cards)
    _emit(progress, "stage_start", stage="merge")
    if not do_merge:
        merge_count = 0
        stages["merge"] = 0
        message = (
            "已跳过（0 卡）"
            if merge and not no_merge
            else "已跳过（默认导入后手动 merge）"
        )
        _emit(progress, "stage_end", stage="merge", message=message)
    else:
        try:
            service = export_service or ExportService(settings)
            data = service.merge(batch)
            merge_count = int(data["master_records_for_batch"])
        except (ExportError, OSError, ValueError) as exc:
            return _result(
                batch=batch,
                status="failed",
                exit_code=1,
                drafts=drafts,
                accepted=accepted,
                review=review,
                stages=stages,
                message=f"无法更新总表：{exc}",
                warnings=warnings,
            )
        stages["merge"] = 0
        _emit(
            progress,
            "stage_end",
            stage="merge",
            message=f"{merge_count} 条",
            data={"records": merge_count},
        )
    summary = _write_run_summary(
        settings,
        batch,
        inputs=inputs,
        stages=stages,
        accepted=accepted,
        drafts=drafts,
        review=review,
        merge_count=merge_count,
        master_merged=do_merge,
    )
    return _result(
        batch=batch,
        status="completed",
        exit_code=2 if drafts.failures else 0,
        drafts=drafts,
        accepted=accepted,
        review=review,
        summary=summary,
        message="完成",
        warnings=warnings,
    )


def _run_weekly_start(
    request: WeeklyRequest,
    settings: Settings,
    *,
    client=None,
    progress: ProgressCallback | None = None,
    export_service: ExportService | None = None,
) -> WeeklyResult:
    if not request.cet or not request.collins:
        return _result(
            batch=request.batch or "",
            status="failed",
            exit_code=1,
            message="非 --resume 模式需要 --cet 和 --collins",
        )
    try:
        cet = Path(request.cet)
        collins = Path(request.collins)
        batch = infer_batch(cet, collins, request.batch)
        raw_dir, inputs = prepare_raw_inputs(cet, collins, batch, settings)
    except (OSError, ValueError) as exc:
        return _result(
            batch=request.batch or "", status="failed", exit_code=1, message=str(exc)
        )

    stages: dict[str, int] = {}
    _emit(progress, "stage_start", stage="inspect")
    try:
        inspection = run_inspect(batch, raw_dir, settings)
    except (OSError, ValueError, StageError) as exc:
        return _result(
            batch=batch, status="failed", exit_code=1, message=str(exc)
        )
    stages["inspect"] = 0 if inspection.ok else 2
    _emit(
        progress,
        "stage_end",
        stage="inspect",
        message=f"{inspection.word_count} 个单词",
        data={"ok": inspection.ok, "words": inspection.word_count},
    )
    if not inspection.ok:
        return _result(
            batch=batch,
            status="failed",
            exit_code=2,
            message="探查未通过",
            warnings=inspection.warnings,
            stages=stages,
        )

    _emit(progress, "stage_start", stage="plan")
    try:
        plan = run_plan(batch, settings)
    except (OSError, ValueError, StageError) as exc:
        return _result(batch=batch, status="failed", exit_code=1, message=str(exc))
    stages["plan"] = 0
    _emit(
        progress,
        "stage_end",
        stage="plan",
        message=f"新词 {len(plan.new_words)}，老词 {len(plan.processed_words)}",
        data={"new_words": len(plan.new_words), "old_words": len(plan.processed_words)},
    )

    _emit(progress, "stage_start", stage="candidates")
    try:
        candidates = run_candidates(batch, settings)
    except (OSError, ValueError, StageError) as exc:
        return _result(batch=batch, status="failed", exit_code=1, message=str(exc))
    stages["candidates"] = 0
    _emit(
        progress,
        "stage_end",
        stage="candidates",
        message=f"{len(candidates.words)} 个新词",
        data={"words": len(candidates.words)},
    )

    owns_client = client is None
    if client is None:
        try:
            client = build_client(settings)
        except LLMConfigurationError as exc:
            return _result(
                batch=batch, status="failed", exit_code=1, message=str(exc)
            )
    _emit(progress, "stage_start", stage="draft")
    try:
        outcome: DraftOutcome = run_draft(
            batch,
            settings,
            client,
            accept=True,
            review=not request.no_review,
            concurrency=request.concurrency,
        )
    except (LLMAuthError, LLMConfigurationError, OSError, ValueError, StageError) as exc:
        return _result(batch=batch, status="failed", exit_code=1, message=str(exc))
    finally:
        if owns_client:
            close = getattr(client, "close", None)
            if callable(close):
                close()

    if outcome.accepted is None:
        return _result(
            batch=batch,
            status="failed",
            exit_code=1,
            drafts=outcome.drafts,
            message="草稿阶段没有生成 accepted.json",
        )
    stages["draft"] = 2 if outcome.drafts.failures else 0
    _emit(
        progress,
        "stage_end",
        stage="draft",
        message=f"{len(outcome.drafts.words)} 词，{len(outcome.accepted.cards)} 卡",
        data={
            "words": len(outcome.drafts.words),
            "cards": len(outcome.accepted.cards),
            "failures": outcome.drafts.failures,
        },
    )

    return _finish(
        settings=settings,
        batch=batch,
        inputs=inputs,
        stages=stages,
        drafts=outcome.drafts,
        accepted=outcome.accepted,
        review=outcome.review,
        merge=request.merge,
        no_merge=request.no_merge,
        warnings=outcome.warnings,
        progress=progress,
        export_service=export_service,
    )


def _run_resume(
    request: WeeklyRequest,
    settings: Settings,
    *,
    progress: ProgressCallback | None = None,
    export_service: ExportService | None = None,
) -> WeeklyResult:
    batch = request.batch
    if not batch:
        return _result(batch="", status="failed", exit_code=1, message="--resume 需要 --batch")
    review = (
        load_review(review_path(settings, batch))
        if review_path(settings, batch).exists()
        else None
    )
    pending = pending_items(review)
    if pending:
        _emit(
            progress,
            "review_pending",
            message="等待人工复核",
            data={"pending": [item.word for item in pending]},
        )
        return _result(
            batch=batch,
            status="review_pending",
            exit_code=3,
            review=review,
            message="等待人工复核",
        )

    accepted_path = settings.accepted_path(batch)
    drafts_path = settings.runs_dir(batch) / "drafts.json"
    try:
        require(accepted_path, "accept")
        require(drafts_path, "draft")
        accepted = read_model(accepted_path, AcceptedFile)
        drafts = read_model(drafts_path, DraftsFile)
    except StageError as exc:
        return _result(batch=batch, status="failed", exit_code=1, message=str(exc))

    inputs: dict = {}
    summary_path = settings.runs_dir(batch) / "run_summary.json"
    if summary_path.exists():
        try:
            inputs = json.loads(summary_path.read_text(encoding="utf-8")).get(
                "inputs", {}
            )
        except (OSError, ValueError):
            inputs = {}
    return _finish(
        settings=settings,
        batch=batch,
        inputs=inputs,
        stages={"resume": 0},
        drafts=drafts,
        accepted=accepted,
        review=review,
        merge=request.merge,
        no_merge=request.no_merge,
        progress=progress,
        export_service=export_service,
    )


class WeeklyPipelineService:
    """Facade/orchestrator coordinating the weekly card-production pipeline."""

    def __init__(
        self,
        settings: Settings,
        *,
        client: LLMClient | None = None,
        export_service: ExportService | None = None,
    ) -> None:
        self.settings = settings
        self.client = client
        self.export_service = export_service or ExportService(settings)

    def start(
        self,
        request: WeeklyRequest,
        *,
        progress: ProgressCallback | None = None,
    ) -> WeeklyResult:
        return _run_weekly_start(
            request,
            self.settings,
            client=self.client,
            progress=progress,
            export_service=self.export_service,
        )

    def resume(
        self,
        request: WeeklyRequest,
        *,
        progress: ProgressCallback | None = None,
    ) -> WeeklyResult:
        return _run_resume(
            request,
            self.settings,
            progress=progress,
            export_service=self.export_service,
        )

    def run(
        self,
        request: WeeklyRequest,
        *,
        progress: ProgressCallback | None = None,
    ) -> WeeklyResult:
        """Run or resume the weekly pipeline and emit the final result event."""
        if request.resume:
            result = self.resume(request, progress=progress)
        else:
            result = self.start(request, progress=progress)
        _emit(progress, "result", message=result.message, data=result.public_summary())
        return result


def run_weekly(
    request: WeeklyRequest,
    settings: Settings,
    *,
    client=None,
    progress: ProgressCallback | None = None,
    export_service: ExportService | None = None,
) -> WeeklyResult:
    """Run or resume the weekly pipeline.

    The function never prints; callers consume `WeeklyResult` and the optional
    progress callback. Machine contracts live in `api.models`.
    """
    return WeeklyPipelineService(settings, client=client).run(
        request, progress=progress
    )
