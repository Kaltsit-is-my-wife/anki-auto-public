"""Pure-word CSV parsing for the corpus-backed weekly workflow."""

from __future__ import annotations

import csv
import hashlib
import re
import shutil
from pathlib import Path

from .config import Settings
from .corpus.models import normalize_word

AUTO_BATCH_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")
WORD_HEADERS = {
    "单词",
    "word",
    "words",
    "word_list",
    "wordlist",
    "生词",
    "词汇",
}


class WordListError(ValueError):
    """A pure-word CSV is structurally invalid."""


def _header_key(value: str) -> str:
    return re.sub(r"[\s_-]+", "_", value.strip().lower())


def read_word_csv(path: Path) -> list[str]:
    """Read a one-column word list or a header-addressed word column.

    The header is mandatory when the CSV has more than one column. A single
    column is accepted without a header; the first row is then treated as data.
    """
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(f"找不到 CSV：{path}")
    if path.suffix.lower() != ".csv":
        raise WordListError(f"不是 CSV 文件：{path}")
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise WordListError(f"CSV 不是 UTF-8：{path}") from exc

    rows = [
        row
        for row in csv.reader(text.splitlines())
        if any(cell.strip() for cell in row)
    ]
    if not rows:
        raise WordListError("CSV 为空")
    first = [cell.strip() for cell in rows[0]]
    header_index = next(
        (index for index, cell in enumerate(first) if _header_key(cell) in WORD_HEADERS),
        None,
    )
    if header_index is not None:
        data_rows = rows[1:]
        column = header_index
    elif len(first) == 1:
        data_rows = rows
        column = 0
    else:
        raise WordListError(
            "找不到单词列；多列 CSV 的表头必须包含 单词/word/生词"
        )

    words: list[str] = []
    seen: set[str] = set()
    for row in data_rows:
        if column >= len(row):
            continue
        word = row[column].strip()
        if not word:
            continue
        key = normalize_word(word)
        if not key or key in seen:
            continue
        seen.add(key)
        words.append(word)
    if not words:
        raise WordListError("CSV 中没有读到单词")
    return words


def infer_batch_from_path(path: Path, explicit: str | None = None) -> str:
    if explicit:
        return explicit
    match = AUTO_BATCH_RE.search(path.name)
    if not match:
        raise WordListError("无法从文件名解析批次日期；请使用 --batch YYYY-MM-DD")
    return match.group(1)


def prepare_word_input(path: Path, batch: str, settings: Settings) -> Path:
    """Snapshot the pure-word CSV under data/raw/{batch}/input/."""
    target = settings.raw_dir(batch) / "input" / f"{batch}_纯单词.csv"
    target.parent.mkdir(parents=True, exist_ok=True)
    source_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    if target.exists():
        if hashlib.sha256(target.read_bytes()).hexdigest() != source_hash:
            raise WordListError(
                f"{target} 已存在且内容不同；请换批次或先备份该目录"
            )
    elif path.resolve() != target.resolve():
        shutil.copy2(path, target)
    return target
