from __future__ import annotations

import json
import sys

from ...config import Settings
from ...corpus import CorpusError
from ...corpus.lookup import lookup_word


def _print_result(result) -> None:
    print(f"单词：{result.word}")
    if result.matched_word and result.matched_word != result.word:
        print(f"命中词形：{result.matched_word}")
    if result.master_records:
        print("总表已有记录：")
        for record in result.master_records:
            print(
                f"  - {record.batch}/{record.type}: "
                f"{record.meaning or '无义项'}"
            )
    print(f"CET 真题例句（{len(result.cet_examples)} 条）：")
    for index, example in enumerate(result.cet_examples, start=1):
        print(f"  {index}. [{example.source}]")
        print(f"     {example.en}")
        if example.zh:
            print(f"     {example.zh}")
    print(f"Collins 义项（{len(result.collins_senses)} 条）：")
    for index, sense in enumerate(result.collins_senses, start=1):
        print(f"  {index}. [{sense.pos}] {sense.zh}")
    print(f"Longman 兜底例句（{len(result.fallback_examples)} 条）：")
    for index, example in enumerate(result.fallback_examples, start=1):
        print(f"  {index}. [{example.source}]")
        print(f"     {example.en}")
        if example.zh:
            print(f"     {example.zh}")
    if result.notes:
        print(f"备注：{', '.join(result.notes)}")


def cmd_lookup(args, settings: Settings) -> int:
    try:
        result = lookup_word(settings, args.word)
    except CorpusError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    if getattr(args, "json", False):
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    else:
        _print_result(result)
    return 0 if result.found else 1
