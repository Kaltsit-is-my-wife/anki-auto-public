import json
from pathlib import Path

from anki_auto.config import Settings, quality_rule_source
from anki_auto.planner import load_skip_rules

PUBLIC_RULES = (
    Path(__file__).resolve().parents[1] / "data" / "quality" / "skip_examples.json"
)


def test_packaged_skip_rules_match_public_copy(tmp_path: Path):
    settings = Settings.for_home(tmp_path)
    rules = load_skip_rules(quality_rule_source(settings))
    assert rules == json.loads(PUBLIC_RULES.read_text(encoding="utf-8"))


def test_data_home_override_wins(tmp_path: Path):
    override = tmp_path / "data" / "quality" / "skip_examples.json"
    override.parent.mkdir(parents=True)
    override.write_text('[{"word": "x", "contains": "y"}]', encoding="utf-8")

    settings = Settings.for_home(tmp_path)
    assert quality_rule_source(settings) == override
    assert load_skip_rules(quality_rule_source(settings)) == [
        {"word": "x", "contains": "y"}
    ]


def test_missing_skip_rules_returns_empty(tmp_path: Path):
    assert load_skip_rules(tmp_path / "missing.json") == []
