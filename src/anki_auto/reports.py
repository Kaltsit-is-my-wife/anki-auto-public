"""批次报告与交付清单（规则手册 §10.3、§13.4）。"""

from __future__ import annotations

import json
import subprocess
from collections import Counter
from datetime import datetime
from pathlib import Path

from .models import (
    AcceptedFile,
    CandidatesFile,
    CardLine,
    DeferredQueue,
    InspectionReport,
    Plan,
    ValidationResult,
)


def git_commit(project_root: Path) -> str:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=project_root,
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
        return result.stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def build_report(
    *,
    batch: str,
    inspection: InspectionReport | None,
    plan: Plan,
    candidates: CandidatesFile,
    accepted: AcceptedFile,
    cards: list[CardLine],
    validation: ValidationResult,
    batch_duplicates: dict[str, list[str]],
    cross_batch_duplicates: list[tuple[str, str]],
    build_warnings: list[str],
    replacement_duplicates: list[tuple[str, str]] | None = None,
    code_commit: str,
    deferred_queue: DeferredQueue | None = None,
    model: str = "manual",
    prompt_version: str = "p0_manual",
    llm_usage: dict[str, int] | None = None,
) -> dict:
    by_type: dict[str, list[str]] = {"primary": [], "supplement": [], "fallback": []}
    for card in cards:
        by_type[card.type].append(card.word)

    fallback_words = by_type["fallback"]
    meaning_missing = [
        card.word
        for card in accepted.cards
        if not card.meaning.strip() or "【释义待补】" in card.meaning
    ]
    low_confidence = [
        card.card_id
        for card in accepted.cards
        if (card.confidence != "high" or card.needs_review)
        and card.review_status not in ("approved", "overridden")
    ]
    overrides = [
        card.card_id
        for card in accepted.cards
        if card.human_override or card.review_status == "overridden"
    ]
    authored_counts = Counter(card.authored_by or "unknown" for card in accepted.cards)
    review_counts = Counter(card.review_status for card in accepted.cards)
    reviewer_counts = Counter(card.reviewed_by or "none" for card in accepted.cards)

    primary_cards = [card for card in accepted.cards if card.type == "primary"]
    quality_counts = Counter(
        card.example_quality or "unset" for card in primary_cards
    )
    target_usage_counts = Counter(
        card.target_usage_clarity or "unset" for card in primary_cards
    )
    complexity_counts = Counter(
        card.sentence_complexity or "unset" for card in primary_cards
    )
    decoupled_counts = Counter(
        "decoupled"
        if card.decoupled is True
        else "coupled"
        if card.decoupled is False
        else "unset"
        for card in primary_cards
    )
    issue_counts = Counter(
        issue for card in primary_cards for issue in card.example_issues
    )

    candidate_words = {item.word for item in candidates.words if item.candidates}
    uncovered = [word for word in plan.new_words if word not in candidate_words]
    accepted_words = {card.word for card in accepted.cards}
    words_without_card = [word for word in plan.new_words if word not in accepted_words]

    open_deferred = [
        entry.model_dump()
        for entry in (deferred_queue.words if deferred_queue else [])
        if entry.status == "open"
    ]
    exclusion_counts = Counter(
        example.reason for item in candidates.words for example in item.excluded
    )
    exclusion_by_word = {
        item.word: [
            {
                "example_id": example.example_id,
                "reason": example.reason,
                "owner_word": example.owner_word,
                "owner_batch": example.owner_batch,
            }
            for example in item.excluded
        ]
        for item in candidates.words
        if item.excluded
    }

    input_hashes = {}
    if inspection:
        for item in inspection.files:
            input_hashes[Path(item.path).name] = item.sha256

    report = {
        "batch": batch,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "trace": {
            "code_commit": code_commit,
            "prompt_version": prompt_version,
            "model": model,
            "input_hashes": input_hashes,
        },
        "llm_usage": llm_usage or {},
        "counts": {
            "input_words": plan.input_words,
            "new_words": len(plan.new_words),
            "skipped_old_words": len(plan.processed_words),
            "cards": len(cards),
            "primary": len(by_type["primary"]),
            "supplement": len(by_type["supplement"]),
            "fallback": len(by_type["fallback"]),
        },
        "provenance": {
            "authored_by": dict(sorted(authored_counts.items())),
            "review_status": dict(sorted(review_counts.items())),
            "reviewed_by": dict(sorted(reviewer_counts.items())),
        },
        "clarity": {
            "primary_example_quality": dict(sorted(quality_counts.items())),
            "primary_target_usage_clarity": dict(sorted(target_usage_counts.items())),
            "primary_sentence_complexity": dict(sorted(complexity_counts.items())),
            "primary_decoupled": dict(sorted(decoupled_counts.items())),
            "primary_example_issues": dict(sorted(issue_counts.items())),
        },
        "lists": {
            "fallback_cards": fallback_words,
            "meaning_missing": meaning_missing,
            "supplement_missing": [],
            "low_confidence_or_review": low_confidence,
            "human_overrides": overrides,
            "skipped_old_words": plan.processed_words,
            "no_candidate_words": uncovered,
            "words_without_card": words_without_card,
            "deferred_words": [entry["word"] for entry in open_deferred],
            "no_suitable_supplement": [],
            "llm_failures": [],
            "batch_duplicate_fronts": batch_duplicates,
            "cross_batch_duplicate_fronts": [
                {"word": word, "front": front} for word, front in cross_batch_duplicates
            ],
            "same_word_replacement_fronts": [
                {"word": word, "front": front}
                for word, front in (replacement_duplicates or [])
            ],
        },
        "replacements": [record.model_dump() for record in plan.replacements],
        "deferred": {
            "open_count": len(open_deferred),
            "entries": open_deferred,
        },
        "candidate_exclusions": {
            "counts": dict(sorted(exclusion_counts.items())),
            "by_word": exclusion_by_word,
        },
        "validation": validation.model_dump(),
        "warnings": build_warnings + plan.warnings + candidates.warnings,
    }
    return report


