from __future__ import annotations

import sys

from ...config import Settings
from ..helpers import ensure_home_layout


def cmd_init(args, settings: Settings) -> int:
    try:
        ensure_home_layout(settings)
    except OSError as exc:
        print(f"错误：无法初始化数据目录：{exc}", file=sys.stderr)
        return 1
    print(f"数据目录：{settings.home}")
    print(f"总表：{settings.master_path}")
    print(f"提示词：{settings.prompts_root}")
    print("初始化完成；下一步可运行 anki-auto doctor 检查环境。")
    return 0
