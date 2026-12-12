from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from time import monotonic, sleep

import pytest

from anki_auto.cli import cmd_auto
from anki_auto.config import Settings
from anki_auto.llm_client import LLMResponseError, MockLLMClient
from anki_auto.master import merge_delta
from anki_auto.models import (
    AcceptedFile,
    CandidatesFile,
    DraftsFile,
    LLMUsage,
    MasterDelta,
    MasterRecord,
)
from anki_auto.review import load_review, pending_items
from anki_auto.review_cli import run_interactive
from anki_auto.run_view import format_token_usage

BATCH = "2026-01-01"


def _write_csv(path: Path, header: list[str], rows: list[list[str]]) -> Path:
    with open(path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)
    return path


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        project_root=tmp_path,
        master_path=tmp_path / "master.csv",
        deferred_path=tmp_path / "deferred.json",
        raw_root=tmp_path / "raw",
        accepted_root=tmp_path / "accepted",
        runs_root=tmp_path / "runs",
        out_root=tmp_path / "out",
    )


def _inputs(tmp_path: Path) -> tuple[Path, Path]:
    words = ("alpha", "beta")
    cet = _write_csv(
        tmp_path / f"cet_{BATCH}.csv",
        ["#", "单词", "释义"],
        [
            [
                str(index),
                word,
                f'media_title="2020年考研英语一、阅读"> This {word} sentence is long enough. {word}例句。',
            ]
            for index, word in enumerate(words, start=1)
        ],
    )
    collins = _write_csv(
        tmp_path / f"collins_{BATCH}.csv",
        ["#", "单词", "释义"],
        [
            [str(index), word, f"{word} ★★★ 1 [N-COUNT] {word}释义；A test."]
            for index, word in enumerate(words, start=1)
        ],
    )
    return cet, collins


def _safe_inputs(tmp_path: Path) -> tuple[Path, Path]:
    words = ("alpha", "beta")
    cet = _write_csv(
        tmp_path / f"safe_cet_{BATCH}.csv",
        ["#", "单词", "释义"],
        [
            [
                str(index),
                word,
                f'media_title="2020年考研英语一、阅读"> {word.title()} appears in this sentence today. {word}例句。',
            ]
            for index, word in enumerate(words, start=1)
        ],
    )
    collins = _write_csv(
        tmp_path / f"safe_collins_{BATCH}.csv",
        ["#", "单词", "释义"],
        [
            [str(index), word, f"{word} ★★★ 1 [N-COUNT] {word}释义；A test."]
            for index, word in enumerate(words, start=1)
        ],
    )
    return cet, collins


def _args(cet: Path, collins: Path, *, batch: str | None = BATCH) -> argparse.Namespace:
    # P1a regression tests: explicitly bypass the P1b review gate.
    return argparse.Namespace(
        cet=str(cet),
        collins=str(collins),
        batch=batch,
        merge=True,
        no_merge=False,
        no_review=True,
        resume=False,
    )


def _create_response(payload: dict) -> dict:
    example_id = payload["candidates"][0]["example_id"]
    return {
        "word": payload["word"],
        "recommendation": "create",
        "primary": {
            "example_id": example_id,
            "meaning": "n. 测试义",
            "uncommon_sense": False,
            "confidence": "high",
            "needs_review": False,
            "reason": "test",
        },
        "supplement": {
            "action": "none",
            "example_id": None,
            "meaning": None,
            "reason": "",
        },
    }