def render_markdown(report: dict) -> str:
    counts = report["counts"]
    lists = report["lists"]
    validation = report["validation"]

    def listing(values: list) -> str:
        return "、".join(str(value) for value in values) if values else "无"

    def counts_text(values: dict) -> str:
        return "、".join(f"{key}={value}" for key, value in values.items()) if values else "无"

    lines = [
        f"# {report['batch']} 批次报告",
        "",
        f"生成时间：{report['generated_at']}",
        "",
        "## 概览",
        "",
        f"- 输入词数：{counts['input_words']}",
        f"- 新词：{counts['new_words']}",
        f"- 跳过老词：{counts['skipped_old_words']}",
        f"- 卡片总数：{counts['cards']}（常规 {counts['primary']} / 补卡 {counts['supplement']} / 兜底 {counts['fallback']}）",
        "",
        "## 来源与复核",
        "",
        f"- 作者：{counts_text((report.get('provenance') or {}).get('authored_by', {}))}",
        f"- 复核状态：{counts_text((report.get('provenance') or {}).get('review_status', {}))}",
        f"- 复核人：{counts_text((report.get('provenance') or {}).get('reviewed_by', {}))}",
        "",
        "## 例句清晰度",
        "",
        f"- 主卡例句质量：{counts_text((report.get('clarity') or {}).get('primary_example_quality', {}))}",
        f"- 目标词用法清晰度：{counts_text((report.get('clarity') or {}).get('primary_target_usage_clarity', {}))}",
        f"- 句子复杂度：{counts_text((report.get('clarity') or {}).get('primary_sentence_complexity', {}))}",
        f"- 解耦情况：{counts_text((report.get('clarity') or {}).get('primary_decoupled', {}))}",
        f"- 例句问题：{counts_text((report.get('clarity') or {}).get('primary_example_issues', {}))}",
        "",
        "## 交付清单",
        "",
        f"1. 无例句兜底卡：{listing(lists['fallback_cards'])}",
        f"2. 释义待补：{listing(lists['meaning_missing'])}",
        f"3. 熟义补卡缺失：{listing(lists['supplement_missing'])}",
        f"4. 低置信度/待人工确认：{listing(lists['low_confidence_or_review'])}",
        f"5. 人工 override：{listing(lists['human_overrides'])}",
        f"6. 老词跳过：{listing(lists['skipped_old_words'])}",
        f"7. 无候选例句：{listing(lists['no_candidate_words'])}",
        f"8. 未出卡的新词：{listing(lists['words_without_card'])}",
        f"9. 延迟队列：{listing(lists['deferred_words'])}",
        "",
        "## 格式验证",
        "",
        f"- 结果：{'通过' if validation['ok'] else '失败'}",
    ]
    if validation["stats"]:
        stats = "，".join(f"{key}={value}" for key, value in validation["stats"].items())
        lines.append(f"- 统计：{stats}")
    for error in validation["errors"]:
        lines.append(f"- 错误：{error}")

    deferred = report.get("deferred", {})
    lines += ["", "## 延迟队列", ""]
    lines.append(f"- 待处理：{deferred.get('open_count', 0)}")
    for entry in deferred.get("entries", []):
        blocked = "、".join(
            f"{item.get('owner_word')}/{item.get('owner_batch')}"
            for item in entry.get("blocked_by", [])
        ) or "无"
        available = "、".join(entry.get("available_candidates", [])) or "无"
        lines.append(
            f"- {entry['word']}（自 {entry['deferred_from']}，{entry['reason']}）："
            f"被 {blocked} 占用；可用候选 {available}"
        )

    exclusions = report.get("candidate_exclusions", {})
    exclusion_counts = exclusions.get("counts", {})
    lines += ["", "## 候选排除", ""]
    if exclusion_counts:
        lines.append(
            "- 合计："
            + "，".join(f"{reason}={count}" for reason, count in exclusion_counts.items())
        )
        lines.append("- 按词：")
        for word, items in exclusions.get("by_word", {}).items():
            reason_counts = Counter(item["reason"] for item in items)
            summary = "，".join(
                f"{reason}={count}" for reason, count in sorted(reason_counts.items())
            )
            lines.append(f"  - {word}: {summary}")
    else:
        lines.append("- 无")

    duplicates = lists["batch_duplicate_fronts"]
    lines.append("")
    lines.append("## 撞句检查")
    lines.append("")
    lines.append(f"- 批内重复正面：{len(duplicates)}")
    for key, words in duplicates.items():
        lines.append(f"  - {', '.join(sorted(set(words)))}：{key[:80]}…")
    lines.append(f"- 跨批重复正面：{len(lists['cross_batch_duplicate_fronts'])}")
    for item in lists["cross_batch_duplicate_fronts"]:
        lines.append(f"  - {item['word']}：{item['front'][:80]}…")

    trace = report["trace"]
    lines += [
        "",
        "## 可追溯信息",
        "",
        f"- 代码 commit：{trace['code_commit']}",
        f"- 提示词版本：{trace['prompt_version']}",
        f"- 模型：{trace['model']}",
    ]
    for name, digest in trace["input_hashes"].items():
        lines.append(f"- 输入 {name}：{digest}")

    usage = report.get("llm_usage") or {}
    if usage:
        lines += [
            "",
            "## LLM 用量",
            "",
            f"- 本次 API 调用：{usage.get('api_calls', 0)} 次",
            f"- 本次 prompt tokens：{usage.get('prompt_tokens', 0)}",
            f"- 本次 completion tokens：{usage.get('completion_tokens', 0)}",
            f"- 本次 total tokens：{usage.get('total_tokens', 0)}",
        ]
        if usage.get("cache_hits"):
            lines.append(
                f"- 缓存命中：{usage.get('cache_hits')} 词；"
                f"缓存对应 tokens：{usage.get('cached_total_tokens', 0)}"
                "（历史生成成本，非本次计费）"
            )
        if usage.get("total_tokens", 0) == 0 and usage.get("cached_total_tokens", 0):
            lines.append("- 本次未调用外部 API（全部命中缓存）")

    if report["warnings"]:
        lines += ["", "## 警告", ""]
        lines.extend(f"- {warning}" for warning in report["warnings"])

    return "\n".join(lines) + "\n"


def write_reports(runs_dir: Path, report: dict) -> tuple[Path, Path]:
    runs_dir.mkdir(parents=True, exist_ok=True)
    json_path = runs_dir / "report.json"
    markdown_path = runs_dir / "report.md"
    json_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    markdown_path.write_text(render_markdown(report), encoding="utf-8")
    return json_path, markdown_path
