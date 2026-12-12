"""Argument parser and top-level CLI dispatch."""

from __future__ import annotations

import argparse
import sys

from .. import __version__
from ..config import Settings, resolve_home
from .commands.accept import cmd_accept
from .commands.build import cmd_build
from .commands.candidates import cmd_candidates
from .commands.config import cmd_config
from .commands.corpus import cmd_corpus
from .commands.doctor import cmd_doctor
from .commands.draft import cmd_draft
from .commands.exports import cmd_exports
from .commands.gui import cmd_gui
from .commands.init import cmd_init
from .commands.inspect import cmd_inspect
from .commands.lookup import cmd_lookup
from .commands.merge import cmd_merge
from .commands.notebook import cmd_notebook
from .commands.plan import cmd_plan
from .commands.review import cmd_review
from .commands.run import cmd_run
from .commands.studio import cmd_studio
from .commands.verify import cmd_verify
from .commands.weekly import cmd_auto
from .commands.words import cmd_words


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="anki-auto", description="欧路生词本 → Anki 词卡")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument(
        "--home",
        default=argparse.SUPPRESS,
        help="数据目录；默认仓库根或平台用户数据目录；也可用 ANKI_AUTO_HOME",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    def add(
        name: str, help_text: str, *, batch: bool = True
    ) -> argparse.ArgumentParser:
        sub = subparsers.add_parser(name, help=help_text)
        if batch:
            sub.add_argument("--batch", required=True, help="批次日期，如 2026-11-28")
        sub.add_argument(
            "--home",
            default=argparse.SUPPRESS,
            help="数据目录；默认仓库根或平台用户数据目录",
        )
        return sub

    init_parser = add("init", "初始化数据目录与空总表", batch=False)
    init_parser.set_defaults(func=cmd_init)

    doctor_parser = add("doctor", "检查运行环境与数据目录", batch=False)
    doctor_parser.add_argument("--json", action="store_true")
    doctor_parser.set_defaults(func=cmd_doctor)

    config_parser = add("config", "显示当前生效的路径与配置", batch=False)
    config_parser.add_argument("--json", action="store_true")
    config_parser.set_defaults(func=cmd_config)

    lookup_parser = add(
        "lookup", "查询单词在 CET/Collins 语料库中的记录", batch=False
    )
    lookup_parser.add_argument("word", help="要查询的单词")
    lookup_parser.add_argument("--json", action="store_true")
    lookup_parser.set_defaults(func=cmd_lookup)

    merge_parser = add("merge", "导入 Anki 后合并 master", batch=True)
    merge_parser.add_argument("--dry-run", action="store_true")
    merge_parser.add_argument("--json", action="store_true")
    merge_parser.set_defaults(func=cmd_merge)

    exports_parser = add("exports", "查看导出/合并状态", batch=False)
    exports_parser.add_argument("--json", action="store_true")
    exports_parser.set_defaults(func=cmd_exports)

    words_parser = add("words", "纯单词 CSV → 语料库 → 逐词 LLM", batch=False)
    words_parser.add_argument("--csv", required=True, help="纯单词 CSV")
    words_parser.add_argument("--batch", help="批次日期；默认从文件名解析")
    words_parser.add_argument("--concurrency", type=int, default=10)
    words_parser.add_argument("--no-review", action="store_true")
    words_parser.add_argument("--force", action="store_true")
    words_parser.add_argument("--json", action="store_true")
    words_parser.set_defaults(func=cmd_words)

    notebook_parser = add("notebook", "管理生词本", batch=False)
    notebook_sub = notebook_parser.add_subparsers(
        dest="notebook_action", required=True
    )
    notebook_add = notebook_sub.add_parser("add", help="加入待处理单词")
    notebook_add.add_argument("words", nargs="+")
    notebook_add.add_argument("--json", action="store_true")
    notebook_add.add_argument(
        "--home", default=argparse.SUPPRESS, help="数据目录"
    )
    notebook_add.set_defaults(func=cmd_notebook)

    notebook_remove = notebook_sub.add_parser("remove", help="移除单词")
    notebook_remove.add_argument("words", nargs="+")
    notebook_remove.add_argument("--json", action="store_true")
    notebook_remove.add_argument(
        "--home", default=argparse.SUPPRESS, help="数据目录"
    )
    notebook_remove.set_defaults(func=cmd_notebook)

    notebook_list = notebook_sub.add_parser("list", help="查看生词本")
    notebook_list.add_argument(
        "--status",
        choices=(
            "pending",
            "processed",
            "skipped",
            "deferred",
            "failed",
            "review_pending",
        ),
    )
    notebook_list.add_argument("--json", action="store_true")
    notebook_list.add_argument(
        "--home", default=argparse.SUPPRESS, help="数据目录"
    )
    notebook_list.set_defaults(func=cmd_notebook)

    notebook_stats = notebook_sub.add_parser("stats", help="统计生词本")
    notebook_stats.add_argument("--json", action="store_true")
    notebook_stats.add_argument(
        "--home", default=argparse.SUPPRESS, help="数据目录"
    )
    notebook_stats.set_defaults(func=cmd_notebook)

    notebook_process = notebook_sub.add_parser(
        "process", help="逐词调用现有 LLM/复核/建卡流程"
    )
    notebook_process.add_argument("--batch", help="批次名；默认自动生成")
    notebook_process.add_argument(
        "--force", action="store_true", help="总表已有词也重新处理"
    )
    notebook_process.add_argument(
        "--no-review", action="store_true", help="跳过复核门，全部自动接受"
    )
    notebook_process.add_argument(
        "--resume", action="store_true", help="复核完成后继续 build/verify"
    )
    notebook_process.add_argument(
        "--retry-failed", action="store_true", help="只重试 failed 词"
    )
    notebook_process.add_argument(
        "--concurrency",
        type=int,
        default=10,
        help="LLM 并发数，1..20，默认 10",
    )
    notebook_process.add_argument("--json", action="store_true")
    notebook_process.add_argument(
        "--home", default=argparse.SUPPRESS, help="数据目录"
    )
    notebook_process.set_defaults(func=cmd_notebook)

    notebook_merge = notebook_sub.add_parser(
        "merge", help="确认已导入后合并 master"
    )
    notebook_merge.add_argument("--batch", required=True)
    notebook_merge.add_argument("--dry-run", action="store_true")
    notebook_merge.add_argument("--json", action="store_true")
    notebook_merge.add_argument(
        "--home", default=argparse.SUPPRESS, help="数据目录"
    )
    notebook_merge.set_defaults(func=cmd_notebook)

    notebook_exports = notebook_sub.add_parser(
        "exports", help="查看导出/合并状态"
    )
    notebook_exports.add_argument("--json", action="store_true")
    notebook_exports.add_argument(
        "--home", default=argparse.SUPPRESS, help="数据目录"
    )
    notebook_exports.set_defaults(func=cmd_notebook)

    corpus_parser = add("corpus", "管理本地词典语料库", batch=False)
    corpus_sub = corpus_parser.add_subparsers(
        dest="corpus_action", required=True
    )
    for action, help_text in (
        ("inspect", "探查词典文件与词条结构"),
        ("build", "构建本地只读语料库"),
    ):
        action_parser = corpus_sub.add_parser(action, help=help_text)
        if action == "inspect":
            action_parser.add_argument(
                "--dict-id", action="append", help="只检查指定词典（可重复）"
            )
        action_parser.add_argument("--json", action="store_true")
        action_parser.add_argument(
            "--home",
            default=argparse.SUPPRESS,
            help="数据目录；默认仓库根或平台用户数据目录",
        )
        action_parser.set_defaults(func=cmd_corpus)

    inspect_parser = add("inspect", "探查 CSV 结构并解析 words.json")
    inspect_parser.add_argument("--raw-dir", help="原始 CSV 目录，默认 data/raw/{batch}")
    inspect_parser.set_defaults(func=cmd_inspect)

    plan_parser = add("plan", "与总表比对，生成 plan.json")
    plan_parser.set_defaults(func=cmd_plan)

    candidates_parser = add("candidates", "生成候选例句 candidates.json")
    candidates_parser.add_argument("--limit", type=int, default=5, help="每词候选条数")
    candidates_parser.set_defaults(func=cmd_candidates)

    draft_parser = add("draft", "调用 LLM 生成草稿；安全项自动接受，其余进入复核队列")
    draft_parser.add_argument(
        "--accepted-out",
        help="accepted.json 输出路径（评估用；如需复核请同时用 review --accepted）",
    )
    draft_parser.add_argument(
        "--no-accept", action="store_true", help="只写 drafts.json，不自动接受"
    )
    draft_parser.add_argument(
        "--no-review", action="store_true", help="跳过复核门，全部自动接受（P1a 行为）"
    )
    draft_parser.add_argument("--limit", type=int, help="只处理前 N 个词（烟测）")
    draft_parser.add_argument("--word", help="只处理指定单词（烟测）")
    draft_parser.add_argument(
        "--no-cache", action="store_true", help="忽略 runs/{batch}/llm_cache"
    )
    draft_parser.add_argument(
        "--concurrency",
        type=int,
        default=10,
        help="LLM 并发数，1..20，默认 10",
    )
    draft_parser.set_defaults(func=cmd_draft)

    accept_parser = add("accept", "把 drafts.json 转为 accepted.json，并生成复核队列")
    accept_parser.add_argument(
        "--accepted-out",
        help="accepted.json 输出路径（评估用；如需复核请同时用 review --accepted）",
    )
    accept_parser.add_argument(
        "--no-review", action="store_true", help="跳过复核门，全部自动接受（P1a 行为）"
    )
    accept_parser.set_defaults(func=cmd_accept)

    review_parser = add("review", "交互式复核待人工确认的草稿")
    review_parser.add_argument(
        "--list", action="store_true", help="只列出复核队列，不进入交互"
    )
    review_parser.add_argument("--word", help="只复核指定单词（可重看已复核项）")
    review_parser.add_argument(
        "--all", action="store_true", help="包含已复核项，允许修改旧决定"
    )
    review_parser.add_argument(
        "--gui", action="store_true", help="打开本地复核界面"
    )
    review_parser.add_argument(
        "--accepted", help="accepted.json 路径；默认 data/accepted/{batch}/accepted.json"
    )
    review_parser.set_defaults(func=cmd_review)

    build_parser_sub = add("build", "从 accepted.json 生成卡片与总表增量")
    build_parser_sub.add_argument("--accepted", help="accepted.json 路径")
    build_parser_sub.add_argument("--out", help="输出 txt 路径")
    build_parser_sub.set_defaults(func=cmd_build)

    verify_parser = add("verify", "硬校验并生成批次报告")
    verify_parser.add_argument("--accepted", help="accepted.json 路径")
    verify_parser.add_argument("--out", help="卡片 txt 路径")
    verify_parser.set_defaults(func=cmd_verify)

    run_parser = add("run", "依次执行 inspect → plan → candidates")
    run_parser.add_argument("--raw-dir", help="原始 CSV 目录，默认 data/raw/{batch}")
    run_parser.add_argument("--limit", type=int, default=5, help="每词候选条数")
    run_parser.set_defaults(func=cmd_run)

    auto_parser = subparsers.add_parser(
        "weekly",
        aliases=["auto"],
        help="两个 CSV 一键跑完整流程；需复核时暂停，复核后可 --resume",
    )
    auto_parser.add_argument("--cet", help="四六级 CSV 路径（--resume 时不需要）")
    auto_parser.add_argument("--collins", help="科林斯 CSV 路径（--resume 时不需要）")
    auto_parser.add_argument(
        "--batch", help="批次日期；默认从文件名解析（YYYY-MM-DD）"
    )
    auto_parser.add_argument(
        "--home",
        default=argparse.SUPPRESS,
        help="数据目录；默认仓库根或平台用户数据目录",
    )
    auto_parser.add_argument(
        "--merge",
        action="store_true",
        help="verify 后自动合并总表；默认不合并，导入 Anki 后手动 merge",
    )
    auto_parser.add_argument(
        "--no-merge",
        action="store_true",
        help="兼容旧参数；现在默认不合并",
    )
    auto_parser.add_argument(
        "--no-review",
        action="store_true",
        help="跳过复核门，全部自动接受（P1a 行为）",
    )
    auto_parser.add_argument(
        "--concurrency",
        type=int,
        default=10,
        help="LLM 并发数，1..20，默认 10",
    )
    auto_parser.add_argument(
        "--resume",
        action="store_true",
        help="复核完成后从已有 accepted.json 继续 build/verify/merge",
    )
    auto_parser.add_argument(
        "--json", action="store_true", help="只输出最终结果 JSON（机器可读）"
    )
    auto_parser.add_argument(
        "--jsonl", action="store_true", help="逐行输出进度/结果事件 JSON"
    )
    auto_parser.set_defaults(func=cmd_auto)

    gui_parser = subparsers.add_parser("gui", help="打开本地操作窗口")
    gui_parser.add_argument(
        "--home",
        default=argparse.SUPPRESS,
        help="数据目录；默认仓库根或平台用户数据目录",
    )
    gui_parser.add_argument(
        "--studio",
        action="store_true",
        help="改用现代本地网页工作台（Anki Auto Studio）",
    )
    gui_parser.set_defaults(func=cmd_gui)

    studio_parser = subparsers.add_parser(
        "studio", aliases=["web"], help="启动现代本地网页工作台（Anki Auto Studio）"
    )
    studio_parser.add_argument(
        "--home",
        default=argparse.SUPPRESS,
        help="数据目录；默认仓库根或平台用户数据目录",
    )
    studio_parser.add_argument("--host", default="127.0.0.1", help="监听地址")
    studio_parser.add_argument("--port", type=int, default=0, help="监听端口，0 为自动分配")
    studio_parser.add_argument(
        "--no-browser", action="store_true", help="启动后不自动打开浏览器"
    )
    studio_parser.add_argument(
        "--demo", action="store_true", help="使用内置 3 词演示批次启动，无需 API 密钥"
    )
    studio_parser.set_defaults(func=cmd_studio)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        home = resolve_home(getattr(args, "home", None))
        settings = Settings.for_home(home)
        return args.func(args, settings)
    except (FileNotFoundError, ValueError, OSError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
