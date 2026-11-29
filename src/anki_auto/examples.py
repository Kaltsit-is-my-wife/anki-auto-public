"""真题例句抽取、英文/中文切分、截断与候选质量标记（规则手册 §4、§6）。"""

from __future__ import annotations

import re

from .models import CandidateExample, Example, ExcludedExample, MasterRecord
from .wordforms import find_highlight

MEDIA_TITLE_PAT = re.compile(r'media_title="([^"]*)">\s?')

# v1.4：汉字 + CJK 标点 + 全角字符。不含 "" — … 等英文也会用的通用标点。
CJK_PAT = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]")

TAIL_PUNCT = "《》“”‘’（）【】、。；：？！…—·"

# 数字回挪：英文尾部数字 + 中文以这些量词/单位开头时，数字归中文。
NUMBER_UNIT_PREFIXES = (
    "世纪",
    "年代",
    "年",
    "月",
    "日",
    "天",
    "周",
    "星期",
    "个月",
    "小时",
    "分钟",
    "分",
    "秒",
    "岁",
    "%",
    "倍",
    "万",
    "亿",
    "千",
    "百",
    "十",
    "个",
    "次",
    "种",
    "项",
    "条",
    "份",
    "元",
    "美元",
    "英镑",
    "欧元",
    "米",
    "公里",
    "千米",
    "厘米",
    "毫米",
    "平方米",
    "千克",
    "公斤",
    "克",
    "吨",
    "升",
    "毫升",
    "度",
    "摄氏度",
    "多",
    "余",
    "左右",
    "以上",
    "以下",
)
NUMBER_UNIT_PAT = re.compile(
    "^(?:" + "|".join(re.escape(unit) for unit in NUMBER_UNIT_PREFIXES) + ")"
)
FREQ_META_PAT = re.compile(r"\*\s*\w+在历年英语考试中共出现了\s*\d+\s*次.*$")
OPTION_TAIL_PAT = re.compile(r"(?:\s*[A-E]\)\s*)+$")
QUESTION_START_PAT = re.compile(
    r"^\s*(?:Question\s+\d+|Text\s+\d+|Part\s+[A-Z]|Section\s+[A-Z])", re.IGNORECASE
)
ANAPHORA_START_PAT = re.compile(
    r"^\s*(?:It|This|That|These|Those|Such|He|She|They|Their|Its|Them|His|Her)\b",
    re.IGNORECASE,
)
CAPITALIZED_RUN_PAT = re.compile(r"\b([A-Z][a-z]{2,}(?:\s+[A-Z][a-z]{2,})*)\b")

SOURCE_PRIORITY = (
    ("考研英语一", 1),
    ("考研英语二", 2),
    ("六级", 3),
    ("四级", 4),
)


def priority_for(source: str) -> int:
    for keyword, priority in SOURCE_PRIORITY:
        if keyword in source:
            return priority
    return 5


def year_for(source: str) -> int:
    match = re.search(r"(\d{4})", source)
    return int(match.group(1)) if match else 0


def truncate_en(english: str, limit: int = 240) -> str:
    """按词截断英文并加省略号（规则手册 §8.3）。"""
    if len(english) <= limit:
        return english
    cut = english[:limit]
    last_space = cut.rfind(" ")
    if last_space > limit * 0.7:
        cut = cut[:last_space]
    return cut.rstrip() + "…"


_QUOTE_TRANSLATION = str.maketrans(
    {
        '"': '"',
        "“": '"',
        "”": '"',
        "'": "'",
        "‘": "'",
        "’": "'",
    }
)


def normalize_front(text: str) -> str:
    """正面对比前的归一化：空白、引号变体、破折号、省略号。"""
    text = re.sub(r"\s+", " ", text).strip()
    text = text.translate(_QUOTE_TRANSLATION)
    text = re.sub(r"[–—]", "-", text)
    text = text.replace("…", "...")
    return text


def front_key(english: str, limit: int = 240) -> str:
    """正面对比用的规范化键：先截断再压缩空白。"""
    return normalize_front(truncate_en(english, limit))


def split_content(content: str, source: str) -> tuple[str, str]:
    """把一条真题语料切成 (英文, 中文)，执行 v1.4 的回挪规则。"""
    content = content.strip()
    content = FREQ_META_PAT.sub("", content).strip()
    content = re.sub(r'\s*"\s*$', "", content)
    content = re.sub(r'^"\s*', "", content).strip()
    if source and content.startswith(source):
        content = content[len(source) :].strip()

    match = CJK_PAT.search(content)
    if not match:
        return content.strip(), ""

    idx = match.start()
    english = content[:idx].strip().rstrip('"').strip()
    chinese = content[idx:].strip()

    # 选择题选项尾部标号清理（A)～E) 可连续出现）
    while True:
        cleaned = OPTION_TAIL_PAT.sub("", english).strip()
        if cleaned == english:
            break
        english = cleaned

    # 中文标点尾部回挪（v1.4）
    while english and english[-1] in TAIL_PUNCT:
        chinese = english[-1] + chinese
        english = english[:-1].rstrip()

    # 数字回挪：英文尾部数字 + 中文以世纪/年代/年等开头
    number_match = re.search(r"\s*([\d,]+(?:\.\d+)?)$", english)
    if number_match and NUMBER_UNIT_PAT.match(chinese):
        english = english[: number_match.start()].strip()
        chinese = number_match.group(1) + chinese

    return english, chinese


