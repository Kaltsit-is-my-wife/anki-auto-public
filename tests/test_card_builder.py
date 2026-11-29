from __future__ import annotations

from anki_auto.card_builder import (
    build_card,
    build_fallback,
    fix_quotes,
    normalize_meaning,
    render_cards_text,
)


def _build(english: str, translation: str = "翻译。", meaning: str = "n. 测试", **kwargs):
    return build_card(
        card_id="2026-01-01:test:primary",
        card_type="primary",
        word="test",
        english=english,
        translation=translation,
        meaning=meaning,
        **kwargs,
    )


def test_truncate_happens_before_highlight():
    english = "prefix " * 60 + "the target word test appears here."
    card = _build(english, max_chars=240)
    assert card is None


def test_highlight_applied_after_truncation():
    english = ("filler " * 30) + "and then test appears near the end."
    card = _build(english, max_chars=240)
    assert card is not None
    assert "<span style='color:blue'><b>test</b></span>" in card.front
    assert card.front.endswith("…")


def test_meaning_normalization_and_period():
    assert normalize_meaning("n. 测试。") == "n. 测试"
    assert normalize_meaning("  ") == "【释义待补】"
    card = _build("This is a test sentence.", meaning="n. 测试。")
    assert card is not None
    assert card.back.startswith("test:n. 测试.<br>翻译。")


def test_empty_translation_has_no_br():
    card = _build("This is a test sentence.", translation="")
    assert card is not None
    assert "<br>" not in card.back


def test_uncommon_sense_marker():
    card = _build("This is a test sentence.", uncommon_sense=True)
    assert card is not None
    assert "（熟词生义）" in card.back


def test_fix_quotes_alternates():
    assert fix_quotes('He said "yes" and "no".') == "He said “yes” and “no”."


def test_ascii_quotes_removed_from_card():
    card = _build('This is a "test" sentence.')
    assert card is not None
    assert '"' not in card.front
    assert "“" in card.front and "”" in card.front


def test_fallback_format():
    card = build_fallback(card_id="2026-01-01:test:fallback", word="test", meaning="n. 测试")
    assert card.front == "<span style='color:blue'><b>test</b></span>"
    assert card.back == "test:n. 测试."
    assert card.translation == ""


def test_render_cards_text_header_and_single_tab():
    card = _build("This is a test sentence.")
    assert card is not None
    text = render_cards_text([card])
    lines = text.rstrip("\n").split("\n")
    assert lines[0] == "#separator:tab"
    assert lines[1] == "#html:true"
    assert lines[2].count("\t") == 1
    assert text.endswith("\n")
