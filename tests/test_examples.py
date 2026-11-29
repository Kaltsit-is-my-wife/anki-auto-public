from __future__ import annotations

from anki_auto.examples import (
    front_key,
    normalize_front,
    parse_examples,
    quality_flags,
    split_content,
    truncate_en,
)
from anki_auto.models import Example


def test_number_migration_to_chinese():
    raw = 'media_title="2020年考研英语一、阅读"> The novel appeared in the 17世纪的中国文坛。'
    examples = parse_examples(raw)
    assert len(examples) == 1
    assert examples[0].en == "The novel appeared in the"
    assert examples[0].zh == "17世纪的中国文坛。"


def test_number_migration_with_measure_words():
    raw = 'media_title="2020年考研英语一、阅读"> The study covered 200万人。'
    example = parse_examples(raw)[0]
    assert example.en == "The study covered"
    assert example.zh == "200万人。"

    raw = 'media_title="2020年考研英语一、阅读"> The market grew 3.5亿美元。'
    example = parse_examples(raw)[0]
    assert example.en == "The market grew"
    assert example.zh == "3.5亿美元。"


def test_book_title_punctuation_migration():
    raw = (
        'media_title="2022年考研英语一、阅读"> '
        "He is the author of The Open Mind. “开放思想”一书影响深远。"
    )
    examples = parse_examples(raw)
    assert examples[0].en == "He is the author of The Open Mind."
    assert examples[0].zh == "“开放思想”一书影响深远。"


def test_ascii_quotes_are_cleaned_before_split():
    raw = (
        'media_title="2019年考研英语一、阅读"> '
        '"The quick brown fox jumps over the lazy dog." 一只敏捷的棕色狐狸跳过了懒狗。'
    )
    examples = parse_examples(raw)
    assert examples[0].en == "The quick brown fox jumps over the lazy dog."
    assert examples[0].zh.startswith("一只敏捷")


def test_option_tail_markers_removed():
    raw = 'media_title="2018年考研英语一、阅读"> Which one is correct? A) B) C) 哪一个正确？'
    examples = parse_examples(raw)
    assert examples[0].en == "Which one is correct?"
    assert examples[0].zh == "哪一个正确？"


def test_source_priority_and_year_sorting():
    raw = (
        'media_title="2019年6月四级、阅读"> The first example sentence is long enough. 四级一。'
        'media_title="2015年考研英语一、阅读"> The second example sentence is long enough. 考研一。'
        'media_title="2020年6月六级、阅读"> The third example sentence is long enough. 六级一。'
    )
    examples = parse_examples(raw)
    assert [example.priority for example in examples] == [1, 3, 4]
    assert [example.ordinal for example in examples] == [1, 2, 3]
    assert examples[0].example_id == "ex_0001"


def test_empty_translation_is_kept():
    raw = 'media_title="2010年考研英语一、阅读"> A complete example sentence without translation.'
    examples = parse_examples(raw)
    assert len(examples) == 1
    assert examples[0].zh == ""


def test_multiple_raw_definitions_do_not_leak_dictionary_text():
    cet = 'media_title="2008年考研英语一、阅读"> A sentence that mentions the word target clearly. 一句话。'
    collins = "target ★★★☆☆ 1 [N-COUNT 可数名词] 目标；Target is something you aim at."
    examples = parse_examples(cet, collins)
    assert len(examples) == 1
    assert "★" not in examples[0].en
    assert "★" not in examples[0].zh
    assert "N-COUNT" not in examples[0].zh


def test_split_content_without_chinese():
    english, chinese = split_content("A plain English sentence.", "2020年考研英语一")
    assert english == "A plain English sentence."
    assert chinese == ""


def test_truncate_prefers_word_boundary():
    text = "word " * 100
    truncated = truncate_en(text, 50)
    assert truncated.endswith("…")
    assert len(truncated) <= 51
    assert "wor…" not in truncated


def test_truncate_short_text_unchanged():
    assert truncate_en("short sentence", 240) == "short sentence"


def test_front_key_normalizes_quote_variants():
    assert front_key('He said "yes" today.') == front_key("He said “yes” today.")
    assert normalize_front("a  b\n c") == "a b c"


def test_unbalanced_quote_quality_flag():
    example = Example(
        example_id="ex_0001",
        source="2020年考研英语一、阅读",
        priority=1,
        year=2020,
        en='He called it "nasty.',
        zh="他称之为恶劣的。",
        ordinal=1,
    )
    assert "possible_unbalanced_quote" in quality_flags(example)
