"""Bilingual example extraction for the Longman MDX fallback dictionary."""

from __future__ import annotations

import re

from ...models import Example
from .base import strip_html

LONGMAN_SOURCE = "朗文当代高级英语词典6th"
LONGMAN_PRIORITY = 90

# Longman stores the main bilingual examples as adjacent <expen>/<expcn>.
# Corpus examples in <ul class="exas"> usually have no Chinese translation and
# are intentionally ignored: only bilingual examples are valid fallbacks.
BILINGUAL_PAT = re.compile(
    r"<expen[^>]*>(.*?)</expen>\s*<expcn[^>]*>(.*?)</expcn>",
    re.IGNORECASE | re.DOTALL,
)


def parse_longman_examples(
    entry_html: str, *, source: str = LONGMAN_SOURCE
) -> list[Example]:
    examples: list[Example] = []
    seen: set[tuple[str, str]] = set()
    for match in BILINGUAL_PAT.finditer(entry_html):
        en = strip_html(match.group(1))
        zh = strip_html(match.group(2))
        if not en or not zh:
            continue
        key = (en.lower(), zh)
        if key in seen:
            continue
        seen.add(key)
        examples.append(
            Example(
                example_id=f"longman:ex_{len(examples) + 1:04d}",
                source=source,
                priority=LONGMAN_PRIORITY,
                year=0,
                en=en,
                zh=zh,
                ordinal=len(examples) + 1,
            )
        )
    return examples
