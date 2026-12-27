from __future__ import annotations

from pathlib import Path

from anki_auto.config import (
    PACKAGE_PROMPTS,
    PROJECT_ROOT,
    Settings,
    is_source_checkout,
    resolve_home,
    user_data_dir,
)


def test_resolve_home_accepts_explicit_path(tmp_path: Path):
    assert resolve_home(tmp_path) == tmp_path.resolve()


def test_source_checkout_is_detected(monkeypatch):
    monkeypatch.delenv("ANKI_AUTO_HOME", raising=False)
    assert is_source_checkout() is True
    assert resolve_home() == PROJECT_ROOT


def test_user_data_dir_is_absolute():
    path = user_data_dir()
    assert path.is_absolute()
    assert "anki-auto" in path.parts


def test_settings_for_home_rebases_user_data_but_keeps_package_prompts(tmp_path: Path):
    home = tmp_path / "home"
    settings = Settings.for_home(home)

    assert settings.home == home.resolve()
    assert settings.master_path == home.resolve() / "data" / "master" / "master.csv"
    assert settings.runs_root == home.resolve() / "runs"
    assert settings.out_root == home.resolve() / "out"
    assert settings.prompts_root == PACKAGE_PROMPTS
    assert (settings.prompts_root / "card_decision_v1.md").exists()
    assert (settings.prompts_root / "card_decision_v2.md").exists()
    assert (settings.prompts_root / "card_decision_v3.md").exists()
    assert (settings.prompts_root / "supplement_repair_v1.md").exists()
    assert settings.dictionaries_root == home.resolve() / "dictionaries"
    assert settings.corpus_path == home.resolve() / "corpus" / "corpus.sqlite"
    assert settings.notebook_path == home.resolve() / "notebook" / "notebook.json"
