"""Interactive terminal review for the P1b queue.

This module is presentation only. Decisions are validated and applied by
`review.py`, so a future GUI or web page can reuse the same service.
"""

from __future__ import annotations

import textwrap
from datetime import datetime
from pathlib import Path

from .config import Settings
from .deferred import load_queue, save_queue
from .models import (
    AcceptedFile,
    CandidatesFile,
    DraftsFile,
    ReviewDecision,
    ReviewFile,
    ReviewItem,
)
from .review import (
    ReviewError,
    apply_decision,
    pending_items,
    record_decision,
    save_accepted,
    save_review,
)

WIDTH = 78


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _wrap(text: str, indent: str = "      ") -> str:
    return textwrap.fill(
        " ".join(str(text).split()),
        width=WIDTH,
        initial_indent=indent,
        subsequent_indent=indent,
    )


def _print_candidate_line(candidate, mark: str = " ") -> None:
    flags = f"  flags={','.join(candidate.flags)}" if candidate.flags else ""
    print(f" {mark} {candidate.example_id}  [{candidate.source}] {candidate.year}{flags}")
    print(_wrap(candidate.en))
    if candidate.zh:
        print(_wrap(candidate.zh))


def _print_item(item: ReviewItem, index: int, total: int) -> None:
    print("=" * WIDTH)
    print(f"[{index}/{total}] {item.word}   状态：{item.status}")
    print(f"复核原因：{', '.join(item.reasons) or '无'}")

    if item.senses:
        print("Collins 义项：")
        for sense in item.senses:
            print(f"  {sense.num}. [{sense.pos}] {sense.zh}")

    if item.previous:
        print("历史义项：")
        for record in item.previous[-3:]:
            print(f"  - {record.batch}/{record.type}: {record.meaning}")

    decision = item.draft
    primary = decision.primary
    supplement = decision.supplement
    print("草稿：")
    if primary.example_id:
        print(f"  主卡：{primary.example_id}")
    else:
        print("  主卡：（无例句）")
    if primary.meaning:
        print(f"    义项：{primary.meaning}")
    print(
        f"    confidence={primary.confidence} "
        f"needs_review={primary.needs_review} "
        f"uncommon_sense={primary.uncommon_sense}"
    )
    if primary.example_quality:
        print(
            f"    例句质量={primary.example_quality} "
            f"target_usage={primary.target_usage_clarity or '未评估'} "
            f"complexity={primary.sentence_complexity or '未评估'} "
            f"decoupled={primary.decoupled}"
        )
    if primary.example_issues:
        print(_wrap(f"例句问题：{', '.join(primary.example_issues)}"))
    if primary.reason:
        print(_wrap(f"理由：{primary.reason}"))
    if supplement.action != "none":
        print(
            f"  补卡：action={supplement.action} "
            f"example={supplement.example_id or '无'} "
            f"meaning={supplement.meaning or '无'}"
        )
        if supplement.reason:
            print(_wrap(f"理由：{supplement.reason}"))

    print("候选：")
    if not item.candidates:
        print("  （无候选例句）")
    assessments = {a.example_id: a for a in decision.candidate_assessments}
    for candidate in item.candidates:
        mark = "*" if candidate.example_id == primary.example_id else " "
        _print_candidate_line(candidate, mark)
        assessment = assessments.get(candidate.example_id)
        if assessment is not None:
            issues = ", ".join(assessment.issues) or "无"
            print(
                f"      assess: sense_fit={assessment.sense_fit} "
                f"clarity={assessment.clarity} issues={issues}"
            )
        if candidate.example_id == supplement.example_id:
            print("      （当前补卡例句）")

    if item.decision is not None:
        summary = item.decision.action
        if item.decision.primary_example_id:
            summary += f" → {item.decision.primary_example_id}"
        if item.decision.primary_meaning:
            summary += f" / {item.decision.primary_meaning}"
        if item.decision.comment:
            summary += f" / {item.decision.comment}"
        print(f"上次决定：{summary}")


def _print_help() -> None:
    print("操作：a 批准草稿（defer 草稿则进延迟队列） | p 仅保留主卡/丢弃补卡 | c 改例句/义项 | f 兜底卡 | d 延迟 | s 跳过")
    print("      b 上一条 | n 下一条 | ? 帮助 | q 保存并退出")


def _read(input_func, prompt: str) -> str | None:
    try:
        return input_func(prompt)
    except EOFError:
        return None


