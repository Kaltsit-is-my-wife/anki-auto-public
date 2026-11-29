from __future__ import annotations

import json
import os
import sys

from ... import __version__
from ...config import Settings
from ...llm_decision import PROMPT_VERSION
from ..helpers import tkinter_available


def cmd_doctor(args, settings: Settings) -> int:
    home_exists = settings.home.is_dir()
    home_writable = home_exists and os.access(settings.home, os.W_OK)
    prompt_exists = (settings.prompts_root / f"{PROMPT_VERSION}.md").exists()
    master_exists = settings.master_path.exists()
    api_configured = bool(settings.llm_api_key)
    checks = [
        ("python", sys.version.split()[0], True),
        ("package", __version__, True),
        ("home", str(settings.home), home_exists and home_writable),
        ("prompts", str(settings.prompts_root), prompt_exists),
        ("master", str(settings.master_path), master_exists),
        ("llm_api_key", "configured" if api_configured else "missing", api_configured),
        ("tkinter", "available" if tkinter_available() else "missing", True),
    ]
    ok = home_exists and home_writable and prompt_exists
    if getattr(args, "json", False):
        print(
            json.dumps(
                {
                    "ok": ok,
                    "home": str(settings.home),
                    "checks": [
                        {"name": name, "value": value, "ok": good}
                        for name, value, good in checks
                    ],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print("环境检查：")
        for name, value, good in checks:
            print(f"  [{'OK' if good else 'WARN'}] {name}: {value}")
        if not master_exists:
            print("  提示：运行 anki-auto init 创建总表。")
        if not api_configured:
            print("  提示：在 home/.env 或环境变量中设置 LLM_API_KEY。")
    return 0 if ok else 1
