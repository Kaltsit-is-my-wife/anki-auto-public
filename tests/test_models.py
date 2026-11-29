import json

from anki_auto.models import SCHEMA_VERSION, AcceptedFile, ReviewFile


def test_accepted_file_schema_version_defaults_and_serializes():
    legacy = AcceptedFile.model_validate({"batch": "2026-01-01", "cards": []})
    assert legacy.schema_version == SCHEMA_VERSION
    assert json.loads(legacy.model_dump_json())["schema_version"] == SCHEMA_VERSION


def test_review_file_schema_version_defaults_and_serializes():
    legacy = ReviewFile.model_validate(
        {
            "batch": "2026-01-01",
            "prompt_version": "card_decision_v1",
            "model": "test-model",
            "items": [],
        }
    )
    assert legacy.schema_version == SCHEMA_VERSION
    assert json.loads(legacy.model_dump_json())["schema_version"] == SCHEMA_VERSION
