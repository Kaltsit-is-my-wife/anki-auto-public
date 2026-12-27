from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from anki_auto.config import Settings
from anki_auto.corpus.models import entry_hash, normalize_word
from anki_auto.corpus.store import create_schema
from anki_auto.dedup import load_master
from anki_auto.llm_client import MockLLMClient
from anki_auto.models import AcceptedFile, CandidatesFile, DraftsFile
from anki_auto.notebook import add_words, list_entries, set_status
from anki_auto.review import load_review
from anki_auto.review_cli import run_interactive
from anki_auto.services.exports import merge_batch
from anki_auto.services.notebook_process import process_notebook
from anki_auto.services.words import import_words_csv

CET_HTML = (
    '<div class="lj_item" media_title="2020 年 12 月英语六级、阅读">'
    '<p class="line">Researchers found an <hl>implicit</hl> warning in the data.</p>'
    '<p class="exp">研究人员在数据中发现了一个隐含的警告。</p></div>'
    '<div class="lj_item" media_title="2017 年 12 月英语四级、阅读">'
    '<p class="line">A clear implicit signal emerged during the trial.</p>'
    '<p class="exp">试验期间出现了一个清晰的隐含信号。</p></div>'
)
COLLINS_HTML = "<p>implicit 1 [ADJ] 不言明的;含蓄的； 2 [ADJ] 内含的；</p>"


def _decision(*, needs_review: bool = False) -> dict:
    return {
        "word": "implicit",
        "recommendation": "create",
        "primary": {
            "example_id": "ex_0001",
            "meaning": "adj. 隐含的",
            "confidence": "high",
            "needs_review": needs_review,
            "reason": "test",
        },
        "supplement": {"action": "none"},
    }


def _settings(tmp_path: Path) -> Settings:
    home = tmp_path / "home"
    (home / "data" / "master").mkdir(parents=True)
    (home / "data" / "master" / "master.csv").write_text(
        "word,batch,type,meaning,front_en,translation,source_file\n",
        encoding="utf-8",
    )
    return Settings.for_home(home)


def _write_corpus(settings: Settings) -> None:
    settings.corpus_path.parent.mkdir(parents=True)
    conn = sqlite3.connect(settings.corpus_path)
    create_schema(conn)
    conn.execute(
        "INSERT INTO dictionaries(dict_id, display_name, format, priority, "
        "enabled, source_hash, entry_count, parser_version, built_at) "
        "VALUES(?,?,?,?,?,?,?,?,?)",
        ("cet", "CET", "eudic", 10, 1, "sha", 1, "test", "now"),
    )
    conn.execute(
        "INSERT INTO dictionaries(dict_id, display_name, format, priority, "
        "enabled, source_hash, entry_count, parser_version, built_at) "
        "VALUES(?,?,?,?,?,?,?,?,?)",
        ("collins", "Collins", "mdx", 20, 1, "sha", 1, "test", "now"),
    )
    conn.executemany(
        "INSERT INTO entries(dict_id, word, word_norm, entry_html, entry_hash) "
        "VALUES(?,?,?,?,?)",
        [
            (
                "cet",
                "implicit",
                normalize_word("implicit"),
                CET_HTML,
                entry_hash(CET_HTML),
            ),
            (
                "collins",
                "implicit",
                normalize_word("implicit"),
                COLLINS_HTML,
                entry_hash(COLLINS_HTML),
            ),
        ],
    )
    conn.commit()
    conn.close()


def _write_master_implicit(settings: Settings) -> None:
    settings.master_path.write_text(
        "word,batch,type,meaning,front_en,translation,source_file\n"
        "implicit,2026-01-01,primary,adj. 旧义,old implicit front,旧译文,old.csv\n",
        encoding="utf-8",
    )


def test_process_notebook_creates_card_and_marks_processed(tmp_path: Path):
    settings = _settings(tmp_path)
    _write_corpus(settings)
    add_words(settings, ["implicit"])
    client = MockLLMClient({"implicit": _decision()})

    result = process_notebook(settings, client=client)

    assert result.status == "completed"
    assert result.exit_code == 0
    assert result.processed == 1
    assert result.review_pending == 0
    assert result.output
    assert Path(result.output).exists()
    entries = list_entries(settings)
    assert entries[0].status == "processed"
    assert entries[0].batch == result.batch


def test_import_words_csv_runs_only_the_csv_words(tmp_path: Path):
    settings = _settings(tmp_path)
    _write_corpus(settings)
    csv_path = tmp_path / "待导出DE_2026-12-05_纯单词.csv"
    csv_path.write_text("#,单词\n1,implicit\n", encoding="utf-8")

    result = import_words_csv(
        settings,
        csv_path,
        batch="2026-12-05",
        client=MockLLMClient({"implicit": _decision()}),
    )

    assert result.batch == "2026-12-05"
    assert result.words == ["implicit"]
    assert result.added == ["implicit"]
    assert result.process.processed == 1
    assert result.process.status == "completed"
    assert Path(result.input_path).exists()
    assert list_entries(settings)[0].status == "processed"


