"""Batch input discovery, validation, and snapshotting.

UI-agnostic: used by the CLI and by any future UI. No tkinter or CLI imports.
"""

from __future__ import annotations

import hashlib
import re
import shutil
from pathlib import Path

from .config import Settings

AUTO_BATCH_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def infer_batch(cet: Path, collins: Path, explicit: str | None) -> str:
    if explicit:
        return explicit
    dates: set[str] = set()
    for path in (cet, collins):
        match = AUTO_BATCH_RE.search(path.name)
        if match:
            dates.add(match.group(1))
    if len(dates) == 1:
        return dates.pop()
    if not dates:
        raise ValueError("无法从文件名解析批次日期；请使用 --batch YYYY-MM-DD")
    raise ValueError(f"两个 CSV 的批次日期不一致：{', '.join(sorted(dates))}")


def prepare_raw_inputs(
    cet: Path, collins: Path, batch: str, settings: Settings
) -> tuple[Path, dict[str, dict[str, str]]]:
    for path in (cet, collins):
        if not path.exists() or not path.is_file():
            raise FileNotFoundError(f"找不到 CSV：{path}")
        if path.suffix.lower() != ".csv":
            raise ValueError(f"不是 CSV 文件：{path}")
    if cet.resolve() == collins.resolve():
        raise ValueError("四六级 CSV 与科林斯 CSV 不能是同一个文件")

    input_dir = settings.raw_dir(batch) / "input"
    input_dir.mkdir(parents=True, exist_ok=True)
    destinations = {
        "cet": input_dir / f"{batch}_四六级.csv",
        "collins": input_dir / f"{batch}_科林斯.csv",
    }
    inputs: dict[str, dict[str, str]] = {}
    for role, source in (("cet", cet), ("collins", collins)):
        target = destinations[role]
        source_hash = sha256_file(source)
        if target.exists():
            target_hash = sha256_file(target)
            if source_hash != target_hash:
                raise ValueError(
                    f"{target} 已存在且内容不同；请换批次或先备份该目录"
                )
        elif source.resolve() != target.resolve():
            shutil.copy2(source, target)
        inputs[role] = {
            "source": str(source),
            "snapshot": str(target),
            "sha256": source_hash,
        }

    expected = {destinations["cet"].name, destinations["collins"].name}
    extra = {path.name for path in input_dir.glob("*.csv")} - expected
    if extra:
        raise ValueError(
            f"{input_dir} 含有额外的 CSV：{', '.join(sorted(extra))}；"
            "请清理该目录或换一个批次"
        )
    return input_dir, inputs
