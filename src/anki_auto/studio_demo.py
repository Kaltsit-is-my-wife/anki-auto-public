"""Built-in zero-config demo workspace generator for Anki Auto Studio."""

from __future__ import annotations

import tempfile
from pathlib import Path

from .api.models import WeeklyRequest
from .cli.helpers import ensure_home_layout
from .config import Settings
from .llm_client import MockLLMClient
from .services.weekly import WeeklyPipelineService

DEMO_BATCH = "2026-01-01"

_DEMO_CET_CSV = (
    "#,单词,释义\n"
    '1,allocate,"media_title=""六级演示例句 · 1""> Cities must allocate more resources to public transport. 城市必须为公共交通分配更多资源。 media_title=""六级演示例句 · 2""> The library will allocate part of its budget to digital collections. 图书馆将拨出部分预算用于数字馆藏。"\n'
    '2,coherent,"media_title=""六级演示例句 · 1""> A coherent argument connects each claim to the available evidence. 条理清晰的论证会把每项主张与已有证据联系起来。 media_title=""六级演示例句 · 2""> The committee presented a coherent plan for improving local schools. 委员会提出了一项条理清晰的计划来改善当地学校。"\n'
    '3,resilient,"media_title=""六级演示例句 · 1""> Coastal wetlands are resilient enough to recover after severe storms. 沿海湿地具有足够的恢复力，能在严重的风暴后恢复。 media_title=""六级演示例句 · 2""> A diverse economy is more resilient when demand falls. 在需求下降时，多元化的经济更有恢复力。"\n'
)

_DEMO_COLLINS_CSV = (
    "#,单词,释义\n"
    "1,allocate,allocate ★★★ 1 [VERB] v. 分配；拨给；Cities must allocate more resources to public transport.\n"
    "2,coherent,coherent ★★★ 1 [ADJ] adj. 连贯的；条理清晰的；A coherent argument connects each claim to the available evidence.\n"
    "3,resilient,resilient ★★★ 1 [ADJ] adj. 有恢复力的；能迅速恢复的；Coastal wetlands are resilient enough to recover after severe storms.\n"
)

_DEMO_DECISIONS = {
    "allocate": {
        "word": "allocate",
        "recommendation": "create",
        "primary": {
            "example_id": "ex_0001",
            "meaning": "v. 分配；拨给",
            "uncommon_sense": False,
            "confidence": "high",
            "needs_review": True,
            "reason": "请核对例句语境与当前词义。",
        },
        "supplement": {"action": "none"},
    },
    "coherent": {
        "word": "coherent",
        "recommendation": "create",
        "primary": {
            "example_id": "ex_0001",
            "meaning": "adj. 连贯的；条理清晰的",
            "uncommon_sense": False,
            "confidence": "high",
            "needs_review": True,
            "reason": "请核对例句语境与当前词义。",
        },
        "supplement": {"action": "none"},
    },
    "resilient": {
        "word": "resilient",
        "recommendation": "create",
        "primary": {
            "example_id": "ex_0001",
            "meaning": "adj. 有恢复力的；能迅速恢复的",
            "uncommon_sense": False,
            "confidence": "high",
            "needs_review": True,
            "reason": "请核对例句语境与当前词义。",
        },
        "supplement": {"action": "none"},
    },
}


def prepare_demo_workspace(
    base_dir: Path | None = None,
) -> tuple[Settings, dict[str, str]]:
    """Build an isolated demo workspace ready for review/build/export without API keys."""
    if base_dir is None:
        root = Path(tempfile.mkdtemp(prefix="anki-auto-demo-"))
    else:
        base_dir.mkdir(parents=True, exist_ok=True)
        root = base_dir
    home = root / "demo-home"
    settings = Settings.for_home(home)
    ensure_home_layout(settings)

    cet_path = root / f"safe_cet_{DEMO_BATCH}.csv"
    collins_path = root / f"safe_collins_{DEMO_BATCH}.csv"
    cet_path.write_text(_DEMO_CET_CSV, encoding="utf-8")
    collins_path.write_text(_DEMO_COLLINS_CSV, encoding="utf-8")

    pipeline = WeeklyPipelineService(
        settings, client=MockLLMClient(_DEMO_DECISIONS)
    )
    result = pipeline.run(
        WeeklyRequest(cet=str(cet_path), collins=str(collins_path), batch=DEMO_BATCH)
    )
    if result.status != "review_pending" or result.review_pending != 3:
        raise RuntimeError(f"初始化演示数据异常：{result.status} ({result.message})")

    demo_context = {
        "batch": DEMO_BATCH,
        "cet": str(cet_path),
        "collins": str(collins_path),
        "mode": "demo",
    }
    return settings, demo_context
