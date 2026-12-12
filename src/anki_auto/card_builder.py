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


class CardBuilder:
    """Object-oriented card formatter that builds, highlights, and renders Anki cards."""

    def __init__(
        self,
        *,
        max_chars: int = 240,
        unknown_meaning: str = UNKNOWN_MEANING,
        uncommon_mark: str = UNCOMMON_MARK,
        header: tuple[str, ...] = HEADER,
    ) -> None:
        self.max_chars = max_chars
        self.unknown_meaning = unknown_meaning
        self.uncommon_mark = uncommon_mark
        self.header = header

    def normalize_meaning(self, meaning: str) -> str:
        meaning = re.sub(r"\s+", " ", meaning).strip()
        meaning = meaning.rstrip("。.").strip()
        return meaning or self.unknown_meaning

    def sanitize_field(self, text: str) -> str:
        return text.replace("\t", " ").replace("\r", " ").replace("\n", " ").strip()

    def fix_quotes(self, text: str) -> str:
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
        self,
        *,
        card_id: str,
        card_type: str,
        word: str,
        english: str,
        translation: str,
        meaning: str,
        uncommon_sense: bool = False,
        max_chars: int | None = None,
    ) -> CardLine | None:
        """生成常规/补卡；截断后生词消失时返回 None。"""
        english = self.sanitize_field(english)
        translation = self.sanitize_field(translation)
        limit = self.max_chars if max_chars is None else max_chars
        truncated = truncate_en(english, limit)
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

        back = f"{word}:{self.normalize_meaning(meaning)}."
        if uncommon_sense:
            back += self.uncommon_mark
        if translation:
            back += f"<br>{translation}"

        return CardLine(
            card_id=card_id,
            word=word,
            type=card_type,  # type: ignore[arg-type]
            front=self.fix_quotes(front),
            back=self.fix_quotes(back),
            front_en_plain=truncated,
            translation=translation,
        )

    def build_fallback(self, *, card_id: str, word: str, meaning: str) -> CardLine:
        word = self.sanitize_field(word)
        front = f"<span style='color:blue'><b>{word}</b></span>"
        back = f"{word}:{self.normalize_meaning(meaning)}."
        return CardLine(
            card_id=card_id,
            word=word,
            type="fallback",
            front=self.fix_quotes(front),
            back=self.fix_quotes(back),
            front_en_plain="",
            translation="",
        )

    def render(self, cards: list[CardLine]) -> str:
        lines = list(self.header) + [f"{card.front}\t{card.back}" for card in cards]
        return "\n".join(lines) + "\n"

    def write(self, path: Path, cards: list[CardLine]) -> None:
        write_cards_text(path, self.render(cards))


_DEFAULT_BUILDER = CardBuilder()


def normalize_meaning(meaning: str) -> str:
    return _DEFAULT_BUILDER.normalize_meaning(meaning)


def sanitize_field(text: str) -> str:
    return _DEFAULT_BUILDER.sanitize_field(text)


def fix_quotes(text: str) -> str:
    """ASCII 双引号按开闭交替替换为中文引号（规则手册 §8.6）。"""
    return _DEFAULT_BUILDER.fix_quotes(text)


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
) -> CardLine | None:
    """生成常规/补卡；截断后生词消失时返回 None。"""
    return CardBuilder(max_chars=max_chars).build_card(
        card_id=card_id,
        card_type=card_type,
        word=word,
        english=english,
        translation=translation,
        meaning=meaning,
        uncommon_sense=uncommon_sense,
    )


def build_fallback(*, card_id: str, word: str, meaning: str) -> CardLine:
    return _DEFAULT_BUILDER.build_fallback(card_id=card_id, word=word, meaning=meaning)


def render_cards_text(cards: list[CardLine]) -> str:
    return _DEFAULT_BUILDER.render(cards)


def write_cards_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)


def make_card_id(batch: str, word: str, card_type: str, index: int = 1) -> str:
    base = f"{batch}:{word}:{card_type}"
    return base if index == 1 else f"{base}:{index}"