def parse_examples(*raw_definitions: str) -> list[Example]:
    """从一份或多份欧路释义原文中抽取候选例句，并按来源优先级/年份排序。

    多个来源必须分别扫描：直接拼接原文会让最后一条例句吞掉后一份词典全文。
    """
    collected: list[tuple[str, str, str]] = []
    seen: set[tuple[str, str, str]] = set()

    for raw_definition in raw_definitions:
        if not raw_definition:
            continue
        matches = list(MEDIA_TITLE_PAT.finditer(raw_definition))
        for index, match in enumerate(matches):
            source = match.group(1).strip()
            start = match.end()
            end = (
                matches[index + 1].start()
                if index + 1 < len(matches)
                else len(raw_definition)
            )
            english, chinese = split_content(raw_definition[start:end], source)
            if not english and not chinese:
                continue
            key = (source, english, chinese)
            if key in seen:
                continue
            seen.add(key)
            collected.append((source, english, chinese))

    collected.sort(key=lambda item: (priority_for(item[0]), -year_for(item[0])))

    examples: list[Example] = []
    for ordinal, (source, english, chinese) in enumerate(collected, start=1):
        examples.append(
            Example(
                example_id=f"ex_{ordinal:04d}",
                source=source,
                priority=priority_for(source),
                year=year_for(source),
                en=english,
                zh=chinese,
                ordinal=ordinal,
            )
        )
    return examples


def _has_mid_sentence_capital(english: str) -> bool:
    for match in CAPITALIZED_RUN_PAT.finditer(english):
        if match.start() == 0:
            continue
        previous = english[: match.start()].rstrip()
        if previous and previous[-1] in ".!?\"'":
            continue
        return True
    return False


def quality_flags(example: Example, limit: int = 240) -> list[str]:
    """代码只做质量标记，不做语义删除（规则手册 §6.2）。"""
    flags: list[str] = []
    english = example.en.strip()

    if not example.zh.strip():
        flags.append("empty_translation")
    if QUESTION_START_PAT.search(english) or re.search(r"\b[A-E]\)", english):
        flags.append("possible_option_fragment")
    if len(english.split()) < 6 or (english[:1].islower() if english else False):
        flags.append("possible_fragment")
    if ANAPHORA_START_PAT.search(english):
        flags.append("possible_context_dependency")
    if _has_mid_sentence_capital(english):
        flags.append("possible_proper_noun")
    if english.count('"') % 2 == 1 or english.count("“") != english.count("”"):
        flags.append("possible_unbalanced_quote")
    if len(english) > limit:
        flags.append("truncated")

    return flags


def usable(example: Example, word: str, limit: int = 240) -> bool:
    """硬过滤：英文非空、截断后仍能匹配生词。"""
    if not example.en.strip():
        return False
    return find_highlight(truncate_en(example.en, limit), word) is not None


def collect_candidates(
    word: str,
    examples: list[Example],
    *,
    limit: int | None = 5,
    max_chars: int = 240,
    skip_rules: list[tuple[str, str]] | None = None,
    used_front_owners: dict[str, MasterRecord] | None = None,
) -> tuple[list[CandidateExample], list[ExcludedExample]]:
    """Collect usable candidates and record why every other example was dropped.

    `limit=None` collects the whole passable pool without applying an over-limit cap.
    `skip_rules` is a list of `(substring, reason)` pairs. `used_front_owners` maps
    normalized fronts to the master record that already owns them.
    """
    skip_rules = skip_rules or []
    used_front_owners = used_front_owners or {}
    selected: list[CandidateExample] = []
    excluded: list[ExcludedExample] = []

    def _exclude(example: Example, reason: str, detail: str = "", owner=None) -> None:
        excluded.append(
            ExcludedExample(
                example_id=example.example_id,
                source=example.source,
                en=example.en,
                zh=example.zh,
                reason=reason,
                detail=detail,
                owner_word=owner.word if owner else None,
                owner_batch=owner.batch if owner else None,
                owner_type=owner.type if owner else None,
            )
        )

    for example in examples:
        if not example.en.strip():
            _exclude(example, "empty_english")
            continue

        rule = next(
            ((substring, reason) for substring, reason in skip_rules if substring in example.en),
            None,
        )
        if rule is not None:
            _exclude(example, "skip_rule", detail=rule[1])
            continue

        if not usable(example, word, max_chars):
            _exclude(example, "not_usable_after_truncation")
            continue

        owner = used_front_owners.get(front_key(example.en, max_chars))
        if owner is not None:
            _exclude(example, "cross_batch_duplicate", owner=owner)
            continue

        if limit is not None and len(selected) >= limit:
            _exclude(example, "over_limit")
            continue

        selected.append(
            CandidateExample(
                **example.model_dump(),
                flags=quality_flags(example, max_chars),
            )
        )

    return selected, excluded
