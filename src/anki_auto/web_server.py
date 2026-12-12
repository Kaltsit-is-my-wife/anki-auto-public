"""Local HTTP server and OOP controller for the Anki Auto Studio web workspace."""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import re
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from dotenv import dotenv_values

from . import __version__
from .api.models import ProgressEvent, WeeklyRequest, WeeklyResult
from .card_builder import CardBuilder
from .cli.helpers import ensure_home_layout, tkinter_available
from .config import PACKAGE_ROOT, Settings, resolve_home
from .corpus import CorpusError, CorpusService, open_readonly
from .corpus.registry import scan_dictionary_root
from .dedup import load_master
from .deferred import DeferredQueueRepository
from .inputs import infer_batch
from .llm_client import LLMClient, LLMError, OpenAICompatibleClient
from .llm_decision import PROMPT_VERSION
from .models import (
    AcceptedFile,
    CandidatesFile,
    DraftsFile,
    ReviewDecision,
)
from .notebook import NotebookError, NotebookRepository
from .review import ReviewError, ReviewService, load_review, pending_items
from .services.exports import ExportError, ExportService
from .services.notebook_process import process_notebook
from .services.stages import cards_output_path, read_model, review_path
from .services.weekly import WeeklyPipelineService
from .services.words import import_words_csv
from .wordforms import find_highlight
from .wordlist import WordListError, infer_batch_from_path

WEB_UI_DIR = PACKAGE_ROOT / "web_ui"

REVIEW_REASON_LABELS = {
    "defer": "草稿建议延后",
    "llm_needs_review": "模型建议复查",
    "primary_needs_review": "主卡需要确认",
    "confidence_medium": "模型把握一般",
    "confidence_low": "模型把握较低",
    "primary_example_missing": "选中的例句不可用",
    "primary_missing": "主卡缺少例句",
    "supplement_create": "核对补充卡片",
    "supplement_needs_review": "补充卡片需要确认",
    "supplement_no_suitable_example": "补卡缺少合适例句",
    "supplement_example_missing": "补卡例句不可用",
    "fallback": "草稿仅保留词义",
    "example_poor": "例句质量需要核对",
    "target_usage_poor": "例句中的词义不明确",
    "not_decoupled": "例句需要上下文才能理解",
    "fallback_example": "使用了备用词典的例句",
    "no_candidates": "没有可选例句",
}

STAGE_LABELS = {
    "inspect": "检查输入",
    "plan": "整理词表",
    "candidates": "准备候选",
    "draft": "生成草稿",
    "build": "生成卡片",
    "verify": "校验导出",
    "merge": "更新总表",
}

_DATE_PAT = re.compile(r"(\d{4}-\d{2}-\d{2})")


class StudioError(Exception):
    """Typed HTTP error for Web Studio API requests."""

    def __init__(self, message: str, status: int = HTTPStatus.BAD_REQUEST) -> None:
        super().__init__(message)
        self.status = int(status)


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _mask_secret(secret: str) -> str:
    value = secret.strip()
    if not value:
        return ""
    if len(value) <= 8:
        return "*" * len(value)
    return f"{value[:4]}...{value[-4:]}"


def _highlight_html(text: str, word: str) -> str:
    import html

    if not text:
        return ""
    hit = find_highlight(text, word) if word else None
    if hit is None:
        return html.escape(text)
    _, start, end = hit
    return (
        html.escape(text[:start])
        + "<mark class='word-hit'>"
        + html.escape(text[start:end])
        + "</mark>"
        + html.escape(text[end:])
    )


