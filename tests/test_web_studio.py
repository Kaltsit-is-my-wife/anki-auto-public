"""Integration tests for the Anki Auto Studio web server and REST API."""

from __future__ import annotations

import json
import sqlite3
import urllib.error
import urllib.request
from pathlib import Path
from time import monotonic, sleep

import pytest

from anki_auto.cli.parser import build_parser
from anki_auto.config import Settings
from anki_auto.corpus.models import entry_hash, normalize_word
from anki_auto.corpus.store import create_schema
from anki_auto.llm_client import MockLLMClient
from anki_auto.studio_demo import DEMO_BATCH, prepare_demo_workspace
from anki_auto.web_server import AnkiAutoWebServer

BATCH = "2026-12-12"


def _settings(tmp_path: Path) -> Settings:
    home = tmp_path / "home"
    (home / "data" / "master").mkdir(parents=True)
    (home / "data" / "master" / "master.csv").write_text(
        "word,batch,type,meaning,front_en,translation,source_file\n",
        encoding="utf-8",
    )
    return Settings.for_home(home)


def _req(url: str, method: str = "GET", payload: dict | None = None) -> tuple[int, dict | str]:
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=10) as resp:
            raw = resp.read().decode("utf-8")
            ctype = resp.headers.get("Content-Type", "")
            return resp.status, json.loads(raw) if "application/json" in ctype else raw
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        return exc.code, json.loads(raw)


def _mock_decision(payload: dict) -> dict:
    word = payload["word"]
    ex_id = payload["candidates"][0]["example_id"]
    if word == "coherent":
        return {
            "word": word,
            "recommendation": "create",
            "primary": {
                "example_id": ex_id,
                "meaning": "adj. 连贯的",
                "confidence": "medium",
                "needs_review": True,
                "reason": "需要确认语境",
            },
            "supplement": {"action": "none"},
        }
    return {
        "word": word,
        "recommendation": "create",
        "primary": {
            "example_id": ex_id,
            "meaning": "v. 分配",
            "confidence": "high",
            "needs_review": False,
            "reason": "清晰匹配",
        },
        "supplement": {"action": "none"},
    }


def _wait_job(base_url: str) -> dict:
    deadline = monotonic() + 10.0
    while monotonic() < deadline:
        code, job = _req(f"{base_url}/api/jobs/current")
        assert code == 200
        if not job["running"]:
            return job
        sleep(0.05)
    pytest.fail("Background studio job timed out")


def test_studio_cli_parser():
    parser = build_parser()
    args = parser.parse_args(["studio", "--port", "8123", "--no-browser", "--demo"])
    assert args.port == 8123
    assert args.no_browser is True
    assert args.demo is True
    alias_args = parser.parse_args(["web"])
    assert alias_args.command == "web"


def test_manifest_includes_web_ui_assets():
    manifest = (Path(__file__).resolve().parents[1] / "MANIFEST.in").read_text(encoding="utf-8")
    assert "recursive-include src/anki_auto/web_ui *" in manifest


def test_studio_builtin_demo_workspace_end_to_end(tmp_path: Path):
    settings, demo_ctx = prepare_demo_workspace(tmp_path / "demo_root")
    assert demo_ctx["batch"] == DEMO_BATCH

    server = AnkiAutoWebServer(settings, port=0, demo_context=demo_ctx)
    url = server.start_background()
    try:
        code_boot, boot = _req(f"{url}/api/bootstrap")
        assert code_boot == 200
        assert boot["demo"]["batch"] == DEMO_BATCH

        code_rev, rev = _req(f"{url}/api/review/{DEMO_BATCH}")
        assert code_rev == 200 and rev["counts"]["pending"] == 3
        for item in rev["items"]:
            code_dec, _ = _req(
                f"{url}/api/review/{DEMO_BATCH}/decide",
                "POST",
                {"word": item["word"], "action": "approve"},
            )
            assert code_dec == 200

        code_res, _ = _req(f"{url}/api/weekly/resume", "POST", {"batch": DEMO_BATCH})
        assert code_res == 200
        job = _wait_job(url)
        assert job["status"] == "completed"
        assert job["result"]["cards"] == 3

        code_art, art = _req(f"{url}/api/batches/{DEMO_BATCH}/artifacts")
        assert code_art == 200 and len(art["cards"]) == 3
    finally:
        server.shutdown()


