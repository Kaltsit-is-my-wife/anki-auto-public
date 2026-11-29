from __future__ import annotations

import json
import sys

from ...config import Settings
from ...corpus import CorpusError, build_corpus, inspect_corpus


def _print_inspect(report) -> None:
    print(f"词典根：{report.dictionaries_root}")
    print(f"语料库：{report.corpus_path}")
    for info in report.sources:
        status = "OK" if info.ok else "FAIL"
        print(
            f"[{status}] {info.dict_id} ({info.format}) "
            f"{info.entry_count} 条 / {info.size_bytes} B"
        )
        for warning in info.warnings:
            print(f"  - {warning}")
    print(f"总体：{'通过' if report.ok else '未通过'}")


def _print_build(report) -> None:
    print(f"建库完成：{report.corpus_path}")
    for item in report.dictionaries:
        print(
            f"- {item.dict_id} ({item.format}) {item.entry_count} 条，"
            f"priority={item.priority}，重复词头={item.duplicate_word_norms}"
        )
    for warning in report.warnings:
        print(f"  - {warning}")


def cmd_corpus(args, settings: Settings) -> int:
    action = getattr(args, "corpus_action", None)
    dict_ids = getattr(args, "dict_id", None)
    as_json = getattr(args, "json", False)
    try:
        if action == "inspect":
            report = inspect_corpus(settings, dict_ids=dict_ids)
            if as_json:
                print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
            else:
                _print_inspect(report)
            return 0 if report.ok else 1
        if action == "build":
            report = build_corpus(settings, dict_ids=dict_ids)
            if as_json:
                print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
            else:
                _print_build(report)
            return 0
    except CorpusError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    print(f"未知 corpus 子命令：{action}", file=sys.stderr)
    return 1