def _read_json_if_exists(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_env_updates(env_path: Path, updates: dict[str, str | None]) -> None:
    """Update or insert keys in a .env file while preserving unrelated comments."""
    existing_lines: list[str] = []
    if env_path.is_file():
        existing_lines = env_path.read_text(encoding="utf-8").splitlines()

    remaining = dict(updates)
    output_lines: list[str] = []
    for line in existing_lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in line:
            output_lines.append(line)
            continue
        key, _ = line.split("=", 1)
        key_clean = key.strip()
        if key_clean not in remaining:
            output_lines.append(line)
            continue
        new_value = remaining.pop(key_clean)
        if new_value is not None:
            output_lines.append(f"{key_clean}={new_value}")

    for key, value in remaining.items():
        if value is not None:
            output_lines.append(f"{key}={value}")

    env_path.parent.mkdir(parents=True, exist_ok=True)
    text = "\n".join(output_lines).rstrip("\n") + "\n"
    env_path.write_text(text, encoding="utf-8")


def _parse_cards_txt(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    lines = [
        line
        for line in path.read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#")
    ]
    cards: list[dict[str, Any]] = []
    for idx, line in enumerate(lines, start=1):
        if "\t" in line:
            front, back = line.split("\t", 1)
        else:
            front, back = line, ""
        word = back.split(":", 1)[0].strip() if ":" in back else ""
        cards.append(
            {
                "index": idx,
                "word": word,
                "front_html": front,
                "back_html": back,
            }
        )
    return cards


class StudioController:
    """Thread-safe application controller backing all Web Studio API routes."""

    def __init__(
        self,
        settings: Settings,
        *,
        llm_client: LLMClient | None = None,
        demo_context: dict[str, Any] | None = None,
    ) -> None:
        self.settings = settings
        self.llm_client = llm_client
        self.demo_context = dict(demo_context or {})
        self._lock = threading.RLock()
        self._job_seq = 0
        self._job: dict[str, Any] = {
            "id": 0,
            "kind": "",
            "batch": "",
            "running": False,
            "stage": "",
            "stage_label": "",
            "status": "idle",
            "logs": [],
            "result": None,
            "error": "",
            "started_at": "",
            "finished_at": "",
        }

    def _job_snapshot(self) -> dict[str, Any]:
        with self._lock:
            return json.loads(json.dumps(self._job, ensure_ascii=False))

    def _start_job(
        self,
        *,
        kind: str,
        batch: str,
        worker,
    ) -> dict[str, Any]:
        with self._lock:
            if self._job["running"]:
                raise StudioError(
                    "当前已有后台任务正在运行，请等待完成后再试。",
                    status=HTTPStatus.CONFLICT,
                )
            self._job_seq += 1
            job_id = self._job_seq
            self._job = {
                "id": job_id,
                "kind": kind,
                "batch": batch,
                "running": True,
                "stage": "starting",
                "stage_label": "准备任务",
                "status": "running",
                "logs": [f"[{datetime.now().strftime('%H:%M:%S')}] 开始{kind}任务：{batch or '自动批次'}"],
                "result": None,
                "error": "",
                "started_at": _now_iso(),
                "finished_at": "",
            }

        def run_wrapper() -> None:
            try:
                result_data = worker(job_id)
                with self._lock:
                    if self._job["id"] == job_id:
                        self._job["running"] = False
                        self._job["result"] = result_data
                        if isinstance(result_data, dict) and result_data.get("status"):
                            self._job["status"] = str(result_data["status"])
                        else:
                            self._job["status"] = "completed"
                        if isinstance(result_data, dict) and result_data.get("batch"):
                            self._job["batch"] = str(result_data["batch"])
                        self._job["finished_at"] = _now_iso()
            except Exception as exc:  # noqa: BLE001 - surface worker failure cleanly to UI.
                with self._lock:
                    if self._job["id"] == job_id:
                        self._job["running"] = False
                        self._job["status"] = "failed"
                        self._job["error"] = str(exc)
                        self._job["logs"].append(
                            f"[{datetime.now().strftime('%H:%M:%S')}] 失败：{exc}"
                        )
                        self._job["finished_at"] = _now_iso()

        threading.Thread(target=run_wrapper, daemon=True).start()
        return self._job_snapshot()

    def _append_job_event(self, job_id: int, event: ProgressEvent) -> None:
        with self._lock:
            if self._job["id"] != job_id:
                return
            stamp = datetime.now().strftime("%H:%M:%S")
            if event.event == "stage_start":
                label = STAGE_LABELS.get(event.stage, event.stage)
                self._job["stage"] = event.stage
                self._job["stage_label"] = label
                self._job["logs"].append(f"[{stamp}] ▶ {label}")
            elif event.event == "stage_end":
                label = STAGE_LABELS.get(event.stage, event.stage)
                msg = f"：{event.message}" if event.message else ""
                self._job["logs"].append(f"[{stamp}] ✓ {label}{msg}")
            elif event.event == "review_pending":
                self._job["stage"] = "review"
                self._job["stage_label"] = "等待人工复核"
                self._job["logs"].append(f"[{stamp}] ⏸ {event.message or '等待人工复核'}")
            elif event.event == "warning":
                self._job["logs"].append(f"[{stamp}] ⚠ {event.message}")

    def reset_job(self) -> dict[str, Any]:
        with self._lock:
            if self._job["running"]:
                raise StudioError("任务正在运行中，暂不能重置。", status=HTTPStatus.CONFLICT)
            self._job = {
                "id": self._job_seq,
                "kind": "",
                "batch": "",
                "running": False,
                "stage": "",
                "stage_label": "",
                "status": "idle",
                "logs": [],
                "result": None,
                "error": "",
                "started_at": "",
                "finished_at": "",
            }
            return json.loads(json.dumps(self._job, ensure_ascii=False))

    def _safe_settings_view(self) -> dict[str, Any]:
        s = self.settings
        return {
            "home": str(s.home),
            "llm_base_url": s.llm_base_url,
            "llm_model": s.llm_model,
            "llm_api_key_set": bool(s.llm_api_key),
            "llm_api_key_masked": _mask_secret(s.llm_api_key),
            "llm_timeout_seconds": s.llm_timeout_seconds,
            "llm_max_retries": s.llm_max_retries,
            "llm_max_tokens": s.llm_max_tokens,
            "llm_temperature": s.llm_temperature,
            "llm_json_mode": s.llm_json_mode,
            "llm_daily_budget": s.llm_daily_budget,
            "max_example_chars": s.max_example_chars,
        }

    def doctor(self) -> dict[str, Any]:
        s = self.settings
        home_exists = s.home.is_dir()
        home_writable = home_exists and os.access(s.home, os.W_OK)
        prompt_exists = (s.prompts_root / f"{PROMPT_VERSION}.md").exists()
        master_exists = s.master_path.exists()
        api_configured = bool(s.llm_api_key)
        corpus_exists = s.corpus_path.is_file()
        checks = [
            {"name": "python", "label": "Python 版本", "value": sys.version.split()[0], "ok": True},
            {"name": "package", "label": "Anki Auto 版本", "value": __version__, "ok": True},
            {"name": "home", "label": "数据目录可写", "value": str(s.home), "ok": home_exists and home_writable},
            {"name": "prompts", "label": "提示词模板", "value": PROMPT_VERSION, "ok": prompt_exists},
            {"name": "master", "label": "历史总表 (master.csv)", "value": "已创建" if master_exists else "未初始化", "ok": master_exists},
            {"name": "llm_api_key", "label": "大模型 API 密钥", "value": _mask_secret(s.llm_api_key) if api_configured else "未配置", "ok": api_configured},
            {"name": "corpus", "label": "本地词典语料库", "value": "已编译" if corpus_exists else "未编译（仅查词/生词本需要）", "ok": corpus_exists},
            {"name": "tkinter", "label": "原生文件选择框", "value": "可用" if tkinter_available() else "不可用（可使用网页上传）", "ok": tkinter_available()},
        ]
        ok = home_exists and home_writable and prompt_exists
        return {"ok": ok, "home": str(s.home), "checks": checks}

    def _scan_batches(self) -> list[dict[str, Any]]:
        s = self.settings
        names: set[str] = set()
        for root in (s.runs_root, s.accepted_root, s.out_root):
            if root.is_dir():
                for child in root.iterdir():
                    if child.is_dir() and not child.name.startswith("_"):
                        names.add(child.name)

        master_batches = {record.batch for record in load_master(s.master_path)}
        rows: list[dict[str, Any]] = []
        for batch in sorted(names, reverse=True):
            rev_file = review_path(s, batch)
            pending_count = 0
            review_total = 0
            if rev_file.is_file():
                try:
                    rev = load_review(rev_file)
                    review_total = len(rev.items)
                    pending_count = len(pending_items(rev))
                except (OSError, ValueError):
                    pass

            acc_file = s.accepted_path(batch)
            cards_count = 0
            if acc_file.is_file():
                try:
                    cards_count = len(read_model(acc_file, AcceptedFile).cards)
                except (OSError, ValueError):
                    pass

            out_file = cards_output_path(s, batch)
            report_file = s.runs_dir(batch) / "report.md"
            summary = _read_json_if_exists(s.runs_dir(batch) / "run_summary.json")
            manifest = _read_json_if_exists(s.runs_dir(batch) / "export_manifest.json")
            merged = bool(manifest.get("merged_at")) or batch in master_batches

            if pending_count > 0:
                status = "review_pending"
            elif merged:
                status = "merged"
            elif out_file.is_file():
                status = "exported"
            elif acc_file.is_file() and review_total > 0:
                status = "reviewed"
            elif (s.runs_dir(batch) / "drafts.json").is_file():
                status = "drafted"
            else:
                status = summary.get("status") or "initialized"

            rows.append(
                {
                    "batch": batch,
                    "status": status,
                    "pending_review": pending_count,
                    "review_total": review_total,
                    "cards": cards_count,
                    "has_output": out_file.is_file(),
                    "output_path": str(out_file) if out_file.is_file() else "",
                    "has_report": report_file.is_file(),
                    "report_path": str(report_file) if report_file.is_file() else "",
                    "merged": merged,
                    "generated_at": summary.get("generated_at", ""),
                }
            )
        return rows

    def corpus_status(self) -> dict[str, Any]:
        s = self.settings
        dict_sources = []
        dict_error = ""
        if s.dictionaries_root.is_dir():
            try:
                for src in scan_dictionary_root(s.dictionaries_root):
                    dict_sources.append(
                        {
                            "dict_id": src.dict_id,
                            "display_name": src.display_name,
                            "format": src.format,
                            "path": str(src.path),
                            "priority": src.priority,
                        }
                    )
            except CorpusError as exc:
                dict_error = str(exc)

        sqlite_dicts: list[dict[str, Any]] = []
        if s.corpus_path.is_file():
            try:
                conn = open_readonly(s.corpus_path)
                try:
                    rows = conn.execute(
                        "SELECT dict_id, display_name, format, priority, entry_count, built_at "
                        "FROM dictionaries ORDER BY priority, dict_id"
                    ).fetchall()
                    sqlite_dicts = [
                        {
                            "dict_id": r[0],
                            "display_name": r[1],
                            "format": r[2],
                            "priority": r[3],
                            "entry_count": r[4],
                            "built_at": r[5],
                        }
                        for r in rows
                    ]
                finally:
                    conn.close()
            except (CorpusError, sqlite3.Error):
                sqlite_dicts = []

        return {
            "dictionaries_root": str(s.dictionaries_root),
            "corpus_path": str(s.corpus_path),
            "corpus_exists": s.corpus_path.is_file(),
            "discovered_sources": dict_sources,
            "discovery_error": dict_error,
            "built_dictionaries": sqlite_dicts,
            "inspect_report": _read_json_if_exists(s.corpus_path.parent / "inspect_report.json"),
            "build_report": _read_json_if_exists(s.corpus_path.parent / "build_report.json"),
        }

    def bootstrap(self) -> dict[str, Any]:
        nb_repo = NotebookRepository(self.settings)
        try:
            nb_stats = nb_repo.stats()
        except NotebookError:
            nb_stats = {"total": 0, "pending": 0, "review_pending": 0, "processed": 0, "skipped": 0, "deferred": 0, "failed": 0}

        def_repo = DeferredQueueRepository(self.settings.deferred_path)
        try:
            deferred_open = len(def_repo.open_entries(def_repo.load()))
        except (OSError, ValueError):
            deferred_open = 0

        return {
            "version": __version__,
            "home": str(self.settings.home),
            "demo": self.demo_context,
            "settings": self._safe_settings_view(),
            "doctor": self.doctor(),
            "batches": self._scan_batches(),
            "exports": ExportService(self.settings).list_exports(),
            "notebook_stats": nb_stats,
            "deferred_open_count": deferred_open,
            "corpus_status": self.corpus_status(),
            "job": self._job_snapshot(),
        }

    def init_home(self) -> dict[str, Any]:
        ensure_home_layout(self.settings)
        return self.bootstrap()

    def switch_home(self, home_path: str, *, initialize: bool = True) -> dict[str, Any]:
        if not home_path or not home_path.strip():
            raise StudioError("请输入有效的数据目录路径。")
        target = Path(home_path.strip()).expanduser().resolve()
        if not target.exists():
            if initialize:
                target.mkdir(parents=True, exist_ok=True)
            else:
                raise StudioError(f"目录不存在：{target}")
        env_file = target / ".env"
        if env_file.is_file():
            for key, value in dotenv_values(env_file).items():
                if value is not None:
                    os.environ[key] = value
        self.settings = Settings.for_home(target)
        if initialize:
            ensure_home_layout(self.settings)
        return self.bootstrap()

    def save_settings(self, payload: dict[str, Any]) -> dict[str, Any]:
        updates: dict[str, str | None] = {}
        str_fields = {
            "llm_base_url": "LLM_BASE_URL",
            "llm_model": "LLM_MODEL",
            "llm_timeout_seconds": "LLM_TIMEOUT_SECONDS",
            "llm_max_retries": "LLM_MAX_RETRIES",
            "llm_max_tokens": "LLM_MAX_TOKENS",
            "llm_temperature": "LLM_TEMPERATURE",
            "max_example_chars": "MAX_EXAMPLE_CHARS",
        }
        for field_name, env_key in str_fields.items():
            if field_name in payload and payload[field_name] is not None:
                val = str(payload[field_name]).strip()
                if val:
                    updates[env_key] = val
                    os.environ[env_key] = val

        if "llm_json_mode" in payload:
            val = "true" if bool(payload["llm_json_mode"]) else "false"
            updates["LLM_JSON_MODE"] = val
            os.environ["LLM_JSON_MODE"] = val

        if payload.get("clear_api_key"):
            updates["LLM_API_KEY"] = ""
            os.environ["LLM_API_KEY"] = ""
        elif payload.get("llm_api_key") is not None:
            key_val = str(payload["llm_api_key"]).strip()
            if key_val:
                updates["LLM_API_KEY"] = key_val
                os.environ["LLM_API_KEY"] = key_val

        if "llm_daily_budget" in payload:
            budget_raw = payload["llm_daily_budget"]
            budget_str = "" if budget_raw in (None, "") else str(budget_raw).strip()
            updates["LLM_DAILY_BUDGET"] = budget_str
            if budget_str:
                os.environ["LLM_DAILY_BUDGET"] = budget_str
            else:
                os.environ.pop("LLM_DAILY_BUDGET", None)

        _write_env_updates(self.settings.home / ".env", updates)
        self.settings = Settings.for_home(self.settings.home)
        return {
            "settings": self._safe_settings_view(),
            "doctor": self.doctor(),
        }

    def test_llm(self) -> dict[str, Any]:
        s = self.settings
        client = self.llm_client
        owns_client = False
        if client is None:
            if not s.llm_api_key:
                raise StudioError("尚未配置 LLM_API_KEY，请先填写并保存后再测试。")
            client = OpenAICompatibleClient(
                base_url=s.llm_base_url,
                api_key=s.llm_api_key,
                model=s.llm_model,
                timeout=min(s.llm_timeout_seconds, 20.0),
                max_retries=0,
                max_tokens=128,
                temperature=0.0,
                json_mode=s.llm_json_mode,
            )
            owns_client = True

        t0 = time.monotonic()
        try:
            resp = client.chat_json(
                "Reply with a minimal JSON object.",
                '{"word": "ping", "task": "return {\\"ok\\": true}"}',
            )
            elapsed_ms = int((time.monotonic() - t0) * 1000)
            return {
                "ok": True,
                "model": s.llm_model,
                "base_url": s.llm_base_url,
                "latency_ms": elapsed_ms,
                "tokens": resp.usage.total_tokens,
                "message": f"连接成功（耗时 {elapsed_ms} ms）",
            }
        except LLMError as exc:
            raise StudioError(f"大模型连接测试失败：{exc}") from exc
        finally:
            if owns_client and hasattr(client, "close"):
                client.close()

    def upload_csv(self, filename: str, content: str) -> dict[str, Any]:
        safe_name = Path(filename or "uploaded.csv").name.strip()
        if not safe_name.lower().endswith(".csv"):
            safe_name = f"{safe_name}.csv"
        uploads_dir = self.settings.runs_root / "_uploads"
        uploads_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        dest = uploads_dir / f"{stamp}_{safe_name}"
        dest.write_text(content, encoding="utf-8")
        match = _DATE_PAT.search(safe_name)
        return {
            "path": str(dest),
            "filename": safe_name,
            "inferred_batch": match.group(1) if match else "",
        }

    def pick_file(self, kind: str = "csv") -> dict[str, str]:
        if not tkinter_available():
            raise StudioError("当前环境不支持原生文件对话框，请直接拖拽或点击上传文件。")
        env = dict(os.environ)
        tcl_root = Path(sys.base_prefix) / "tcl"
        if (tcl_root / "tcl8.6" / "init.tcl").is_file():
            env.setdefault("TCL_LIBRARY", str(tcl_root / "tcl8.6"))
            env.setdefault("TK_LIBRARY", str(tcl_root / "tk8.6"))
        env["PYTHONUTF8"] = "1"
        helper = (
            "import json, sys, tkinter as tk\n"
            "from tkinter import filedialog\n"
            "kind, initial = sys.argv[1], sys.argv[2]\n"
            "root = tk.Tk()\n"
            "root.withdraw()\n"
            "root.attributes('-topmost', True)\n"
            "try:\n"
            "    if kind == 'dir':\n"
            "        chosen = filedialog.askdirectory(parent=root, title='选择数据目录', initialdir=initial)\n"
            "    else:\n"
            "        chosen = filedialog.askopenfilename(parent=root, title='选择 CSV 文件', filetypes=[('CSV 文件', '*.csv'), ('所有文件', '*.*')])\n"
            "finally:\n"
            "    root.destroy()\n"
            "print(json.dumps({'path': chosen or ''}, ensure_ascii=False))\n"
        )
        try:
            cmd = (
                [sys.executable, "--pick-file-helper", kind, str(self.settings.home)]
                if getattr(sys, "frozen", False)
                else [sys.executable, "-c", helper, kind, str(self.settings.home)]
            )
            proc = subprocess.run(
                cmd,
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                env=env,
                timeout=120,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise StudioError(f"无法打开原生文件对话框，请改用「上传」：{exc}") from exc
        if proc.returncode != 0:
            raise StudioError("原生文件对话框未能打开，请直接使用左侧「上传」按钮或拖拽 CSV。")
        for line in reversed(proc.stdout.splitlines()):
            if line.strip().startswith("{"):
                try:
                    data = json.loads(line)
                    return {"path": str(data.get("path") or "")}
                except ValueError:
                    break
        return {"path": ""}

    def open_path(self, target: str) -> dict[str, str]:
        if not target:
            raise StudioError("目标路径不能为空。")
        resolved = Path(target).expanduser().resolve()
        home_resolved = self.settings.home.resolve()
        try:
            resolved.relative_to(home_resolved)
        except ValueError as exc:
            raise StudioError("仅允许打开当前数据目录内的文件或文件夹。") from exc
        if not resolved.exists():
            raise StudioError(f"路径不存在：{resolved}")
        if sys.platform.startswith("win"):
            os.startfile(str(resolved))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(resolved)])
        else:
            subprocess.Popen(["xdg-open", str(resolved)])
        return {"opened": str(resolved)}

    def _effective_settings(self, payload: dict[str, Any]) -> Settings:
        max_chars = payload.get("max_example_chars")
        if max_chars in (None, ""):
            return self.settings
        try:
            parsed = max(80, min(600, int(max_chars)))
        except (TypeError, ValueError) as exc:
            raise StudioError("max_example_chars 必须是整数。") from exc
        return dataclasses.replace(self.settings, max_example_chars=parsed)

    def start_weekly(self, payload: dict[str, Any]) -> dict[str, Any]:
        cet = str(payload.get("cet") or "").strip()
        collins = str(payload.get("collins") or "").strip()
        if not cet or not collins:
            raise StudioError("请先选择四六级 CSV 和科林斯 CSV。")
        cet_path = Path(cet)
        collins_path = Path(collins)
        if not cet_path.is_file() or not collins_path.is_file():
            raise StudioError("指定的 CSV 文件不存在，请重新选择。")
        batch_input = str(payload.get("batch") or "").strip() or None
        try:
            batch = infer_batch(cet_path, collins_path, batch_input)
        except ValueError as exc:
            raise StudioError(str(exc)) from exc

        concurrency = max(1, min(20, int(payload.get("concurrency") or 10)))
        request = WeeklyRequest(
            cet=str(cet_path),
            collins=str(collins_path),
            batch=batch,
            merge=bool(payload.get("merge", False)),
            no_review=bool(payload.get("no_review", False)),
            concurrency=concurrency,
        )
        run_settings = self._effective_settings(payload)

        def worker(job_id: int) -> dict[str, Any]:
            service = WeeklyPipelineService(run_settings, client=self.llm_client)
            res: WeeklyResult = service.run(
                request,
                progress=lambda evt: self._append_job_event(job_id, evt),
            )
            return res.public_summary()

        return self._start_job(kind="制卡", batch=batch, worker=worker)

    def resume_weekly(self, payload: dict[str, Any]) -> dict[str, Any]:
        batch = str(payload.get("batch") or "").strip()
        if not batch:
            raise StudioError("请先选择或输入要继续的批次号。")
        request = WeeklyRequest(
            batch=batch,
            merge=bool(payload.get("merge", False)),
            resume=True,
        )
        run_settings = self._effective_settings(payload)

        def worker(job_id: int) -> dict[str, Any]:
            service = WeeklyPipelineService(run_settings, client=self.llm_client)
            res: WeeklyResult = service.run(
                request,
                progress=lambda evt: self._append_job_event(job_id, evt),
            )
            return res.public_summary()

        return self._start_job(kind="继续生成", batch=batch, worker=worker)

    def get_batch_artifacts(self, batch: str) -> dict[str, Any]:
        s = self.settings
        out_path = cards_output_path(s, batch)
        runs_dir = s.runs_dir(batch)
        report_md = runs_dir / "report.md"
        rev_file = review_path(s, batch)
        pending_count = 0
        if rev_file.is_file():
            try:
                pending_count = len(pending_items(load_review(rev_file)))
            except (OSError, ValueError):
                pass
        return {
            "batch": batch,
            "pending_review": pending_count,
            "output_path": str(out_path) if out_path.is_file() else "",
            "output_dir": str(out_path.parent) if out_path.parent.is_dir() else "",
            "cards": _parse_cards_txt(out_path),
            "report_path": str(report_md) if report_md.is_file() else "",
            "report_md": report_md.read_text(encoding="utf-8") if report_md.is_file() else "",
            "summary": _read_json_if_exists(runs_dir / "run_summary.json"),
            "manifest": _read_json_if_exists(runs_dir / "export_manifest.json"),
        }

    def get_review_batch(self, batch: str) -> dict[str, Any]:
        rev_file = review_path(self.settings, batch)
        if not rev_file.is_file():
            raise StudioError(f"批次 {batch} 没有复核队列文件。", status=HTTPStatus.NOT_FOUND)
        review = load_review(rev_file)
        accepted_path = self.settings.accepted_path(batch)
        accepted = (
            read_model(accepted_path, AcceptedFile)
            if accepted_path.is_file()
            else AcceptedFile(batch=batch, cards=[])
        )
        cards_by_word: dict[str, list[dict[str, Any]]] = {}
        for card in accepted.cards:
            cards_by_word.setdefault(card.word.lower(), []).append(card.model_dump())

        items_out: list[dict[str, Any]] = []
        for item in review.items:
            reason_items = [
                {
                    "code": code,
                    "label": REVIEW_REASON_LABELS.get(code, "需要人工确认"),
                }
                for code in dict.fromkeys(item.reasons)
            ]
            candidates_out = []
            for c in item.candidates:
                c_dict = c.model_dump()
                c_dict["en_highlight_html"] = _highlight_html(c.en, item.word)
                candidates_out.append(c_dict)

            items_out.append(
                {
                    "word": item.word,
                    "status": item.status,
                    "reasons": reason_items,
                    "draft": item.draft.model_dump(),
                    "candidates": candidates_out,
                    "senses": [s.model_dump() for s in item.senses],
                    "previous": [p.model_dump() for p in item.previous],
                    "decision": item.decision.model_dump() if item.decision else None,
                    "accepted_cards": cards_by_word.get(item.word.lower(), []),
                }
            )

        pending_cnt = sum(1 for it in review.items if it.decision is None)
        return {
            "batch": review.batch,
            "model": review.model,
            "prompt_version": review.prompt_version,
            "auto_accepted": list(review.auto_accepted),
            "counts": {
                "total": len(review.items),
                "pending": pending_cnt,
                "done": len(review.items) - pending_cnt,
            },
            "items": items_out,
        }

    def decide_review(self, batch: str, payload: dict[str, Any]) -> dict[str, Any]:
        word = str(payload.get("word") or "").strip()
        action = str(payload.get("action") or "").strip()
        if not word or not action:
            raise StudioError("必须提供 word 和 action。")

        rev_svc = ReviewService(self.settings)
        rev_file = rev_svc.review_path(batch)
        if not rev_file.is_file():
            raise StudioError(f"批次 {batch} 缺少 review.json。", status=HTTPStatus.NOT_FOUND)
        runs_dir = self.settings.runs_dir(batch)
        review = rev_svc.load_review(batch)
        drafts = read_model(runs_dir / "drafts.json", DraftsFile)
        candidates = read_model(runs_dir / "candidates.json", CandidatesFile)
        accepted = read_model(self.settings.accepted_path(batch), AcceptedFile)
        queue = rev_svc.deferred_repo.load()

        target = next(
            (it for it in review.items if it.word.strip().lower() == word.lower()),
            None,
        )
        if target is None:
            raise StudioError(f"待审核队列中未找到单词：{word}", status=HTTPStatus.NOT_FOUND)

        decision = ReviewDecision(
            action=action,  # type: ignore[arg-type]
            primary_example_id=payload.get("primary_example_id") or None,
            primary_meaning=payload.get("primary_meaning") or None,
            supplement_example_id=payload.get("supplement_example_id") or None,
            supplement_meaning=payload.get("supplement_meaning") or None,
            drop_supplement=bool(payload.get("drop_supplement", False)),
            comment=str(payload.get("comment") or ""),
            decided_at=_now_iso(),
        )
        try:
            cards, warnings = rev_svc.decide_and_save(
                batch=batch,
                item=target,
                review=review,
                drafts=drafts,
                candidates=candidates,
                accepted=accepted,
                queue=queue,
                decision=decision,
            )
        except ReviewError as exc:
            raise StudioError(str(exc)) from exc

        return {
            "word": target.word,
            "action": action,
            "warnings": warnings,
            "cards": [c.model_dump() for c in cards],
            "review": self.get_review_batch(batch),
        }

    def preview_card(self, payload: dict[str, Any]) -> dict[str, Any]:
        word = str(payload.get("word") or "").strip()
        meaning = str(payload.get("meaning") or "").strip()
        english = str(payload.get("english") or "").strip()
        translation = str(payload.get("translation") or "").strip()
        mode = str(payload.get("mode") or "primary")
        uncommon = bool(payload.get("uncommon_sense", False))
        max_chars = int(payload.get("max_chars") or self.settings.max_example_chars)

        if not word:
            raise StudioError("preview-card 需要提供 word。")
        builder = CardBuilder(max_chars=max_chars)
        if mode == "fallback" or not english:
            line = builder.build_fallback(
                card_id=f"preview:{word}:fallback",
                word=word,
                meaning=meaning or "【释义待补】",
            )
            return {
                "ok": True,
                "front_html": line.front,
                "back_html": line.back,
                "front_en_plain": line.front_en_plain,
                "warning": "" if mode == "fallback" else "暂无例句，显示兜底预览",
            }
        line = builder.build_card(
            card_id=f"preview:{word}:{mode}",
            card_type=mode,
            word=word,
            english=english,
            translation=translation,
            meaning=meaning or "【释义待补】",
            uncommon_sense=uncommon,
        )
        if line is None:
            return {
                "ok": False,
                "front_html": _highlight_html(english, word),
                "back_html": f"{word}:{builder.normalize_meaning(meaning)}.",
                "front_en_plain": english,
                "warning": f"按 {max_chars} 字符截断后未匹配到目标生词！",
            }
        return {
            "ok": True,
            "front_html": line.front,
            "back_html": line.back,
            "front_en_plain": line.front_en_plain,
            "warning": "",
        }

    def corpus_inspect(self) -> dict[str, Any]:
        try:
            report = CorpusService(self.settings).inspect()
        except CorpusError as exc:
            raise StudioError(str(exc)) from exc
        return report.to_dict()

    def corpus_build(self) -> dict[str, Any]:
        def worker(_job_id: int) -> dict[str, Any]:
            report = CorpusService(self.settings).build()
            return report.to_dict()

        return self._start_job(kind="编译本地词库", batch="corpus", worker=worker)

    def lookup_word(self, word: str) -> dict[str, Any]:
        clean = word.strip()
        if not clean:
            raise StudioError("请输入要查询的单词。")
        try:
            return CorpusService(self.settings).lookup(clean).to_dict()
        except CorpusError as exc:
            raise StudioError(str(exc)) from exc

    def notebook_list(self, status: str | None = None) -> dict[str, Any]:
        repo = NotebookRepository(self.settings)
        entries = repo.list_entries(status or None)  # type: ignore[arg-type]
        return {
            "stats": repo.stats(),
            "words": [entry.model_dump() for entry in entries],
        }

    def notebook_add(self, words: list[str]) -> dict[str, Any]:
        clean = [w.strip() for w in words if w and w.strip()]
        if not clean:
            raise StudioError("请至少输入一个有效单词。")
        added, existing = NotebookRepository(self.settings).add(clean)
        return {
            "added": added,
            "existing": existing,
            **self.notebook_list(),
        }

    def notebook_remove(self, words: list[str]) -> dict[str, Any]:
        clean = [w.strip() for w in words if w and w.strip()]
        if not clean:
            raise StudioError("请指定要移除的单词。")
        removed = NotebookRepository(self.settings).remove(clean)
        return {
            "removed": removed,
            **self.notebook_list(),
        }

    def notebook_process(self, payload: dict[str, Any]) -> dict[str, Any]:
        batch = str(payload.get("batch") or "").strip() or None
        concurrency = max(1, min(20, int(payload.get("concurrency") or 10)))
        force = bool(payload.get("force", False))
        no_review = bool(payload.get("no_review", False))
        resume = bool(payload.get("resume", False))
        retry_failed = bool(payload.get("retry_failed", False))

        def worker(_job_id: int) -> dict[str, Any]:
            res = process_notebook(
                self.settings,
                batch=batch,
                force=force,
                no_review=no_review,
                resume=resume,
                retry_failed=retry_failed,
                concurrency=concurrency,
                client=self.llm_client,
            )
            return res.to_dict()

        return self._start_job(kind="处理生词本", batch=batch or "", worker=worker)

    def words_import(self, payload: dict[str, Any]) -> dict[str, Any]:
        csv_path_str = str(payload.get("csv") or "").strip()
        if not csv_path_str:
            raise StudioError("请先选择或上传纯单词 CSV 文件。")
        csv_path = Path(csv_path_str)
        if not csv_path.is_file():
            raise StudioError(f"纯单词 CSV 不存在：{csv_path}")
        batch_input = str(payload.get("batch") or "").strip() or None
        try:
            batch = infer_batch_from_path(csv_path, batch_input)
        except WordListError as exc:
            raise StudioError(str(exc)) from exc
        concurrency = max(1, min(20, int(payload.get("concurrency") or 10)))
        no_review = bool(payload.get("no_review", False))
        force = bool(payload.get("force", False))

        def worker(_job_id: int) -> dict[str, Any]:
            res = import_words_csv(
                self.settings,
                csv_path,
                batch=batch,
                concurrency=concurrency,
                no_review=no_review,
                force=force,
                client=self.llm_client,
            )
            data = res.process.to_dict()
            data["added"] = res.added
            data["existing"] = res.existing
            return data

        return self._start_job(kind="纯单词表制卡", batch=batch, worker=worker)

    def exports_list(self) -> list[dict[str, Any]]:
        return ExportService(self.settings).list_exports()

    def exports_merge(self, batch: str, *, dry_run: bool = False) -> dict[str, Any]:
        try:
            return ExportService(self.settings).merge(batch, dry_run=dry_run)
        except ExportError as exc:
            raise StudioError(str(exc)) from exc

    def master_list(self, query: str = "") -> dict[str, Any]:
        records = load_master(self.settings.master_path)
        q = query.strip().lower()
        if q:
            records = [
                r
                for r in records
                if q in r.word.lower()
                or q in r.meaning.lower()
                or q in r.front_en.lower()
                or q in r.batch.lower()
            ]
        total = len(records)
        return {
            "total": total,
            "records": [r.model_dump() for r in reversed(records[-500:])],
        }

    def deferred_list(self) -> dict[str, Any]:
        queue = DeferredQueueRepository(self.settings.deferred_path).load()
        return {
            "total": len(queue.words),
            "words": [entry.model_dump() for entry in queue.words],
        }


def _make_handler(controller: StudioController):
    static_files = {
        "/": ("index.html", "text/html; charset=utf-8"),
        "/index.html": ("index.html", "text/html; charset=utf-8"),
        "/styles.css": ("styles.css", "text/css; charset=utf-8"),
        "/app.js": ("app.js", "application/javascript; charset=utf-8"),
    }

    class StudioHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send_json(self, data: Any, status: int = HTTPStatus.OK) -> None:
            raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def _send_static(self, filename: str, content_type: str) -> None:
            target = WEB_UI_DIR / filename
            if not target.is_file():
                self._send_json({"error": f"缺少前端资源：{filename}"}, HTTPStatus.NOT_FOUND)
                return
            raw = target.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def _read_json_body(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length") or 0)
            if length == 0:
                return {}
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise StudioError(f"请求 JSON 格式无效：{exc}") from exc
            if not isinstance(data, dict):
                raise StudioError("请求体必须是 JSON 对象。")
            return data

        def _dispatch(self, method: str) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            query = urllib.parse.parse_qs(parsed.query)

            if method == "GET" and path in static_files:
                fname, ctype = static_files[path]
                self._send_static(fname, ctype)
                return

            try:
                if method == "GET":
                    if path == "/api/bootstrap":
                        self._send_json(controller.bootstrap())
                        return
                    if path == "/api/doctor":
                        self._send_json(controller.doctor())
                        return
                    if path == "/api/jobs/current":
                        self._send_json(controller._job_snapshot())
                        return
                    if path == "/api/corpus/status":
                        self._send_json(controller.corpus_status())
                        return
                    if path == "/api/lookup":
                        word = (query.get("word") or [""])[0]
                        self._send_json(controller.lookup_word(word))
                        return
                    if path == "/api/notebook":
                        status = (query.get("status") or [""])[0] or None
                        self._send_json(controller.notebook_list(status))
                        return
                    if path == "/api/exports":
                        self._send_json({"exports": controller.exports_list()})
                        return
                    if path == "/api/master":
                        q = (query.get("q") or [""])[0]
                        self._send_json(controller.master_list(q))
                        return
                    if path == "/api/deferred":
                        self._send_json(controller.deferred_list())
                        return
                    m_art = re.fullmatch(r"/api/batches/([^/]+)/artifacts", path)
                    if m_art:
                        batch = urllib.parse.unquote(m_art.group(1))
                        self._send_json(controller.get_batch_artifacts(batch))
                        return
                    m_rev = re.fullmatch(r"/api/review/([^/]+)", path)
                    if m_rev:
                        batch = urllib.parse.unquote(m_rev.group(1))
                        self._send_json(controller.get_review_batch(batch))
                        return

                elif method == "POST":
                    body = self._read_json_body()
                    if path == "/api/home/init":
                        self._send_json(controller.init_home())
                        return
                    if path == "/api/home/switch":
                        self._send_json(
                            controller.switch_home(
                                str(body.get("home") or ""),
                                initialize=bool(body.get("initialize", True)),
                            )
                        )
                        return
                    if path == "/api/settings/save":
                        self._send_json(controller.save_settings(body))
                        return
                    if path == "/api/settings/test-llm":
                        self._send_json(controller.test_llm())
                        return
                    if path == "/api/upload-csv":
                        self._send_json(
                            controller.upload_csv(
                                str(body.get("filename") or "input.csv"),
                                str(body.get("content") or ""),
                            )
                        )
                        return
                    if path == "/api/pick-file":
                        self._send_json(controller.pick_file(str(body.get("kind") or "csv")))
                        return
                    if path == "/api/open-path":
                        self._send_json(controller.open_path(str(body.get("path") or "")))
                        return
                    if path == "/api/jobs/reset":
                        self._send_json(controller.reset_job())
                        return
                    if path == "/api/weekly/start":
                        self._send_json(controller.start_weekly(body))
                        return
                    if path == "/api/weekly/resume":
                        self._send_json(controller.resume_weekly(body))
                        return
                    if path == "/api/preview-card":
                        self._send_json(controller.preview_card(body))
                        return
                    if path == "/api/corpus/inspect":
                        self._send_json(controller.corpus_inspect())
                        return
                    if path == "/api/corpus/build":
                        self._send_json(controller.corpus_build())
                        return
                    if path == "/api/notebook/add":
                        raw_words = body.get("words") or []
                        if isinstance(raw_words, str):
                            raw_words = re.split(r"[\s,;，；]+", raw_words)
                        self._send_json(controller.notebook_add(list(raw_words)))
                        return
                    if path == "/api/notebook/remove":
                        raw_words = body.get("words") or []
                        self._send_json(controller.notebook_remove(list(raw_words)))
                        return
                    if path == "/api/notebook/process":
                        self._send_json(controller.notebook_process(body))
                        return
                    if path == "/api/words/import":
                        self._send_json(controller.words_import(body))
                        return
                    m_dec = re.fullmatch(r"/api/review/([^/]+)/decide", path)
                    if m_dec:
                        batch = urllib.parse.unquote(m_dec.group(1))
                        self._send_json(controller.decide_review(batch, body))
                        return
                    m_mrg = re.fullmatch(r"/api/exports/([^/]+)/merge", path)
                    if m_mrg:
                        batch = urllib.parse.unquote(m_mrg.group(1))
                        self._send_json(
                            controller.exports_merge(
                                batch, dry_run=bool(body.get("dry_run", False))
                            )
                        )
                        return

                self._send_json({"error": f"未知接口：{method} {path}"}, HTTPStatus.NOT_FOUND)
            except StudioError as exc:
                self._send_json({"error": str(exc)}, exc.status)
            except (CorpusError, NotebookError, ExportError, ValueError, OSError) as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
            except Exception as exc:  # noqa: BLE001
                self._send_json({"error": f"服务器内部错误：{exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)

        def do_GET(self) -> None:
            self._dispatch("GET")

        def do_POST(self) -> None:
            self._dispatch("POST")

    return StudioHandler


class AnkiAutoWebServer:
    """Embedded HTTP server hosting the Anki Auto Studio frontend and REST API."""

    def __init__(
        self,
        settings: Settings,
        *,
        host: str = "127.0.0.1",
        port: int = 0,
        llm_client: LLMClient | None = None,
        demo_context: dict[str, Any] | None = None,
    ) -> None:
        self.controller = StudioController(
            settings, llm_client=llm_client, demo_context=demo_context
        )
        self._httpd = ThreadingHTTPServer((host, port), _make_handler(self.controller))
        self.host = host
        self.port = int(self._httpd.server_address[1])
        self._thread: threading.Thread | None = None

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def start_background(self) -> str:
        if self._thread is None:
            self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
            self._thread.start()
        return self.url

    def serve_forever(self) -> None:
        self._httpd.serve_forever()

    def shutdown(self) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()


def run_web_studio(
    settings: Settings | None = None,
    *,
    host: str = "127.0.0.1",
    port: int = 0,
    open_browser: bool = True,
    demo_context: dict[str, Any] | None = None,
) -> None:
    resolved = settings or Settings.for_home(resolve_home())
    server = AnkiAutoWebServer(
        resolved, host=host, port=port, demo_context=demo_context
    )
    print(f"Anki Auto Studio 已启动：{server.url}")
    print(f"当前数据目录：{resolved.home}")
    print("按 Ctrl+C 停止服务。")
    if open_browser:
        threading.Timer(0.35, lambda: webbrowser.open(server.url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n正在关闭 Anki Auto Studio…")
    finally:
        server.shutdown()


def _run_pick_file_helper(kind: str, initial_dir: str) -> None:
    import tkinter as tk
    from tkinter import filedialog

    tcl_root = Path(sys.base_prefix) / "tcl"
    if (tcl_root / "tcl8.6" / "init.tcl").is_file():
        os.environ.setdefault("TCL_LIBRARY", str(tcl_root / "tcl8.6"))
        os.environ.setdefault("TK_LIBRARY", str(tcl_root / "tk8.6"))

    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        if kind == "dir":
            chosen = filedialog.askdirectory(
                parent=root, title="选择数据目录", initialdir=initial_dir
            )
        else:
            chosen = filedialog.askopenfilename(
                parent=root,
                title="选择 CSV 文件",
                filetypes=[("CSV 文件", "*.csv"), ("所有文件", "*.*")],
            )
    finally:
        root.destroy()
    print(json.dumps({"path": chosen or ""}, ensure_ascii=False))


def main(argv: list[str] | None = None) -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(
        prog="anki-auto-studio", description="Anki Auto 现代网页工作台"
    )
    parser.add_argument("--home", help="数据目录；默认仓库根或平台用户数据目录")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址，默认 127.0.0.1")
    parser.add_argument("--port", type=int, default=0, help="监听端口，0 为自动分配")
    parser.add_argument(
        "--no-browser", action="store_true", help="启动后不自动打开浏览器"
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="使用内置 3 词演示批次启动（无需 API 密钥）",
    )
    parser.add_argument(
        "--pick-file-helper",
        nargs=2,
        metavar=("KIND", "INITIAL_DIR"),
        help=argparse.SUPPRESS,
    )
    args = parser.parse_args(argv)
    if args.pick_file_helper:
        _run_pick_file_helper(args.pick_file_helper[0], args.pick_file_helper[1])
        return

    demo_context = None
    if args.demo:
        from .studio_demo import prepare_demo_workspace

        settings, demo_context = prepare_demo_workspace()
    else:
        settings = Settings.for_home(resolve_home(args.home))
    run_web_studio(
        settings,
        host=args.host,
        port=args.port,
        open_browser=not args.no_browser,
        demo_context=demo_context,
    )


if __name__ == "__main__":
    main()
