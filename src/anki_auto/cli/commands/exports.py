from __future__ import annotations

import json

from ...config import Settings
from ...services.exports import list_exports


def cmd_exports(args, settings: Settings) -> int:
    rows = list_exports(settings)
    if getattr(args, "json", False):
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0
    if not rows:
        print("没有导出批次")
        return 0
    for row in rows:
        print(f"- {row['batch']} [{row['status']}] {row['cards']} 卡")
        if row["output"]:
            print(f"    {row['output']}")
    return 0
