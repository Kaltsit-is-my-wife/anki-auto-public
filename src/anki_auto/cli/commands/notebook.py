from __future__ import annotations

import json
import sys

from ...config import Settings
from ...corpus import CorpusError
from ...llm_client import LLMError
from ...notebook import (
    NotebookError,
    add_words,
    list_entries,
    remove_words,
    stats,
)
from ...services.exports import ExportError, list_exports, merge_batch
from ...services.notebook_process import process_notebook
from ...services.stages import StageError


def _print_entries(entries) -> None:
    print(f"共 {len(entries)} 项")
    for entry in entries:
        extra = []
        if entry.batch:
            extra.append(f"batch={entry.batch}")
        if entry.note:
            extra.append(entry.note)
        suffix = f" ({', '.join(extra)})" if extra else ""
        print(f"- [{entry.status}] {entry.word}{suffix}")


def _print_process(result) -> None:
    print(f"批次：{result.batch}")
    print(f"状态：{result.status}（exit {result.exit_code}）")
    print(
        f"处理 {result.processed}，跳过 {result.skipped}，"
        f"失败 {result.failed}，复核 {result.review_pending}，"
        f"延迟 {result.deferred}"
    )
    if result.message:
        print(f"说明：{result.message}")
    if result.output:
        print(f"输出：{result.output}")
    if result.report:
        print(f"报告：{result.report}")
    if result.review_pending:
        print(f"运行复核：anki-auto review --batch {result.batch}")
        print(
            f"复核完成后：anki-auto notebook process --resume "
            f"--batch {result.batch}"
        )


def cmd_notebook(args, settings: Settings) -> int:
    action = getattr(args, "notebook_action", None)
    as_json = getattr(args, "json", False)
    try:
        if action == "merge":
            result = merge_batch(
                settings,
                args.batch,
                dry_run=getattr(args, "dry_run", False),
            )
            if as_json:
                print(
                    json.dumps(result, ensure_ascii=False, indent=2)
                )
            else:
                print(f"批次：{result['batch']}")
                print(f"卡片：{result['cards']}，词：{result['words']}")
                print(
                    f"master：{result['master_total_before']} -> "
                    f"{result['master_total_after']}，"
                    f"本批 {result['master_records_for_batch']} 条"
                )
                if result.get("merged_at"):
                    print(f"已合并：{result['merged_at']}")
                    print(f"备份：{result['master_before_merge']}")
                else:
                    print("dry-run：未修改 master")
            return 0
        if action == "exports":
            rows = list_exports(settings)
            if as_json:
                print(
                    json.dumps(rows, ensure_ascii=False, indent=2)
                )
            else:
                if not rows:
                    print("没有导出批次")
                for row in rows:
                    print(
                        f"- {row['batch']} [{row['status']}] "
                        f"{row['cards']} 卡"
                    )
                    if row["output"]:
                        print(f"    {row['output']}")
            return 0
        if action == "process":
            result = process_notebook(
                settings,
                batch=getattr(args, "batch", None),
                force=getattr(args, "force", False),
                no_review=getattr(args, "no_review", False),
                resume=getattr(args, "resume", False),
                retry_failed=getattr(args, "retry_failed", False),
                concurrency=getattr(args, "concurrency", 10),
            )
            if as_json:
                print(
                    json.dumps(result.to_dict(), ensure_ascii=False, indent=2)
                )
            else:
                _print_process(result)
            return result.exit_code
        if action == "add":
            added, existing = add_words(settings, args.words)
            if as_json:
                print(
                    json.dumps(
                        {"added": added, "existing": existing},
                        ensure_ascii=False,
                        indent=2,
                    )
                )
            else:
                if added:
                    print(f"已加入：{', '.join(added)}")
                if existing:
                    print(f"已存在：{', '.join(existing)}")
                if not added and not existing:
                    print("没有有效单词")
            return 0
        if action == "remove":
            removed = remove_words(settings, args.words)
            if as_json:
                print(
                    json.dumps(
                        {"removed": removed}, ensure_ascii=False, indent=2
                    )
                )
            else:
                print(f"已移除：{', '.join(removed) if removed else '无'}")
            return 0
        if action == "list":
            entries = list_entries(settings, getattr(args, "status", None))
            if as_json:
                print(
                    json.dumps(
                        {
                            "stats": stats(settings),
                            "words": [entry.model_dump() for entry in entries],
                        },
                        ensure_ascii=False,
                        indent=2,
                    )
                )
            else:
                _print_entries(entries)
            return 0
        if action == "stats":
            data = stats(settings)
            if as_json:
                print(json.dumps(data, ensure_ascii=False, indent=2))
            else:
                print(
                    "生词本："
                    f"共 {data['total']}，pending {data['pending']}，"
                    f"review {data['review_pending']}，"
                    f"processed {data['processed']}，"
                    f"skipped {data['skipped']}，"
                    f"deferred {data['deferred']}，"
                    f"failed {data['failed']}"
                )
            return 0
    except (
        NotebookError,
        CorpusError,
        ExportError,
        LLMError,
        StageError,
        OSError,
        ValueError,
    ) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    print(f"未知 notebook 子命令：{action}", file=sys.stderr)
    return 1
