"""Object-oriented service facade for local dictionary corpus operations."""

from __future__ import annotations

from ..config import Settings
from .adapters.base import DictionaryAdapter
from .build import build_corpus
from .inspect import inspect_corpus
from .lookup import LookupResult, lookup_word
from .models import BuildReport, InspectReport


class CorpusService:
    """Facade wrapping corpus inspection, SQLite compilation, and word lookup."""

    def __init__(
        self,
        settings: Settings,
        *,
        adapters: tuple[DictionaryAdapter, ...] | list[DictionaryAdapter] | None = None,
    ) -> None:
        self.settings = settings
        self.adapters = tuple(adapters) if adapters is not None else None

    def inspect(self, *, dict_ids: list[str] | None = None) -> InspectReport:
        return inspect_corpus(
            self.settings, dict_ids=dict_ids, adapters=self.adapters
        )

    def build(self, *, dict_ids: list[str] | None = None) -> BuildReport:
        return build_corpus(
            self.settings, dict_ids=dict_ids, adapters=self.adapters
        )

    def lookup(self, word: str) -> LookupResult:
        return lookup_word(self.settings, word)
