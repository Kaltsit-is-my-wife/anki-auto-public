"""UI-agnostic helpers for presenting a completed auto run.

The tkinter window and any future UI can share these functions; they do not
import tkinter or any GUI toolkit.
"""

from __future__ import annotations

from typing import Any


def format_token_usage(summary: dict[str, Any] | None) -> str:
    """Format fresh API tokens and cached-token coverage for display."""
    if not summary or not summary.get("tokens"):
        return "本次 API tokens：未知"

    usage = summary.get("tokens") or {}
    cached = summary.get("cached_tokens") or {}
    cache_hits = int(summary.get("cache_hits") or 0)
    api_calls = int(summary.get("api_calls") or 0)
    total = int(usage.get("total_tokens") or 0)
    prompt = int(usage.get("prompt_tokens") or 0)
    completion = int(usage.get("completion_tokens") or 0)
    cached_total = int(cached.get("total_tokens") or 0)

    text = (
        f"本次 API tokens：{total}"
        f"（prompt {prompt} / completion {completion}，{api_calls} 次调用）"
    )
    if cache_hits:
        text += (
            f"；缓存命中 {cache_hits} 词，"
            f"缓存对应 tokens {cached_total}（历史生成成本）"
        )
    if total == 0 and cache_hits:
        text += "；本次未调用外部 API"
    return text
