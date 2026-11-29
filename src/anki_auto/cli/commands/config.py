from __future__ import annotations

import json

from ...config import Settings


def cmd_config(args, settings: Settings) -> int:
    data = {
        "home": str(settings.home),
        "project_root": str(settings.project_root),
        "master": str(settings.master_path),
        "deferred": str(settings.deferred_path),
        "raw_root": str(settings.raw_root),
        "accepted_root": str(settings.accepted_root),
        "reference_root": str(settings.reference_root),
        "runs_root": str(settings.runs_root),
        "out_root": str(settings.out_root),
        "prompts_root": str(settings.prompts_root),
        "dictionaries_root": str(settings.dictionaries_root),
        "corpus_path": str(settings.corpus_path),
        "notebook_path": str(settings.notebook_path),
        "llm_base_url": settings.llm_base_url,
        "llm_model": settings.llm_model,
        "llm_api_key_set": bool(settings.llm_api_key),
        "max_example_chars": settings.max_example_chars,
    }
    if getattr(args, "json", False):
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        for key, value in data.items():
            print(f"{key}: {value}")
    return 0
