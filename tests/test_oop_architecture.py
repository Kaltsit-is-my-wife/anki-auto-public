"""Unit and integration tests for object-oriented domain, repository, and service classes."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from time import monotonic, sleep

import pytest

from anki_auto.api.models import WeeklyRequest
from anki_auto.card_builder import CardBuilder
from anki_auto.config import Settings
from anki_auto.corpus import CorpusService
from anki_auto.corpus.adapters.base import file_sha256
from anki_auto.corpus.models import RawEntry, SourceInfo, entry_hash, normalize_word
from anki_auto.deferred import DeferredQueueRepository
from anki_auto.llm_client import MockLLMClient
from anki_auto.models import (
    AcceptedFile,
    CandidateExample,
    CandidatesFile,
    DraftsFile,
    LLMDecision,
    LLMPrimary,
    ReviewDecision,
    ReviewFile,
    ReviewItem,
    WordCandidates,
    WordDraft,
)
from anki_auto.notebook import NotebookRepository
from anki_auto.review import ReviewGatePolicy, ReviewService
from anki_auto.services.exports import ExportService
from anki_auto.services.weekly import WeeklyPipelineService
from anki_auto.validators import BatchValidator

BATCH = "2026-12-12"


class _FakeCorpusAdapter:
    format = "fake"
    extensions = (".fake",)
    parser_version = "fake-oop-v1"

    def inspect(self, path: Path, *, dict_id: str, display_name: str) -> SourceInfo:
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


def _settings(tmp_path: Path) -> Settings:
    home = tmp_path / "home"
    (home / "data" / "master").mkdir(parents=True)
    (home / "data" / "master" / "master.csv").write_text(
        "word,batch,type,meaning,front_en,translation,source_file\n",
        encoding="utf-8",
    )
    return Settings.for_home(home)


def test_card_builder_and_batch_validator(tmp_path: Path):
    builder = CardBuilder(max_chars=120)
    card = builder.build_card(
        card_id=f"{BATCH}:metric:primary",
        card_type="primary",
        word="metric",
        english='A clear "metric" helps teams track quality.',
        translation='清晰的"指标"帮助团队跟踪质量。',
        meaning="n. 指标；标准。",
    )
    assert card is not None
    assert "<span style='color:blue'><b>metric</b></span>" in card.front
    assert "“<span style='color:blue'><b>metric</b></span>”" in card.front
    assert "“指标”" in card.back

    fallback = builder.build_fallback(
        card_id=f"{BATCH}:robust:fallback",
        word="robust",
        meaning="adj. 稳健的",
    )
    assert fallback.type == "fallback"

    out_path = tmp_path / "cards.txt"
    builder.write(out_path, [card, fallback])

    validator = BatchValidator(max_chars=120)
    result = validator.validate_file(out_path)
    assert result.ok
    assert result.stats["cards"] == 2
    assert result.stats["fallbacks"] == 1


def test_deferred_queue_repository_lifecycle(tmp_path: Path):
    repo = DeferredQueueRepository(tmp_path / "deferred.json")
    queue = repo.load()
    assert queue.words == []

    repo.upsert(queue, word="metric", batch=BATCH, reason="no_clean_example")
    assert repo.is_open(queue, "metric")
    assert repo.open_words(queue) == {"metric"}
    repo.save(queue)

    reloaded = repo.load()
    assert repo.resolve(reloaded, word="metric", batch="2026-12-19", card_id="2026-12-19:metric:primary")
    assert not repo.is_open(reloaded, "metric")

    repo.upsert(reloaded, word="robust", batch=BATCH, reason="no_clean_example")
    assert repo.close(reloaded, word="robust", batch="2026-12-19", note="skip")
    assert repo.open_words(reloaded) == set()


def test_notebook_repository_crud_and_stats(tmp_path: Path):
    settings = _settings(tmp_path)
    repo = NotebookRepository(settings)

    added, existing = repo.add(["metric", "robust", "metric"])
    assert added == ["metric", "robust"]
    assert existing == ["metric"]
    assert repo.stats()["pending"] == 2

    updated = repo.set_status("metric", "processed", batch=BATCH, note="done")
    assert updated is not None and updated.status == "processed"
    assert repo.stats()["processed"] == 1
    assert len(repo.list_entries("pending")) == 1

    removed = repo.remove(["robust"])
    assert removed == ["robust"]
    assert repo.stats()["total"] == 1


def test_review_gate_policy_and_review_service(tmp_path: Path):
    settings = _settings(tmp_path)
    policy = ReviewGatePolicy()

    candidate = CandidateExample(
        example_id="ex_0001",
        source="2020年六级",
        priority=1,
        year=2020,
        en="A reliable metric tracks progress.",
        zh="可靠的指标跟踪进展。",
        ordinal=1,
        flags=[],
    )
    clean_draft = WordDraft(
        word="metric",
        decision=LLMDecision(
            word="metric",
            recommendation="create",
            primary=LLMPrimary(
                example_id="ex_0001",
                meaning="n. 指标",
                confidence="high",
                needs_review=False,
            ),
        ),
    )
    item = WordCandidates(word="metric", candidates=[candidate])
    assert policy.evaluate(clean_draft, item) == []
    assert not policy.needs_review(clean_draft, item)

    risky_draft = clean_draft.model_copy(deep=True)
    risky_draft.decision.primary.confidence = "low"
    assert "confidence_low" in policy.evaluate(risky_draft, item)
    assert policy.needs_review(risky_draft, item)

    service = ReviewService(settings)
    drafts = DraftsFile(batch=BATCH, prompt_version="v2", model="mock", words=[risky_draft])
    candidates_file = CandidatesFile(batch=BATCH, words=[item])
    accepted = AcceptedFile(batch=BATCH, cards=[])
    review_item = ReviewItem(
        word="metric",
        reasons=["confidence_low"],
        draft=risky_draft.decision,
        candidates=[candidate],
    )
    review = ReviewFile(batch=BATCH, prompt_version="v2", model="mock", items=[review_item])
    queue = service.deferred_repo.load()

    cards, _warnings = service.decide_and_save(
        batch=BATCH,
        item=review_item,
        review=review,
        drafts=drafts,
        candidates=candidates_file,
        accepted=accepted,
        queue=queue,
        decision=ReviewDecision(action="approve"),
    )
    assert len(cards) == 1
    assert service.pending_items(review) == []
    assert service.load_review(BATCH).items[0].status == "done"
    assert settings.accepted_path(BATCH).exists()


def test_weekly_pipeline_export_service_and_gui_injection(tmp_path: Path):
    settings = _settings(tmp_path)
    cet = tmp_path / f"cet_{BATCH}.csv"
    collins = tmp_path / f"collins_{BATCH}.csv"
    cet.write_text(
        '#,单词,释义\n1,metric,"media_title=""2020年六级""> A reliable metric helps teams. 可靠的指标帮助团队。"\n',
        encoding="utf-8",
    )
    collins.write_text(
        '#,单词,释义\n1,metric,"metric ★★★ 1 [N-COUNT] 指标"\n',
        encoding="utf-8",
    )

    mock_client = MockLLMClient(
        {
            "metric": {
                "word": "metric",
                "recommendation": "create",
                "primary": {
                    "example_id": "ex_0001",
                    "meaning": "n. 指标",
                    "confidence": "high",
                    "needs_review": False,
                    "reason": "清晰匹配",
                },
                "supplement": {"action": "none"},
            }
        }
    )
    export_service = ExportService(settings)
    pipeline = WeeklyPipelineService(
        settings, client=mock_client, export_service=export_service
    )

    result = pipeline.run(
        WeeklyRequest(cet=str(cet), collins=str(collins), batch=BATCH, no_review=True)
    )
    assert result.status == "completed"
    assert result.cards == 1

    exports_before = export_service.list_exports()
    assert exports_before[0]["status"] == "exported"

    dry = export_service.merge(BATCH, dry_run=True)
    assert dry["master_total_after"] == 1
    merged = export_service.merge(BATCH)
    assert merged["master_records_for_batch"] == 1
    assert export_service.list_exports()[0]["status"] == "merged"

    # Verify dependency injection into desktop App without monkeypatching.
    from anki_auto.gui import App

    try:
        root = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"Tk desktop unavailable: {exc}")

    try:
        root.withdraw()
        app = App(root, settings, pipeline=pipeline)
        app.cet_var.set(str(cet))
        app.collins_var.set(str(collins))
        app.batch_var.set(BATCH)
        app.start_button.invoke()
        deadline = monotonic() + 8.0
        while app.running and monotonic() < deadline:
            root.update()
            sleep(0.01)
        assert not app.running
        assert app.output_path is not None and app.output_path.exists()
    finally:
        root.destroy()


def test_corpus_service_with_custom_adapter(tmp_path: Path):
    settings = _settings(tmp_path)
    cet_dir = settings.dictionaries_root / "cet"
    cet_dir.mkdir(parents=True)
    (cet_dir / "sample.fake").write_text(
        'metric\t<div class="lj_item" media_title="2020年六级">'
        '<p class="line">A reliable <hl>metric</hl> tracks quality.</p>'
        '<p class="exp">可靠的指标跟踪质量。</p></div>\n',
        encoding="utf-8",
    )

    service = CorpusService(settings, adapters=[_FakeCorpusAdapter()])
    insp = service.inspect()
    assert insp.ok
    build = service.build()
    assert build.dictionaries[0].entry_count == 1

    lookup = service.lookup("metric")
    assert lookup.found
    assert len(lookup.cet_examples) == 1
