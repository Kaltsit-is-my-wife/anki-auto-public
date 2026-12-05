from __future__ import annotations

import json
import sys
from dataclasses import asdict
from pathlib import Path

from ...config import Settings
from ...services.words import import_words_csv
from ...wordlist import WordListError


def cmd_words(args, settings: Settings) -> int:
    try:
        result = import_words_csv(
            settings,
            Path(args.csv),
            batch=args.batch,
            concurrency=args.concurrency,
            no_review=getattr(args, "no_review", False),
            force=getattr(args, "force", False),
        )
    except (WordListError, OSError, ValueError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1

    process = result.process
    if getattr(args, "json", False):
        print(json.dumps(asdict(result), ensure_ascii=False, indent=2))
        return process.exit_code

    print(f"批次：{result.batch}")
    print(f"CSV：{result.input_path}")
    print(f"词数：{len(result.words)}；新增 {len(result.added)}；已存在 {len(result.existing)}")
    for note in result.notes:
        print(f"  - {note}")
    print(
        f"状态：{process.status}（exit {process.exit_code}）"
    )
    print(
        f"处理 {process.processed}，跳过 {process.skipped}，"
        f"失败 {process.failed}，复核 {process.review_pending}，"
        f"延迟 {process.deferred}"
    )
    if process.message:
        print(f"说明：{process.message}")
    if process.output:
        print(f"输出：{process.output}")
    if process.report:
        print(f"报告：{process.report}")
    if process.review_pending:
        print(f"打开复核界面：anki-auto review --batch {process.batch} --gui")
        print(
            f"复核完成后：anki-auto notebook process --resume "
            f"--batch {process.batch}"
        )
    return process.exit_code
