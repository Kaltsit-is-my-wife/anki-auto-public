from __future__ import annotations

import json
import sys

from ...config import Settings
from ...services.exports import ExportError, merge_batch


def cmd_merge(args, settings: Settings) -> int:
    try:
        result = merge_batch(
            settings,
            args.batch,
            dry_run=bool(getattr(args, "dry_run", False)),
        )
    except (ExportError, OSError, ValueError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    if getattr(args, "json", False):
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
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
