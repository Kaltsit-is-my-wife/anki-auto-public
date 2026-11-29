from __future__ import annotations

import argparse
import json
from pathlib import Path

from anki_auto.cli.commands.notebook import cmd_notebook
from anki_auto.config import Settings
from anki_auto.notebook import (
    add_words,
    list_entries,
    load_notebook,
    pending_entries,
    remove_words,
    set_status,
    stats,
)


def _settings(tmp_path: Path) -> Settings:
    home = tmp_path / "home"
    home.mkdir()
    return Settings.for_home(home)


def test_notebook_adds_deduplicates_and_keeps_original_word(tmp_path: Path):
    settings = _settings(tmp_path)

    added, existing = add_words(settings, ["Implicit", "metric", "implicit"])
    assert added == ["Implicit", "metric"]
    assert existing == ["Implicit"]
    entries = list_entries(settings)
    assert [entry.word for entry in entries] == ["Implicit", "metric"]
    assert all(entry.status == "pending" for entry in entries)
    assert settings.notebook_path.exists()


def test_notebook_list_status_and_stats(tmp_path: Path):
    settings = _settings(tmp_path)
    add_words(settings, ["implicit", "metric", "shallow"])
    set_status(settings, "metric", "processed", batch="2026-01-01-lookup")
    set_status(settings, "shallow", "failed", note="network")

    assert [entry.word for entry in pending_entries(settings)] == ["implicit"]
    assert [entry.word for entry in list_entries(settings, "processed")] == [
        "metric"
    ]
    data = stats(settings)
    assert data["total"] == 3
    assert data["pending"] == 1
    assert data["processed"] == 1
    assert data["failed"] == 1


def test_notebook_remove(tmp_path: Path):
    settings = _settings(tmp_path)
    add_words(settings, ["implicit", "metric"])

    removed = remove_words(settings, ["metric", "missing"])

    assert removed == ["metric"]
    assert [entry.word for entry in list_entries(settings)] == ["implicit"]


def test_notebook_missing_file_is_empty(tmp_path: Path):
    settings = _settings(tmp_path)
    notebook = load_notebook(settings.notebook_path)
    assert notebook.words == []
    assert stats(settings)["total"] == 0


def test_notebook_cli_json(tmp_path: Path, capsys):
    settings = _settings(tmp_path)
    assert (
        cmd_notebook(
            argparse.Namespace(
                notebook_action="add",
                words=["implicit", "metric"],
                json=True,
            ),
            settings,
        )
        == 0
    )
    add_data = json.loads(capsys.readouterr().out)
    assert add_data["added"] == ["implicit", "metric"]

    assert (
        cmd_notebook(
            argparse.Namespace(
                notebook_action="stats",
                json=True,
            ),
            settings,
        )
        == 0
    )
    stats_data = json.loads(capsys.readouterr().out)
    assert stats_data["total"] == 2
    assert stats_data["pending"] == 2

    assert (
        cmd_notebook(
            argparse.Namespace(
                notebook_action="list",
                status="pending",
                json=True,
            ),
            settings,
        )
        == 0
    )
    list_data = json.loads(capsys.readouterr().out)
    assert [entry["word"] for entry in list_data["words"]] == [
        "implicit",
        "metric",
    ]
