from __future__ import annotations

import json
from pathlib import Path

import pytest

from anki_auto.config import Settings
from anki_auto.corpus import CorpusError, build_corpus, inspect_corpus
from anki_auto.corpus import store as store_module
from anki_auto.corpus.adapters.base import file_sha256
from anki_auto.corpus.adapters.eudic import _extract_word, parse_html_examples
from anki_auto.corpus.models import RawEntry, SourceInfo, entry_hash, normalize_word
from anki_auto.corpus.registry import scan_dictionary_root
from anki_auto.corpus.store import open_readonly


class FakeAdapter:
    format = "fake"
    extensions = (".fake",)
    parser_version = "fake-v1"

    def inspect(
        self, path: Path, *, dict_id: str, display_name: str
    ) -> SourceInfo:
        entries = list(self.iter_entries(path, dict_id=dict_id))
        return SourceInfo(
            dict_id=dict_id,
            display_name=display_name,
            format=self.format,
            path=str(path),
            source_hash=file_sha256(path),
            size_bytes=path.stat().st_size,
            entry_count=len(entries),
            parser_version=self.parser_version,
            ok=True,
        )

    def iter_entries(self, path: Path, *, dict_id: str):
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            word, html = line.split("\t", 1)
            yield RawEntry(
                dict_id=dict_id,
                word=word,
                word_norm=normalize_word(word),
                entry_html=html,
                entry_hash=entry_hash(html),
            )


class FailingAdapter(FakeAdapter):
    def inspect(
        self, path: Path, *, dict_id: str, display_name: str
    ) -> SourceInfo:
        raise CorpusError("unsupported test format")


def _settings(tmp_path: Path) -> Settings:
    home = tmp_path / "home"
    (home / "dictionaries").mkdir(parents=True)
    return Settings.for_home(home)


def _write_dict(root: Path, dict_id: str, entries: list[tuple[str, str]]) -> None:
    folder = root / dict_id
    folder.mkdir()
    text = "\n".join(f"{word}\t{html}" for word, html in entries) + "\n"
    (folder / "source.fake").write_text(text, encoding="utf-8")


def test_corpus_build_creates_multi_dictionary_schema(tmp_path: Path):
    settings = _settings(tmp_path)
    _write_dict(
        settings.dictionaries_root,
        "alpha",
        [("implicit", "<p>A</p>"), ("metric", "<p>B</p>")],
    )
    _write_dict(settings.dictionaries_root, "beta", [("implicit", "<p>C</p>")])

    report = build_corpus(settings, adapters=[FakeAdapter()])

    assert [item.dict_id for item in report.dictionaries] == ["alpha", "beta"]
    assert [item.entry_count for item in report.dictionaries] == [2, 1]
    assert settings.corpus_path.exists()
    assert not settings.corpus_path.with_name(
        settings.corpus_path.name + ".tmp"
    ).exists()
    assert (settings.corpus_path.parent / "inspect_report.json").exists()
    assert (settings.corpus_path.parent / "build_report.json").exists()

    conn = open_readonly(settings.corpus_path)
    try:
        dictionaries = conn.execute(
            "SELECT dict_id, entry_count, priority FROM dictionaries ORDER BY dict_id"
        ).fetchall()
        entries = conn.execute(
            "SELECT dict_id, word_norm, entry_hash FROM entries ORDER BY dict_id, id"
        ).fetchall()
        meta = dict(conn.execute("SELECT key, value FROM meta").fetchall())
    finally:
        conn.close()

    assert dictionaries == [("alpha", 2, 100), ("beta", 1, 100)]
    assert len(entries) == 3
    assert entries[0][1] == "implicit"
    assert all(row[2] for row in entries)
    assert meta["schema_version"] == "1"

    inspect_data = json.loads(
        (settings.corpus_path.parent / "inspect_report.json").read_text(
            encoding="utf-8"
        )
    )
    assert inspect_data["ok"] is True


def test_corpus_records_duplicate_word_norms(tmp_path: Path):
    settings = _settings(tmp_path)
    _write_dict(
        settings.dictionaries_root,
        "alpha",
        [("alpha", "<p>1</p>"), ("Alpha", "<p>2</p>")],
    )

    report = build_corpus(settings, adapters=[FakeAdapter()])

    assert report.dictionaries[0].entry_count == 2
    assert report.dictionaries[0].duplicate_word_norms == 1
    conn = open_readonly(settings.corpus_path)
    try:
        assert conn.execute("SELECT count(*) FROM entries").fetchone()[0] == 2
    finally:
        conn.close()


def test_corpus_replace_falls_back_when_direct_replace_fails(
    tmp_path: Path, monkeypatch
):
    settings = _settings(tmp_path)
    _write_dict(settings.dictionaries_root, "alpha", [("implicit", "<p>A</p>")])
    real_replace = store_module.os.replace
    calls = {"count": 0}

    def flaky_replace(source, destination):
        calls["count"] += 1
        if calls["count"] == 1:
            raise PermissionError("simulated Windows lock")
        return real_replace(source, destination)

    monkeypatch.setattr(store_module.os, "replace", flaky_replace)

    report = build_corpus(settings, adapters=[FakeAdapter()])

    assert report.dictionaries[0].entry_count == 1
    assert settings.corpus_path.exists()
    assert not settings.corpus_path.with_name(
        settings.corpus_path.name + ".old"
    ).exists()


def test_corpus_build_rejects_dict_id_selection(tmp_path: Path):
    settings = _settings(tmp_path)
    _write_dict(settings.dictionaries_root, "alpha", [("implicit", "<p>A</p>")])

    with pytest.raises(CorpusError):
        build_corpus(settings, dict_ids=["alpha"], adapters=[FakeAdapter()])
    assert not settings.corpus_path.exists()


def test_corpus_inspect_failure_blocks_build(tmp_path: Path):
    settings = _settings(tmp_path)
    _write_dict(settings.dictionaries_root, "alpha", [("implicit", "<p>A</p>")])

    inspection = inspect_corpus(settings, adapters=[FailingAdapter()])
    assert inspection.ok is False
    assert "unsupported" in inspection.warnings[0]
    with pytest.raises(CorpusError):
        build_corpus(settings, adapters=[FailingAdapter()])
    assert not settings.corpus_path.exists()


def test_registry_rejects_multiple_primary_files(tmp_path: Path):
    root = tmp_path / "dictionaries"
    folder = root / "alpha"
    folder.mkdir(parents=True)
    (folder / "one.fake").write_text("word\t<p>x</p>\n", encoding="utf-8")
    (folder / "two.fake").write_text("word\t<p>y</p>\n", encoding="utf-8")

    with pytest.raises(CorpusError):
        scan_dictionary_root(root, [FakeAdapter()])


def test_eudic_word_and_example_parsing():
    entry = (
        '<p class="eudic_tiku_wordrepeat">* implicit在历年英语考试中共出现了 '
        "<hl>3</hl> 次</p>"
        '<div class="lj_item" media_title="2020 年 12 月英语六级、阅读">'
        '<p class="line">An <hl>implicit</hl> warning.</p>'
        '<p class="exp">一个隐含的警告。</p></div>'
    )

    assert _extract_word(entry) == "implicit"
    examples = parse_html_examples(entry)
    assert examples == [
        {
            "src": "2020 年 12 月英语六级、阅读",
            "en": "An implicit warning.",
            "zh": "一个隐含的警告。",
        }
    ]


def test_normalize_word_collapses_whitespace_and_case():
    assert normalize_word("  Implicit  ") == "implicit"
