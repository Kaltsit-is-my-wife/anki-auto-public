"""Export manifests and explicit master merging for notebook batches."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

from ..config import Settings
from ..dedup import load_master
from ..master import merge_delta
from ..models import AcceptedFile, MasterDelta
from ..review import load_review, pending_items


class ExportError(Exception):
    """An export cannot be merged safely."""


def manifest_path(settings: Settings, batch: str) -> Path:
    return settings.runs_dir(batch) / "export_manifest.json"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _accepted(settings: Settings, batch: str) -> AcceptedFile:
    path = settings.accepted_path(batch)
    if not path.exists():
        raise ExportError(f"缺少 accepted.json：{path}")
    try:
        return AcceptedFile.model_validate_json(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ExportError(f"accepted.json 校验失败：{exc}") from exc


def _output_path(settings: Settings, batch: str) -> Path:
    return settings.out_dir(batch) / f"Anki真题词汇卡_{batch}_例句版.txt"


def _verify_ok(settings: Settings, batch: str) -> bool:
    report = settings.runs_dir(batch) / "report.json"
    if not report.exists():
        raise ExportError(f"缺少验证报告：{report}")
    try:
        data = json.loads(report.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ExportError(f"验证报告读取失败：{exc}") from exc
    return bool((data.get("validation") or {}).get("ok"))


def _manifest_base(settings: Settings, batch: str) -> dict:
    accepted_path = settings.accepted_path(batch)
    output_path = _output_path(settings, batch)
    accepted = _accepted(settings, batch)
    if not output_path.exists():
        raise ExportError(f"缺少 Anki txt：{output_path}")
    review = (
        load_review(settings.runs_dir(batch) / "review.json")
        if (settings.runs_dir(batch) / "review.json").exists()
        else None
    )
    pending = pending_items(review)
    if pending:
        raise ExportError(f"仍有 {len(pending)} 项待复核，不能导出/合并")
    types: dict[str, int] = {}
    statuses: dict[str, int] = {}
    for card in accepted.cards:
        types[card.type] = types.get(card.type, 0) + 1
        statuses[card.review_status] = statuses.get(card.review_status, 0) + 1
    previous: dict = {}
    existing = manifest_path(settings, batch)
    if existing.exists():
        try:
            previous = json.loads(existing.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            previous = {}
    exported_at = previous.get("exported_at") or datetime.fromtimestamp(
        output_path.stat().st_mtime
    ).isoformat(timespec="seconds")
    return {
        "batch": batch,
        "accepted_path": str(accepted_path),
        "accepted_sha256": _sha256(accepted_path),
        "output_path": str(output_path),
        "output_sha256": _sha256(output_path),
        "cards": len(accepted.cards),
        "words": len({card.word for card in accepted.cards}),
        "types": types,
        "review_status": statuses,
        "verify_ok": _verify_ok(settings, batch),
        "exported_at": exported_at,
        "merged_at": previous.get("merged_at"),
        "import_confirmed": bool(previous.get("import_confirmed", False)),
        "master_before_merge": previous.get("master_before_merge", ""),
        "master_records_for_batch": previous.get("master_records_for_batch", 0),
        "master_total_before": previous.get("master_total_before", 0),
        "master_total_after": previous.get("master_total_after", 0),
    }


class ExportService:
    """Application service managing export manifests and idempotent master merges."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def manifest_path(self, batch: str) -> Path:
        return manifest_path(self.settings, batch)

    def write_manifest(self, batch: str) -> dict:
        data = _manifest_base(self.settings, batch)
        path = self.manifest_path(batch)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        return data

    def merge(self, batch: str, *, dry_run: bool = False) -> dict:
        data = _manifest_base(self.settings, batch)
        if not data["verify_ok"]:
            raise ExportError("验证未通过，拒绝合并 master")
        if data["cards"] == 0:
            raise ExportError("0 卡批次没有可合并内容")
        delta_path = self.settings.runs_dir(batch) / "master_delta.json"
        if not delta_path.exists():
            raise ExportError(f"缺少 master_delta.json：{delta_path}")
        try:
            delta = MasterDelta.model_validate_json(
                delta_path.read_text(encoding="utf-8")
            )
        except ValueError as exc:
            raise ExportError(f"master_delta.json 校验失败：{exc}") from exc

        master_records = load_master(self.settings.master_path)
        master_before = len(master_records)
        existing_batch_rows = sum(
            1 for record in master_records if record.batch == batch
        )
        if dry_run:
            data.update(
                {
                    "dry_run": True,
                    "master_total_before": master_before,
                    "master_total_after": (
                        master_before - existing_batch_rows + len(delta.records)
                    ),
                    "master_records_for_batch": len(delta.records),
                }
            )
            return data

        backup = self.settings.runs_dir(batch) / (
            f"master_before_merge_{datetime.now():%Y%m%d_%H%M%S}.csv"
        )
        merged = merge_delta(self.settings.master_path, delta, backup_path=backup)
        master_after = len(load_master(self.settings.master_path))
        data.update(
            {
                "merged_at": datetime.now().isoformat(timespec="seconds"),
                "import_confirmed": True,
                "master_before_merge": str(backup),
                "master_records_for_batch": merged,
                "master_total_before": master_before,
                "master_total_after": master_after,
            }
        )
        path = self.manifest_path(batch)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        return data

    def list_exports(self) -> list[dict]:
        master_batches = {
            record.batch for record in load_master(self.settings.master_path)
        }
        rows: list[dict] = []
        if not self.settings.accepted_root.exists():
            return rows
        for path in sorted(self.settings.accepted_root.glob("*/accepted.json")):
            batch = path.parent.name
            try:
                accepted = AcceptedFile.model_validate_json(
                    path.read_text(encoding="utf-8")
                )
            except (OSError, ValueError):
                continue
            output = _output_path(self.settings, batch)
            manifest = self.manifest_path(batch)
            data: dict = {}
            if manifest.exists():
                try:
                    data = json.loads(manifest.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    data = {}
            merged = bool(data.get("merged_at")) or batch in master_batches
            if not accepted.cards:
                status = "empty"
            elif merged:
                status = "merged"
            elif output.exists():
                status = "exported"
            else:
                status = "no_output"
            rows.append(
                {
                    "batch": batch,
                    "cards": len(accepted.cards),
                    "status": status,
                    "output": str(output),
                    "exported_at": data.get("exported_at", ""),
                    "merged_at": data.get("merged_at", ""),
                    "manifest": str(manifest) if manifest.exists() else "",
                }
            )
        return rows


def write_export_manifest(settings: Settings, batch: str) -> dict:
    return ExportService(settings).write_manifest(batch)


def merge_batch(
    settings: Settings, batch: str, *, dry_run: bool = False
) -> dict:
    return ExportService(settings).merge(batch, dry_run=dry_run)


def list_exports(settings: Settings) -> list[dict]:
    return ExportService(settings).list_exports()
