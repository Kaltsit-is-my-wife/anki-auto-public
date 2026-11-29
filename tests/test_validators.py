from __future__ import annotations

from pathlib import Path

from anki_auto.card_builder import build_card, render_cards_text
from anki_auto.validators import validate_cards_file, validate_text


def _card(*, word: str = "test", card_id: str = "2026-01-01:test:primary"):
    card = build_card(
        card_id=card_id,
        card_type="primary",
        word=word,
        english=f"This is a {word} sentence with enough context.",
        translation="这是一个测试句子。",
        meaning="n. 测试",
    )
    assert card is not None
    return card


def test_valid_file_passes(tmp_path: Path):
    path = tmp_path / "cards.txt"
    path.write_text(render_cards_text([_card()]), encoding="utf-8", newline="")
    result = validate_cards_file(path)
    assert result.ok, result.errors


def test_extra_tab_fails():
    text = render_cards_text([_card()]).replace("\t", "\t\t")
    result = validate_text(text)
    assert not result.ok
    assert any("tab" in error for error in result.errors)


def test_ascii_double_quote_fails():
    text = render_cards_text([_card()]).replace("context", 'context "quoted"')
    result = validate_text(text)
    assert not result.ok
    assert any("ASCII" in error for error in result.errors)


def test_bom_fails(tmp_path: Path):
    path = tmp_path / "cards.txt"
    path.write_bytes(b"\xef\xbb\xbf" + render_cards_text([_card()]).encode("utf-8"))
    result = validate_cards_file(path)
    assert not result.ok
    assert any("BOM" in error for error in result.errors)


def test_cut_span_fails():
    text = render_cards_text([_card()]).replace("</b></span>", "")
    result = validate_text(text)
    assert not result.ok
    assert any("高亮" in error or "span" in error for error in result.errors)


def test_duplicate_front_fails():
    text = render_cards_text(
        [_card(card_id="2026-01-01:test:primary"), _card(card_id="2026-01-01:test:supplement")]
    )
    result = validate_text(text)
    assert not result.ok
    assert any("正面重复" in error for error in result.errors)


def test_empty_meaning_fails():
    text = (
        "#separator:tab\n#html:true\n"
        "<span style='color:blue'><b>test</b></span>\ttest:.<br>翻译。\n"
    )
    result = validate_text(text)
    assert not result.ok
    assert any("词义为空" in error for error in result.errors)


def test_br_without_translation_fails():
    text = (
        "#separator:tab\n#html:true\n"
        "<span style='color:blue'><b>test</b></span>\ttest:n. 测试.<br>\n"
    )
    result = validate_text(text)
    assert not result.ok
    assert any("翻译为空" in error for error in result.errors)


def test_highlight_not_matching_word_fails():
    text = (
        "#separator:tab\n#html:true\n"
        "<span style='color:blue'><b>other</b></span>\ttest:n. 测试.\n"
    )
    result = validate_text(text)
    assert not result.ok
    assert any("不匹配" in error for error in result.errors)