def _ask_action(input_func) -> str | None:
    _print_help()
    mapping = {
        "a": "approve",
        "approve": "approve",
        "p": "approve_primary",
        "approve-primary": "approve_primary",
        "c": "change",
        "change": "change",
        "f": "fallback",
        "fallback": "fallback",
        "d": "defer",
        "defer": "defer",
        "s": "skip",
        "skip": "skip",
        "b": "back",
        "back": "back",
        "n": "next",
        "next": "next",
        "q": "quit",
        "quit": "quit",
        "?": "help",
        "h": "help",
    }
    while True:
        raw = _read(input_func, "选择：")
        if raw is None:
            return None
        key = raw.strip().lower()
        if key in mapping:
            return mapping[key]
        print("无效选择，请输入 a/p/c/f/d/s/b/n/q。")


def _ask_candidate(
    item: ReviewItem,
    label: str,
    input_func,
    *,
    default_id: str | None = None,
) -> str | None:
    if not item.candidates:
        print("没有可选例句。")
        return None
    print(f"{label}候选：")
    for index, candidate in enumerate(item.candidates, start=1):
        flags = f" flags={','.join(candidate.flags)}" if candidate.flags else ""
        print(f"  {index}) {candidate.example_id}  [{candidate.source}]{flags}")
    ids = {candidate.example_id for candidate in item.candidates}
    hint = f"回车保留 {default_id}" if default_id else "回车取消"
    while True:
        raw = _read(
            input_func,
            f"选择{label}例句编号（1-{len(item.candidates)}）或 example_id，{hint}：",
        )
        if raw is None:
            return None
        value = raw.strip()
        if not value:
            return default_id
        if value.isdigit():
            number = int(value)
            if 1 <= number <= len(item.candidates):
                return item.candidates[number - 1].example_id
        elif value in ids:
            return value
        print("无效例句，请重试。")


def _ask_meaning(default: str, label: str, input_func) -> str | None:
    shown = default or "空"
    raw = _read(input_func, f"{label}（回车保留：{shown}）：")
    if raw is None:
        return None
    return raw.strip() or default


def _ask_comment(input_func, *, required: bool = False) -> str | None:
    while True:
        raw = _read(input_func, "备注：")
        if raw is None:
            return None
        value = raw.strip()
        if required and not value:
            print("请填写跳过原因。")
            continue
        return value


def _build_change(item: ReviewItem, input_func) -> ReviewDecision | None:
    primary_id = _ask_candidate(
        item,
        "主卡",
        input_func,
        default_id=item.draft.primary.example_id,
    )
    if primary_id is None:
        return None
    primary_meaning = _ask_meaning(item.draft.primary.meaning, "主卡义项", input_func)
    if primary_meaning is None:
        return None

    supplement = item.draft.supplement
    drop_supplement = False
    supplement_example_id = None
    supplement_meaning = None
    if supplement.action in ("create", "needs_review") and supplement.example_id:
        raw = _read(input_func, "补卡 [k]eep / [d]rop / [c]hange（默认 k）：")
        if raw is None:
            return None
        choice = raw.strip().lower() or "k"
        if choice in ("d", "drop"):
            drop_supplement = True
        elif choice in ("c", "change"):
            supplement_example_id = _ask_candidate(
                item,
                "补卡",
                input_func,
                default_id=supplement.example_id,
            )
            if supplement_example_id is None:
                return None
            supplement_meaning = _ask_meaning(supplement.meaning or "", "补卡义项", input_func)
            if supplement_meaning is None:
                return None
        else:
            if primary_id == supplement.example_id:
                print("主卡选中的正是原补卡例句，补卡已自动丢弃。")
                drop_supplement = True

    comment = _ask_comment(input_func)
    if comment is None:
        return None
    return ReviewDecision(
        action="change",
        primary_example_id=primary_id,
        primary_meaning=primary_meaning,
        supplement_example_id=supplement_example_id,
        supplement_meaning=supplement_meaning,
        drop_supplement=drop_supplement,
        comment=comment,
    )


def _build_fallback(item: ReviewItem, input_func) -> ReviewDecision | None:
    meaning = _ask_meaning(item.draft.primary.meaning, "兜底义项", input_func)
    if meaning is None:
        return None
    comment = _ask_comment(input_func)
    if comment is None:
        return None
    return ReviewDecision(action="fallback", primary_meaning=meaning, comment=comment)