def _master_rows(settings: Settings) -> list[dict[str, str]]:
    with open(settings.master_path, encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def test_auto_end_to_end(tmp_path: Path):
    cet, collins = _inputs(tmp_path)
    settings = _settings(tmp_path)

    code = cmd_auto(_args(cet, collins), settings, client=MockLLMClient(_create_response))

    assert code == 0
    out_path = settings.out_dir(BATCH) / f"Anki真题词汇卡_{BATCH}_例句版.txt"
    assert out_path.exists()
    lines = out_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 4  # header + two cards

    accepted = json.loads(settings.accepted_path(BATCH).read_text(encoding="utf-8"))
    assert len(accepted["cards"]) == 2

    rows = [row for row in _master_rows(settings) if row["batch"] == BATCH]
    assert len(rows) == 2

    summary = json.loads(
        (settings.runs_dir(BATCH) / "run_summary.json").read_text(encoding="utf-8")
    )
    assert summary["cards"] == 2
    assert summary["master_merged"] is True
    assert summary["master_records_for_batch"] == 2
    assert summary["api_calls"] == 2
    assert summary["cache_hits"] == 0
    assert summary["cached_tokens"]["total_tokens"] == 0

    report = json.loads(
        (settings.runs_dir(BATCH) / "report.json").read_text(encoding="utf-8")
    )
    assert report["provenance"]["authored_by"] == {"llm": 2}
    assert report["provenance"]["review_status"] == {"auto-accepted": 2}


def test_merge_delta_is_idempotent(tmp_path: Path):
    master = tmp_path / "master.csv"
    delta = MasterDelta(
        batch=BATCH,
        records=[
            MasterRecord(
                word="alpha",
                batch=BATCH,
                type="常规",
                meaning="n. 测试义",
                front_en="A sentence.",
                translation="句子。",
                source_file="cet.csv",
            )
        ],
    )

    assert merge_delta(master, delta) == 1
    assert merge_delta(master, delta) == 1

    with open(master, encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 1


def test_auto_does_not_merge_by_default(tmp_path: Path):
    cet, collins = _inputs(tmp_path)
    settings = _settings(tmp_path)
    args = _args(cet, collins)
    args.merge = False

    assert cmd_auto(args, settings, client=MockLLMClient(_create_response)) == 0

    accepted = json.loads(settings.accepted_path(BATCH).read_text(encoding="utf-8"))
    assert len(accepted["cards"]) == 2
    assert not settings.master_path.exists()


def test_auto_partial_llm_failure_keeps_partial_outputs(tmp_path: Path):
    cet, collins = _inputs(tmp_path)
    settings = _settings(tmp_path)

    def responder(payload: dict) -> dict:
        if payload["word"] == "beta":
            raise LLMResponseError("simulated failure")
        return _create_response(payload)

    code = cmd_auto(_args(cet, collins), settings, client=MockLLMClient(responder))

    assert code == 2
    accepted = json.loads(settings.accepted_path(BATCH).read_text(encoding="utf-8"))
    assert [card["word"] for card in accepted["cards"]] == ["alpha"]
    rows = [row for row in _master_rows(settings) if row["batch"] == BATCH]
    assert [row["word"] for row in rows] == ["alpha"]

    summary = json.loads(
        (settings.runs_dir(BATCH) / "run_summary.json").read_text(encoding="utf-8")
    )
    assert len(summary["llm_failures"]) == 1


def test_auto_zero_card_batch_is_valid(tmp_path: Path):
    cet, collins = _inputs(tmp_path)
    settings = _settings(tmp_path)
    merge_delta(
        settings.master_path,
        MasterDelta(
            batch="2025-12-01",
            records=[
                MasterRecord(word="alpha", batch="2025-12-01", type="常规"),
                MasterRecord(word="beta", batch="2025-12-01", type="常规"),
            ],
        ),
    )

    code = cmd_auto(_args(cet, collins), settings, client=MockLLMClient({}))

    assert code == 0
    out_path = settings.out_dir(BATCH) / f"Anki真题词汇卡_{BATCH}_例句版.txt"
    assert out_path.read_text(encoding="utf-8").splitlines() == [
        "#separator:tab",
        "#html:true",
    ]
    accepted = json.loads(settings.accepted_path(BATCH).read_text(encoding="utf-8"))
    assert accepted["cards"] == []
    # The no-op merge must not delete the previous batch's rows.
    assert len(_master_rows(settings)) == 2


def test_auto_reports_fresh_and_cached_tokens(tmp_path: Path):
    cet, collins = _inputs(tmp_path)
    settings = _settings(tmp_path)
    usage = LLMUsage(prompt_tokens=100, completion_tokens=50, total_tokens=150)
    client = MockLLMClient(_create_response, usage=usage)
    args = _args(cet, collins)
    args.no_merge = True

    assert cmd_auto(args, settings, client=client) == 0
    summary_path = settings.runs_dir(BATCH) / "run_summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    assert summary["tokens"]["total_tokens"] == 300
    assert summary["cached_tokens"]["total_tokens"] == 0
    assert summary["api_calls"] == 2
    assert summary["cache_hits"] == 0
    assert "本次 API tokens：300" in format_token_usage(summary)

    # A second run must reuse the cache and show cached tokens without API cost.
    assert cmd_auto(args, settings, client=client) == 0
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    assert summary["tokens"]["total_tokens"] == 0
    assert summary["cached_tokens"]["total_tokens"] == 300
    assert summary["api_calls"] == 0
    assert summary["cache_hits"] == 2
    text = format_token_usage(summary)
    assert "本次 API tokens：0" in text
    assert "缓存命中 2" in text
    assert "300" in text
    assert "本次未调用外部 API" in text


def test_auto_ignores_originals_and_backs_up_accepted(tmp_path: Path):
    cet, collins = _inputs(tmp_path)
    settings = _settings(tmp_path)
    raw_batch = settings.raw_dir(BATCH)
    raw_batch.mkdir(parents=True)
    original_cet = raw_batch / "original_cet.csv"
    original_collins = raw_batch / "original_collins.csv"
    original_cet.write_bytes(cet.read_bytes())
    original_collins.write_bytes(collins.read_bytes())

    accepted_path = settings.accepted_path(BATCH)
    accepted_path.parent.mkdir(parents=True)
    accepted_path.write_text('{"batch": "2026-01-01", "cards": []}', encoding="utf-8")

    code = cmd_auto(
        _args(original_cet, original_collins),
        settings,
        client=MockLLMClient(_create_response),
    )

    assert code == 0
    input_files = sorted(
        path.name for path in (raw_batch / "input").glob("*.csv")
    )
    assert input_files == [f"{BATCH}_四六级.csv", f"{BATCH}_科林斯.csv"]
    backups = list(settings.runs_dir(BATCH).glob("accepted_before_auto_*.json"))
    assert len(backups) == 1


def test_auto_json_output_is_machine_readable(tmp_path: Path, capsys):
    cet, collins = _inputs(tmp_path)
    settings = _settings(tmp_path)
    args = _args(cet, collins)
    args.json = True
    args.jsonl = False

    assert cmd_auto(args, settings, client=MockLLMClient(_create_response)) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["status"] == "completed"
    assert data["exit_code"] == 0
    assert data["cards"] == 2
    assert data["tokens"]["total_tokens"] == 0


def test_auto_jsonl_emits_progress_events(tmp_path: Path, capsys):
    cet, collins = _inputs(tmp_path)
    settings = _settings(tmp_path)
    args = _args(cet, collins)
    args.json = False
    args.jsonl = True

    assert cmd_auto(args, settings, client=MockLLMClient(_create_response)) == 0
    lines = [line for line in capsys.readouterr().out.splitlines() if line.strip()]
    events = [json.loads(line) for line in lines]
    assert events
    assert events[-1]["event"] == "result"
    assert events[-1]["data"]["status"] == "completed"
    assert any(event["event"] == "stage_start" for event in events)
    assert any(event["event"] == "stage_end" for event in events)


def test_auto_rejects_mismatched_batch_dates(tmp_path: Path):
    cet, collins = _inputs(tmp_path)
    other = tmp_path / "collins_2026-01-02.csv"
    collins.rename(other)
    settings = _settings(tmp_path)

    code = cmd_auto(
        _args(cet, other, batch=None), settings, client=MockLLMClient(_create_response)
    )
    assert code == 1


def _review_alpha_response(payload: dict) -> dict:
    response = _create_response(payload)
    if payload["word"] == "alpha":
        response["primary"]["needs_review"] = True
        response["primary"]["reason"] = "review alpha"
    return response


def test_auto_pauses_for_review_and_resume_completes(tmp_path: Path):
    cet, collins = _safe_inputs(tmp_path)
    settings = _settings(tmp_path)
    args = argparse.Namespace(
        cet=str(cet),
        collins=str(collins),
        batch=BATCH,
        merge=True,
        no_merge=False,
        no_review=False,
        resume=False,
    )

    assert cmd_auto(args, settings, client=MockLLMClient(_review_alpha_response)) == 3

    review_path = settings.runs_dir(BATCH) / "review.json"
    review = load_review(review_path)
    assert [item.word for item in pending_items(review)] == ["alpha"]
    assert (
        not (settings.out_dir(BATCH) / f"Anki真题词汇卡_{BATCH}_例句版.txt").exists()
    )
    assert not settings.master_path.exists()
    pending_summary = json.loads(
        (settings.runs_dir(BATCH) / "run_summary.json").read_text(encoding="utf-8")
    )
    assert pending_summary["status"] == "review_pending"
    assert pending_summary["review_pending"] == 1

    drafts = DraftsFile.model_validate_json(
        (settings.runs_dir(BATCH) / "drafts.json").read_text(encoding="utf-8")
    )
    candidates = CandidatesFile.model_validate_json(
        (settings.runs_dir(BATCH) / "candidates.json").read_text(encoding="utf-8")
    )
    accepted_file = AcceptedFile.model_validate_json(
        settings.accepted_path(BATCH).read_text(encoding="utf-8")
    )
    assert run_interactive(
        BATCH,
        review,
        drafts,
        candidates,
        accepted_file,
        settings,
        input_func=lambda _prompt: "a",
    ) == 0

    resume_args = argparse.Namespace(
        cet=None,
        collins=None,
        batch=BATCH,
        merge=True,
        no_merge=False,
        no_review=False,
        resume=True,
    )
    assert cmd_auto(resume_args, settings) == 0

    out_path = settings.out_dir(BATCH) / f"Anki真题词汇卡_{BATCH}_例句版.txt"
    assert out_path.exists()
    rows = [row for row in _master_rows(settings) if row["batch"] == BATCH]
    assert sorted(row["word"] for row in rows) == ["alpha", "beta"]

    saved = json.loads(settings.accepted_path(BATCH).read_text(encoding="utf-8"))
    statuses = {card["word"]: card["review_status"] for card in saved["cards"]}
    assert statuses == {"alpha": "approved", "beta": "auto-accepted"}

    summary = json.loads(
        (settings.runs_dir(BATCH) / "run_summary.json").read_text(encoding="utf-8")
    )
    assert summary["status"] == "completed"
    assert summary["review_pending"] == 0
    assert summary["review_decided"] == 1

    # A completed resume is safe to run again: the current batch's master rows
    # must not be treated as cross-batch duplicates, and merge stays idempotent.
    assert cmd_auto(resume_args, settings) == 0
    rows_after = [row for row in _master_rows(settings) if row["batch"] == BATCH]
    assert sorted(row["word"] for row in rows_after) == ["alpha", "beta"]


def test_desktop_review_and_export(tmp_path: Path, monkeypatch):
    ttk = pytest.importorskip("tkinter.ttk")
    from anki_auto import gui as desktop
    from anki_auto.services.weekly import run_weekly

    try:
        root = desktop.tk.Tk()
    except desktop.tk.TclError as exc:
        pytest.skip(f"Tk desktop unavailable: {exc}")

    def run_with_mock(request, settings, *, progress):
        return run_weekly(
            request, settings, client=MockLLMClient(_review_alpha_response), progress=progress
        )

    def wait_for_result(app):
        deadline = monotonic() + 8
        while app.running and monotonic() < deadline:
            root.update()
            sleep(0.01)
        assert not app.running

    def click(window, text):
        widgets = window.winfo_children()
        while widgets:
            widget = widgets.pop()
            if isinstance(widget, ttk.Button) and widget.cget("text") == text:
                widget.invoke()
                return
            widgets.extend(widget.winfo_children())
        pytest.fail(f"Missing button: {text}")

    def visit_review(app, *, approve):
        errors = []

        def interact():
            window = next(
                child for child in root.winfo_children() if isinstance(child, desktop.tk.Toplevel)
            )
            try:
                if approve:
                    click(window, "批准 (a)")
                click(window, "关闭")
            except BaseException as exc:  # noqa: BLE001 - re-raise below after exiting the modal
                errors.append(exc)
                window.destroy()

        root.after_idle(interact)
        app.review_button.invoke()
        if errors:
            raise errors[0]

    try:
        monkeypatch.setattr(desktop, "run_weekly", run_with_mock)
        cet, collins = _safe_inputs(tmp_path)
        settings = _settings(tmp_path)
        app = desktop.App(root, settings)
        app.cet_var.set(str(cet))
        app.collins_var.set(str(collins))
        app.batch_var.set(BATCH)
        app.start_button.invoke()
        wait_for_result(app)

        output = settings.out_dir(BATCH) / f"Anki真题词汇卡_{BATCH}_例句版.txt"
        assert not output.exists()
        assert app.review_button.instate(["!disabled"])
        assert app.continue_button.instate(["disabled"])
        assert app.open_output_button.instate(["disabled"])
        visit_review(app, approve=False)
        assert app.review_count == 1

        # Reopen the saved batch in a fresh session without selecting the inputs again.
        root.destroy()
        root = desktop.tk.Tk()
        app = desktop.App(root, settings)
        app.batch_var.set(BATCH)
        app.continue_button.invoke()
        wait_for_result(app)
        visit_review(app, approve=True)
        assert app.review_count == 0
        assert app.continue_button.instate(["!disabled"])
        assert app.open_output_button.instate(["disabled"])

        app.continue_button.invoke()
        wait_for_result(app)
        assert app.open_output_button.instate(["!disabled"])
        assert app.output_path == output
        header_format, header_html, *rows = output.read_text(encoding="utf-8").splitlines()
        assert (header_format, header_html) == ("#separator:tab", "#html:true")
        words = [row.split("\t", 1)[1].split(":", 1)[0] for row in rows]
        assert sorted(words) == ["alpha", "beta"]
        assert not settings.master_path.exists()
    finally:
        root.destroy()
