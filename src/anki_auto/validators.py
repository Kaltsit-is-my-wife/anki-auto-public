"""卡片硬校验（规则手册 §13）。"""

from __future__ import annotations

import re
from pathlib import Path

from .card_builder import HEADER, UNCOMMON_MARK
from .dedup import find_duplicate_fronts
from .models import ValidationResult
from .wordforms import same_wordform

SPAN_PAT = re.compile(r"<span style='color:blue'><b>(.+?)</b></span>")
TAG_PAT = re.compile(r"<[^>]+>")


def _plain_front(front: str) -> str:
    return TAG_PAT.sub("", front)


class BatchValidator:
    """Hard format, highlight, and duplicate-front validator for exported Anki files."""

    def __init__(self, *, max_chars: int = 240, allow_empty: bool = False) -> None:
        self.max_chars = max_chars
        self.allow_empty = allow_empty

    def validate_text(self, text: str) -> ValidationResult:
        errors: list[str] = []
        warnings: list[str] = []

        if "\r" in text:
            errors.append("文件包含 CR 换行，应为 LF")
        if '"' in text:
            errors.append(f"文件包含 {text.count(chr(34))} 个 ASCII 双引号")

        lines = text.split("\n")
        if lines and lines[-1] == "":
            lines = lines[:-1]
        if len(lines) < 2 or tuple(lines[:2]) != HEADER:
            errors.append("文件头不是 #separator:tab + #html:true")

        data_lines = lines[2:]
        if not data_lines:
            if self.allow_empty:
                warnings.append("空批次：没有卡片")
            else:
                errors.append("没有数据行")

        fronts: list[tuple[str, str]] = []
        fallback_count = 0
        span_count = 0
        b_count = 0

        for number, line in enumerate(data_lines, start=3):
            if line.count("\t") != 1:
                errors.append(f"第 {number} 行 tab 数为 {line.count(chr(9))}，应为 1")
                continue
            front, back = line.split("\t")

            spans = SPAN_PAT.findall(front)
            span_count += front.count("<span")
            b_count += front.count("<b>")
            if len(spans) != 1:
                errors.append(f"第 {number} 行正面高亮片段数为 {len(spans)}，应为 1")
                continue
            if front.count("<span") != 1 or front.count("</span>") != 1:
                errors.append(f"第 {number} 行 <span> 标签不成对或多于一个")
            if front.count("<b>") != 1 or front.count("</b>") != 1:
                errors.append(f"第 {number} 行 <b> 标签不成对或多于一个")

            if ":" not in back:
                errors.append(f"第 {number} 行背面缺少 word:meaning 结构")
                continue
            word, remainder = back.split(":", 1)
            word = word.strip()

            highlighted = spans[0]
            if not same_wordform(highlighted, word):
                errors.append(
                    f"第 {number} 行高亮文本 {highlighted!r} 与单词 {word!r} 不匹配"
                )

            is_fallback = front.lower().startswith("<span style='color:blue'><b>") and (
                _plain_front(front).strip().lower() == word.lower()
            )
            if is_fallback:
                fallback_count += 1
                if "<br>" in back:
                    errors.append(f"第 {number} 行兜底卡不应包含 <br>")

            if back.count("<br>") > 1:
                errors.append(f"第 {number} 行出现多个 <br>")

            head, _, translation = remainder.partition("<br>")
            if "<br>" in remainder and not translation.strip():
                errors.append(f"第 {number} 行有 <br> 但翻译为空")

            meaning = head.replace(UNCOMMON_MARK, "").strip().rstrip("。.").strip()
            if not meaning:
                errors.append(f"第 {number} 行背面词义为空")

            if not front.strip() or not back.strip():
                errors.append(f"第 {number} 行存在空字段")

            fronts.append((word, _plain_front(front)))

        duplicates = find_duplicate_fronts(fronts, self.max_chars)
        for key, words in duplicates.items():
            errors.append(f"正面重复（{', '.join(sorted(set(words)))}）：{key[:60]}…")

        if not errors:
            warnings.append("卡片硬校验通过")

        return ValidationResult(
            ok=not errors,
            errors=errors,
            warnings=warnings,
            stats={
                "cards": len(data_lines),
                "fallbacks": fallback_count,
                "spans": span_count,
                "bold_tags": b_count,
                "duplicate_fronts": len(duplicates),
            },
        )

    def validate_file(self, path: Path) -> ValidationResult:
        raw = path.read_bytes()
        errors: list[str] = []
        warnings: list[str] = []

        if raw.startswith(b"\xef\xbb\xbf"):
            errors.append("文件带 UTF-8 BOM，应为无 BOM")
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            return ValidationResult(
                ok=False,
                errors=[f"文件不是合法 UTF-8：{exc}"],
                warnings=warnings,
                stats={},
            )

        result = self.validate_text(text)
        result.errors = errors + result.errors
        result.warnings = warnings + result.warnings
        result.ok = not result.errors
        return result


def validate_text(
    text: str, *, max_chars: int = 240, allow_empty: bool = False
) -> ValidationResult:
    return BatchValidator(max_chars=max_chars, allow_empty=allow_empty).validate_text(text)


def validate_cards_file(
    path: Path, *, max_chars: int = 240, allow_empty: bool = False
) -> ValidationResult:
    return BatchValidator(max_chars=max_chars, allow_empty=allow_empty).validate_file(path)