def test_studio_static_settings_and_security(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    settings = _settings(tmp_path)
    mock_client = MockLLMClient({}, default={"ok": True})
    server = AnkiAutoWebServer(settings, port=0, llm_client=mock_client)
    url = server.start_background()
    try:
        status_html, html = _req(f"{url}/")
        assert status_html == 200 and "Anki Auto" in html
        status_css, css = _req(f"{url}/styles.css")
        assert status_css == 200 and "--primary" in css
        status_js, js = _req(f"{url}/app.js")
        assert status_js == 200 and "refreshBootstrap" in js

        code_boot, boot = _req(f"{url}/api/bootstrap")
        assert code_boot == 200
        assert boot["home"] == str(settings.home)
        assert boot["settings"]["llm_api_key_set"] is False

        secret = "sk-test-secret-998877"
        code_save, saved = _req(
            f"{url}/api/settings/save",
            method="POST",
            payload={
                "llm_base_url": "https://api.deepseek.com",
                "llm_api_key": secret,
                "llm_model": "deepseek-flash",
                "max_example_chars": 220,
            },
        )
        assert code_save == 200
        assert saved["settings"]["llm_api_key_set"] is True
        assert secret not in json.dumps(saved)
        assert secret in (settings.home / ".env").read_text(encoding="utf-8")

        code_ping, ping = _req(f"{url}/api/settings/test-llm", method="POST", payload={})
        assert code_ping == 200 and ping["ok"] is True

        # Path traversal outside home must be rejected
        code_open, err_open = _req(
            f"{url}/api/open-path",
            method="POST",
            payload={"path": str(tmp_path.parent)},
        )
        assert code_open == 400 and "数据目录" in err_open["error"]
    finally:
        monkeypatch.delenv("LLM_API_KEY", raising=False)
        server.shutdown()


def test_studio_weekly_review_export_notebook_and_lookup(tmp_path: Path):
    settings = _settings(tmp_path)
    # Seed a tiny corpus SQLite so lookup also works end-to-end
    settings.corpus_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(settings.corpus_path)
    create_schema(conn)
    cet_html = (
        '<div class="lj_item" media_title="2020年六级">'
        '<p class="line">A <hl>coherent</hl> plan helps everyone.</p>'
        '<p class="exp">条理清晰的计划有助于所有人。</p></div>'
    )
    conn.execute(
        "INSERT INTO dictionaries(dict_id, display_name, format, priority, "
        "enabled, source_hash, entry_count, parser_version, built_at) "
        "VALUES(?,?,?,?,?,?,?,?,?)",
        ("cet", "CET", "eudic", 10, 1, "sha", 1, "test", "now"),
    )
    conn.execute(
        "INSERT INTO entries(dict_id, word, word_norm, entry_html, entry_hash) VALUES(?,?,?,?,?)",
        ("cet", "coherent", normalize_word("coherent"), cet_html, entry_hash(cet_html)),
    )
    conn.commit()
    conn.close()

    mock_client = MockLLMClient(_mock_decision)
    server = AnkiAutoWebServer(settings, port=0, llm_client=mock_client)
    url = server.start_background()
    try:
        # 1. Upload two CSVs
        cet_csv = (
            "#,单词,释义\n"
            '1,allocate,"media_title=""2020年六级""> Cities must allocate resources wisely. 城市必须明智分配资源。"\n'
            '2,coherent,"media_title=""2020年六级""> A coherent plan connects evidence. 条理清晰的计划串联证据。"\n'
        )
        collins_csv = (
            "#,单词,释义\n"
            '1,allocate,"allocate 1 [VERB] 分配"\n'
            '2,coherent,"coherent 1 [ADJ] 连贯的"\n'
        )
        c1, up1 = _req(f"{url}/api/upload-csv", "POST", {"filename": f"cet_{BATCH}.csv", "content": cet_csv})
        c2, up2 = _req(f"{url}/api/upload-csv", "POST", {"filename": f"collins_{BATCH}.csv", "content": collins_csv})
        assert c1 == 200 and c2 == 200
        assert up1["inferred_batch"] == BATCH

        # 2. Preview card API
        c_prev, prev = _req(
            f"{url}/api/preview-card",
            "POST",
            {
                "word": "coherent",
                "meaning": "adj. 连贯的",
                "english": "A coherent plan connects evidence.",
                "translation": "条理清晰的计划串联证据。",
            },
        )
        assert c_prev == 200 and prev["ok"] is True
        assert "<span style='color:blue'><b>coherent</b></span>" in prev["front_html"]

        # 3. Start weekly -> pauses at review_pending
        c_st, _ = _req(
            f"{url}/api/weekly/start",
            "POST",
            {"cet": up1["path"], "collins": up2["path"], "batch": BATCH},
        )
        assert c_st == 200
        job1 = _wait_job(url)
        assert job1["status"] == "review_pending"

        # 4. Fetch review items and decide all pending items (approve + change)
        c_rv, rv = _req(f"{url}/api/review/{BATCH}")
        assert c_rv == 200 and rv["counts"]["pending"] >= 1
        words_pending = [it["word"] for it in rv["items"] if it["status"] == "pending"]
        assert "coherent" in words_pending

        for word in words_pending:
            if word == "coherent":
                c_dec, dec = _req(
                    f"{url}/api/review/{BATCH}/decide",
                    "POST",
                    {
                        "word": "coherent",
                        "action": "change",
                        "primary_example_id": "ex_0001",
                        "primary_meaning": "adj. 人工修改为条理清晰的",
                    },
                )
            else:
                c_dec, dec = _req(
                    f"{url}/api/review/{BATCH}/decide",
                    "POST",
                    {"word": word, "action": "approve"},
                )
            assert c_dec == 200
        assert dec["review"]["counts"]["pending"] == 0

        # 5. Resume weekly -> builds & verifies 2 cards
        c_res, _ = _req(f"{url}/api/weekly/resume", "POST", {"batch": BATCH})
        assert c_res == 200
        job2 = _wait_job(url)
        assert job2["status"] == "completed"
        assert job2["result"]["cards"] == 2

        # 6. Artifacts, exports, dry-run merge, real merge, master, deferred
        c_art, art = _req(f"{url}/api/batches/{BATCH}/artifacts")
        assert c_art == 200 and len(art["cards"]) == 2
        assert art.get("report_md")

        c_exp, exp = _req(f"{url}/api/exports")
        assert c_exp == 200 and exp["exports"][0]["status"] == "exported"

        c_dry, dry = _req(f"{url}/api/exports/{BATCH}/merge", "POST", {"dry_run": True})
        assert c_dry == 200 and dry["master_total_after"] == 2

        c_mrg, mrg = _req(f"{url}/api/exports/{BATCH}/merge", "POST", {"dry_run": False})
        assert c_mrg == 200 and mrg["master_records_for_batch"] == 2

        c_mst, mst = _req(f"{url}/api/master?q=coherent")
        assert c_mst == 200 and mst["total"] == 1

        # 7. Notebook & Lookup & Deferred
        c_nb, nb = _req(f"{url}/api/notebook/add", "POST", {"words": ["coherent", "metric"]})
        assert c_nb == 200 and nb["stats"]["pending"] == 2
        c_lkp, lkp = _req(f"{url}/api/lookup?word=coherent")
        assert c_lkp == 200 and lkp["found"] is True
        c_def, dfr = _req(f"{url}/api/deferred")
        assert c_def == 200 and dfr["total"] == 0
    finally:
        server.shutdown()
