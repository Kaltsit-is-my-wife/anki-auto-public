from __future__ import annotations

import json
from pathlib import Path

from anki_auto.cli import build_parser, cmd_auto, main
from anki_auto.master import MASTER_FIELDS

BATCH = "2026-01-01"


def test_main_init_creates_home_and_master(tmp_path: Path, capsys):
    home = tmp_path / "home"
    assert main(["init", "--home", str(home)]) == 0
    assert (home / "data" / "master" / "master.csv").exists()
    assert (home / "runs").is_dir()
    assert (home / "out").is_dir()
    assert (home / "data" / "accepted").is_dir()
    assert "初始化完成" in capsys.readouterr().out


def test_main_doctor_reports_json(tmp_path: Path, capsys):
    home = tmp_path / "home"
    assert main(["init", "--home", str(home)]) == 0
    capsys.readouterr()
    assert main(["doctor", "--home", str(home), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["ok"] is True
    assert data["home"] == str(home.resolve())
    checks = {item["name"]: item for item in data["checks"]}
    assert checks["prompts"]["ok"] is True
    assert checks["master"]["ok"] is True


def test_main_config_accepts_home_before_or_after_command(tmp_path: Path, capsys):
    home = tmp_path / "home"
    assert main(["--home", str(home), "config", "--json"]) == 0
    before = json.loads(capsys.readouterr().out)
    assert before["home"] == str(home.resolve())

    assert main(["config", "--json", "--home", str(home)]) == 0
    after = json.loads(capsys.readouterr().out)
    assert after["home"] == str(home.resolve())


def test_cli_default_concurrency_is_ten():
    parser = build_parser()
    assert parser.parse_args(["notebook", "process"]).concurrency == 10
    assert parser.parse_args(["draft", "--batch", BATCH]).concurrency == 10
    assert parser.parse_args(["weekly", "--batch", BATCH]).concurrency == 10
    assert parser.parse_args(["words", "--csv", "words.csv"]).concurrency == 10


def test_review_gui_flag_parses():
    args = build_parser().parse_args(["review", "--batch", BATCH, "--gui"])
    assert args.gui is True
    assert args.deferred is False
    assert args.view_only is False


def test_review_deferred_view_flags_parse():
    args = build_parser().parse_args(
        ["review", "--batch", BATCH, "--gui", "--deferred", "--view-only"]
    )
    assert args.deferred is True
    assert args.view_only is True


def test_weekly_is_an_alias_for_auto():
    weekly = build_parser().parse_args(["weekly", "--batch", BATCH])
    auto = build_parser().parse_args(["auto", "--batch", BATCH])
    assert weekly.func is cmd_auto
    assert auto.func is cmd_auto


def test_init_master_has_expected_header(tmp_path: Path):
    home = tmp_path / "home"
    assert main(["init", "--home", str(home)]) == 0
    with open(home / "data" / "master" / "master.csv", encoding="utf-8-sig") as handle:
        assert handle.readline().strip().split(",") == list(MASTER_FIELDS)
