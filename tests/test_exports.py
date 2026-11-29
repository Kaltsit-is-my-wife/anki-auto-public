from __future__ import annotations

import json
from pathlib import Path

from anki_auto.config import Settings
from anki_auto.dedup import load_master, unmerged_accepted_records
from anki_auto.models import AcceptedCard, AcceptedFile, MasterDelta, MasterRecord
from anki_auto.services.exports import (
    list_exports,
    manifest_path,
    merge_batch,
    write_export_manifest,
)

BATCH = "2026-01-01-notebook"


def _settings(tmp_path: Path) -> Settings:
    home = tmp_path / "home"
    (home / "data" / "master").mkdir(parents=True)
    (home / "data" / "master" / "master.csv").write_text(
        "word,batch,type,meaning,front_en,translation,source_file\n",
        encoding="utf-8",
    )
    return Settings.for_home(home)


def _fixture(settings: Settings) -> None:
    accepted = AcceptedFile(
        batch=BATCH,
        cards=[
            AcceptedCard(
                card_id=f"{BATCH}:implicit:primary",
                batch=BATCH,
                word="implicit",
                type="primary",
                example_id="ex_0001",
                meaning="adj. 隐含的",
                front_en_plain="An implicit warning appears.",
                translation="出现了一个隐含的警告。",
            )
        ],
    )
    accepted_path = settings.accepted_path(BATCH)
    accepted_path.parent.mkdir(parents=True)
    accepted_path.write_text(accepted.model_dump_json(indent=2), encoding="utf-8")

    out = settings.out_dir(BATCH) / f"Anki真题词汇卡_{BATCH}_例句版.txt"
    out.parent.mkdir(parents=True)
    out.write_text(
        "#separator:tab\n#html:true\n"
        "An implicit warning appears.\tadj. 隐含的\n",
        encoding="utf-8",
    )

    runs = settings.runs_dir(BATCH)
    runs.mkdir(parents=True, exist_ok=True)
    (runs / "report.json").write_text(
        json.dumps({"validation": {"ok": True}, "batch": BATCH}),
        encoding="utf-8",
    )
    delta = MasterDelta(
        batch=BATCH,
        records=[
            MasterRecord(
                word="implicit",
                batch=BATCH,
                type="常规",
                meaning="adj. 隐含的",
                front_en="An implicit warning appears.",
                translation="出现了一个隐含的警告。",
            )
        ],
    )
    (runs / "master_delta.json").write_text(
        delta.model_dump_json(indent=2), encoding="utf-8"
    )


def test_export_manifest_and_explicit_merge(tmp_path: Path):
    settings = _settings(tmp_path)
    _fixture(settings)

    exported = write_export_manifest(settings, BATCH)
    assert exported["cards"] == 1
    assert exported["verify_ok"] is True
    assert manifest_path(settings, BATCH).exists()

    rows = list_exports(settings)
    assert rows[0]["batch"] == BATCH
    assert rows[0]["status"] == "exported"

    merged = merge_batch(settings, BATCH)
    assert merged["master_records_for_batch"] == 1
    assert merged["master_total_before"] == 0
    assert merged["master_total_after"] == 1
    assert merged["merged_at"]
    assert Path(merged["master_before_merge"]).exists()

    records = load_master(settings.master_path)
    assert [(record.word, record.batch) for record in records] == [
        ("implicit", BATCH)
    ]
    rows = list_exports(settings)
    assert rows[0]["status"] == "merged"

    again = merge_batch(settings, BATCH)
    assert again["master_total_after"] == 1
    assert len(load_master(settings.master_path)) == 1


def test_merge_dry_run_does_not_touch_master(tmp_path: Path):
    settings = _settings(tmp_path)
    _fixture(settings)

    preview = merge_batch(settings, BATCH, dry_run=True)

    assert preview["dry_run"] is True
    assert preview["master_total_after"] == 1
    assert load_master(settings.master_path) == []


def test_unmerged_accepted_records_participate_in_dedup(tmp_path: Path):
    settings = _settings(tmp_path)
    _fixture(settings)

    records = unmerged_accepted_records(settings.accepted_root, [])
    assert [(record.word, record.batch) for record in records] == [
        ("implicit", BATCH)
    ]

    merge_batch(settings, BATCH)
    master = load_master(settings.master_path)
    assert unmerged_accepted_records(settings.accepted_root, master) == []
