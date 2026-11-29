from __future__ import annotations

import sys
from pathlib import Path

from ...config import Settings
from ...services.stages import StageError, run_inspect


def cmd_inspect(args, settings: Settings) -> int:
    batch = args.batch
    raw_dir = Path(args.raw_dir) if args.raw_dir else settings.raw_dir(batch)
    try:
        inspection = run_inspect(batch, raw_dir, settings)
    except (OSError, ValueError, StageError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1

    print(
        f"批次 {batch}：{len(inspection.files)} 个文件，"
        f"{inspection.word_count} 个单词"
    )
    for item in inspection.files:
        status = "OK" if item.ok else "FAIL"
        print(
            f"  [{status}] {Path(item.path).name} role={item.role} "
            f"rows={item.row_count} cols={item.column_count} "
            f"word_col={item.word_column} def_col={item.definition_column}"
        )
        for warning in item.warnings:
            print(f"    - {warning}")
    for warning in inspection.warnings:
        print(f"  - {warning}")

    if not inspection.ok:
        print("探查未通过，停止。")
        return 2
    print(f"产物：{settings.runs_dir(batch) / 'inspection_report.json'}")
    return 0