def test_process_notebook_only_words_leaves_other_pending(tmp_path: Path):
    settings = _settings(tmp_path)
    _write_corpus(settings)
    add_words(settings, ["implicit", "ghost"])

    result = process_notebook(
        settings,
        only_words=["implicit"],
        client=MockLLMClient({"implicit": _decision()}),
    )

    assert result.processed == 1
    statuses = {entry.word: entry.status for entry in list_entries(settings)}
    assert statuses == {"implicit": "processed", "ghost": "pending"}


def test_process_notebook_skips_old_word_by_default(tmp_path: Path):
    settings = _settings(tmp_path)
    _write_corpus(settings)
    _write_master_implicit(settings)
    add_words(settings, ["implicit"])
    client = MockLLMClient({})

    result = process_notebook(settings, client=client)

    assert result.status == "completed"
    assert result.skipped == 1
    assert client.calls == []
    assert list_entries(settings)[0].status == "skipped"


def test_process_notebook_force_reprocesses_old_word(tmp_path: Path):
    settings = _settings(tmp_path)
    _write_corpus(settings)
    _write_master_implicit(settings)
    add_words(settings, ["implicit"])
    set_status(settings, "implicit", "pending")

    result = process_notebook(
        settings, force=True, client=MockLLMClient({"implicit": _decision()})
    )

    assert result.status == "completed"
    assert result.processed == 1
    assert list_entries(settings)[0].status == "processed"


def test_process_notebook_review_pending_and_resume(tmp_path: Path):
    settings = _settings(tmp_path)
    _write_corpus(settings)
    add_words(settings, ["implicit"])
    client = MockLLMClient({"implicit": _decision(needs_review=True)})

    result = process_notebook(settings, client=client)

    assert result.status == "review_pending"
    assert result.exit_code == 3
    assert result.review_pending == 1
    assert result.output == ""
    entry = list_entries(settings)[0]
    assert entry.status == "review_pending"
    assert entry.batch == result.batch

    runs = settings.runs_dir(result.batch)
    drafts = DraftsFile.model_validate_json(
        (runs / "drafts.json").read_text(encoding="utf-8")
    )
    candidates = CandidatesFile.model_validate_json(
        (runs / "candidates.json").read_text(encoding="utf-8")
    )
    accepted = AcceptedFile.model_validate_json(
        settings.accepted_path(result.batch).read_text(encoding="utf-8")
    )
    review = load_review(runs / "review.json")
    assert (
        run_interactive(
            result.batch,
            review,
            drafts,
            candidates,
            accepted,
            settings,
            input_func=lambda _prompt: "a",
        )
        == 0
    )

    resumed = process_notebook(settings, batch=result.batch, resume=True)

    assert resumed.status == "completed"
    assert resumed.exit_code == 0
    assert resumed.processed == 1
    assert Path(resumed.output).exists()
    assert list_entries(settings)[0].status == "processed"


def test_process_notebook_retry_failed_only(tmp_path: Path):
    settings = _settings(tmp_path)
    _write_corpus(settings)
    add_words(settings, ["implicit"])
    set_status(settings, "implicit", "failed", note="network")

    result = process_notebook(
        settings,
        retry_failed=True,
        client=MockLLMClient({"implicit": _decision()}),
    )

    assert result.status == "completed"
    assert result.processed == 1
    assert list_entries(settings)[0].status == "processed"


def test_force_same_front_records_replacement_and_merges(tmp_path: Path):
    settings = _settings(tmp_path)
    _write_corpus(settings)
    settings.master_path.write_text(
        "word,batch,type,meaning,front_en,translation,source_file\n"
        "implicit,2026-01-01,常规,旧义,Researchers found an implicit warning in the data.,旧译文,old.csv\n",
        encoding="utf-8",
    )
    add_words(settings, ["implicit"])
    batch = "2026-12-17-replace"

    result = process_notebook(
        settings,
        batch=batch,
        force=True,
        client=MockLLMClient({"implicit": _decision()}),
    )

    plan = json.loads((settings.runs_dir(batch) / "plan.json").read_text(encoding="utf-8"))
    report = json.loads((settings.runs_dir(batch) / "report.json").read_text(encoding="utf-8"))
    assert result.status == "completed"
    assert len(plan["replacements"]) == 1
    assert plan["replacements"][0]["old_batch"] == "2026-01-01"
    assert any("同词替换正面" in warning for warning in report["validation"]["warnings"])

    merged = merge_batch(settings, batch)
    assert merged["replacement_rows_removed"] == 1
    records = load_master(settings.master_path)
    assert [(record.word, record.batch) for record in records] == [
        ("implicit", batch)
    ]


def test_process_notebook_missing_word_marks_failed(tmp_path: Path):
    settings = _settings(tmp_path)
    _write_corpus(settings)
    add_words(settings, ["missing"])

    result = process_notebook(settings, client=MockLLMClient({}))

    assert result.status == "failed"
    assert result.exit_code == 1
    assert result.failed == 1
    assert list_entries(settings)[0].status == "failed"
