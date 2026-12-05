from __future__ import annotations

import json
import sys

from ...api.models import ProgressEvent, WeeklyRequest
from ...config import Settings
from ...services.weekly import run_weekly
from ..helpers import print_drafts, print_review_pending


def cmd_auto(args, settings: Settings, client=None) -> int:
    request = WeeklyRequest(
        cet=getattr(args, "cet", None),
        collins=getattr(args, "collins", None),
        batch=getattr(args, "batch", None),
        merge=bool(getattr(args, "merge", False)),
        no_merge=bool(getattr(args, "no_merge", False)),
        no_review=bool(getattr(args, "no_review", False)),
        resume=bool(getattr(args, "resume", False)),
        concurrency=int(getattr(args, "concurrency", 10)),
    )
    json_output = bool(getattr(args, "json", False))
    jsonl_output = bool(getattr(args, "jsonl", False))

    def progress(event: ProgressEvent) -> None:
        if jsonl_output:
            print(event.model_dump_json(), flush=True)

    result = run_weekly(request, settings, client=client, progress=progress)
    if jsonl_output:
        return result.exit_code
    if json_output:
        print(json.dumps(result.public_summary(), ensure_ascii=False, indent=2))
        return result.exit_code

    if result.drafts is not None:
        print_drafts(result.drafts)
    if result.accepted is not None:
        print(f"自动接受 {len(result.accepted.cards)} 张卡")
    for warning in result.warnings:
        print(f"  - {warning}")

    if result.status == "review_pending":
        print_review_pending(settings, result.batch, result.review)
        print("流程已暂停：请先完成人工复核，再运行 auto --resume。")
        return result.exit_code

    if result.status == "failed":
        print(f"错误：{result.message}", file=sys.stderr)
        return result.exit_code

    if result.master_merged:
        print(
            f"总表已更新：{result.master_records_for_batch} 条"
            f"（批次 {result.batch}）"
        )
    else:
        print(
            "未合并总表（默认；导入 Anki 后运行 "
            f"anki-auto merge --batch {result.batch}）"
        )
    print(
        f"完成：{result.cards} 卡；延迟 {len(result.deferred_open)}；"
        f"LLM 失败 {len(result.llm_failures)}"
    )
    print(f"输出：{result.output}")
    print(f"报告：{result.report}")
    print(f"摘要：{settings.runs_dir(result.batch) / 'run_summary.json'}")
    return result.exit_code
