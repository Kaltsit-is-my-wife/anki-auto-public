from __future__ import annotations

import json
import sys

from ...config import Settings
from ...notebook import (
    NotebookError,
    add_words,
    list_entries,
    remove_words,
    stats,
)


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


def cmd_notebook(args, settings: Settings) -> int:
    action = getattr(args, "notebook_action", None)
    as_json = getattr(args, "json", False)
    try:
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
    except (NotebookError, OSError, ValueError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    print(f"未知 notebook 子命令：{action}", file=sys.stderr)
    return 1
