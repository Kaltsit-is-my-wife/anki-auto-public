"""卡片文本生成：截断 → 高亮 → 引号替换 → tab 行（规则手册 §8）。"""

from __future__ import annotations

import re
from pathlib import Path

from .examples import truncate_en
from .models import CardLine
from .wordforms import find_highlight

UNKNOWN_MEANING = "【释义待补】"
UNCOMMON_MARK = "（熟词生义）"
HEADER = ("#separator:tab", "#html:true")


def normalize_meaning(meaning: str) -> str:
    meaning = re.sub(r"\s+", " ", meaning).strip()
    meaning = meaning.rstrip("。.").strip()
    return meaning or UNKNOWN_MEANING


def sanitize_field(text: str) -> str:
    return text.replace("\t", " ").replace("\r", " ").replace("\n", " ").strip()


def fix_quotes(text: str) -> str:
    """ASCII 双引号按开闭交替替换为中文引号（规则手册 §8.6）。"""
    out: list[str] = []
    opening = True
    for char in text:
        if char == '"':
            out.append("“" if opening else "”")
            opening = not opening
        else:
            out.append(char)
    return "".join(out)


def build_card(
    *,
    card_id: str,
    card_type: str,
    word: str,
    english: str,
    translation: str,
    meaning: str,
    uncommon_sense: bool = False,
    max_chars: int = 240,
    date_suffix: str = "",
) -> CardLine | None:
    """生成常规/补卡；截断后生词消失时返回 None。"""
    english = sanitize_field(english)
    translation = sanitize_field(translation)
    truncated = truncate_en(english, max_chars)
    hit = find_highlight(truncated, word)
    if hit is None:
        return None

    _matched, start, end = hit
    front = (
        truncated[:start]
        + "<span style='color:blue'><b>"
        + truncated[start:end]
        + "</b></span>"
        + truncated[end:]
    )
    if date_suffix:
        front = f"{front} [{date_suffix}]"

    back = f"{word}:{normalize_meaning(meaning)}."
    if uncommon_sense:
        back += UNCOMMON_MARK
    if translation:
        back += f"<br>{translation}"

    return CardLine(
        card_id=card_id,
        word=word,
        type=card_type,  # type: ignore[arg-type]
        front=fix_quotes(front),
        back=fix_quotes(back),
        front_en_plain=truncated,
        translation=translation,
    )


def build_fallback(*, card_id: str, word: str, meaning: str) -> CardLine:
    word = sanitize_field(word)
    front = f"<span style='color:blue'><b>{word}</b></span>"
    back = f"{word}:{normalize_meaning(meaning)}."
    return CardLine(
        card_id=card_id,
        word=word,
        type="fallback",
        front=fix_quotes(front),
        back=fix_quotes(back),
        front_en_plain="",
        translation="",
    )


def render_cards_text(cards: list[CardLine]) -> str:
    lines = list(HEADER) + [f"{card.front}\t{card.back}" for card in cards]
    return "\n".join(lines) + "\n"


def write_cards_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)


def make_card_id(batch: str, word: str, card_type: str, index: int = 1) -> str:
    base = f"{batch}:{word}:{card_type}"
    return base if index == 1 else f"{base}:{index}"