def _build_simple(action: str, input_func) -> ReviewDecision | None:
    comment = _ask_comment(input_func, required=(action == "skip"))
    if comment is None:
        return None
    return ReviewDecision(action=action, comment=comment)


def _describe(cards, warnings: list[str]) -> None:
    if cards:
        parts = [f"{card.type}:{card.example_id or '无例句'}" for card in cards]
        print(f"已生成：{'；'.join(parts)}")
    else:
        print("已记录：本次不出卡")
    for warning in warnings:
        print(f"  - {warning}")


def run_interactive(
    batch: str,
    review: ReviewFile,
    drafts: DraftsFile,
    candidates: CandidatesFile,
    accepted: AcceptedFile,
    settings: Settings,
    *,
    word: str | None = None,
    include_done: bool = False,
    accepted_path: Path | None = None,
    input_func=input,
) -> int:
    """Review pending items one by one; save after every decision.

    Returns 0 when no pending items remain, 3 when items are still pending
    (quit/EOF), and 1 when the requested word does not exist.
    """
    if word:
        selected = [item for item in review.items if item.word.lower() == word.lower()]
        if not selected:
            print(f"复核队列中没有单词：{word}")
            return 1
    elif include_done:
        selected = list(review.items)
    else:
        selected = pending_items(review)

    if not selected:
        print("没有待复核项。")
        return 0

    review_path = settings.runs_dir(batch) / "review.json"
    accepted_path = accepted_path or settings.accepted_path(batch)
    queue = load_queue(settings.deferred_path)

    start = 0
    if include_done and not word:
        pending = pending_items(review)
        if pending:
            start = selected.index(pending[0])

    index = start
    total = len(selected)
    try:
        while index < total:
            item = selected[index]
            _print_item(item, index + 1, total)
            action = _ask_action(input_func)
            if action is None:
                print("\n输入结束，已保存当前进度。")
                break
            if action == "quit":
                break
            if action == "help":
                continue
            if action == "back":
                index = max(0, index - 1)
                continue
            if action == "next":
                index += 1
                continue

            if action == "change":
                decision = _build_change(item, input_func)
            elif action == "fallback":
                decision = _build_fallback(item, input_func)
            elif action == "approve":
                decision = ReviewDecision(action="approve")
            elif action == "approve_primary":
                decision = ReviewDecision(action="approve_primary")
            else:
                decision = _build_simple(action, input_func)
            if decision is None:
                continue

            decision.decided_at = _now()
            try:
                cards, warnings = apply_decision(
                    batch=batch,
                    item=item,
                    drafts=drafts,
                    candidates=candidates,
                    accepted=accepted,
                    queue=queue,
                    decision=decision,
                )
            except ReviewError as exc:
                print(f"无法应用：{exc}")
                continue

            record_decision(review, item, decision)
            save_review(review_path, review)
            save_accepted(accepted_path, accepted)
            save_queue(settings.deferred_path, queue)
            _describe(cards, warnings)
            pending = len(pending_items(review))
            print(f"进度：待复核 {pending} 项；已保存。")
            index += 1
    except KeyboardInterrupt:
        print("\n已中断，当前进度已保存。")

    pending = pending_items(review)
    if pending:
        print(f"仍有 {len(pending)} 项待复核：{', '.join(item.word for item in pending)}")
        return 3
    print("复核完成，没有待处理项。")
    return 0


def print_review_list(review: ReviewFile) -> None:
    pending = pending_items(review)
    print(
        f"批次 {review.batch}：共 {len(review.items)} 项，"
        f"待复核 {len(pending)} 项，自动接受 {len(review.auto_accepted)} 词"
    )
    for item in review.items:
        primary = item.draft.primary
        if primary.example_id:
            target = primary.example_id
        elif item.draft.recommendation == "fallback":
            target = "(fallback)"
        else:
            target = "(defer)"
        quality = f" [{primary.example_quality}]" if primary.example_quality else ""
        print(
            f"- [{item.status}] {item.word}: {target}{quality} / "
            f"{primary.meaning or '无义项'}"
        )
        print(f"    原因：{', '.join(item.reasons) or '无'}")
        if item.decision is not None:
            comment = f" / {item.decision.comment}" if item.decision.comment else ""
            print(f"    决定：{item.decision.action}{comment}")
