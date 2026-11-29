"""Local read-only dictionary corpus: adapters, inspect, build, and lookup."""

from .build import build_corpus
from .inspect import inspect_corpus
from .models import (
    CORPUS_SCHEMA_VERSION,
    BuildReport,
    CorpusError,
    InspectReport,
    RawEntry,
    SourceInfo,
)
from .store import open_readonly

__all__ = [
    "CORPUS_SCHEMA_VERSION",
    "BuildReport",
    "CorpusError",
    "InspectReport",
    "RawEntry",
    "SourceInfo",
    "build_corpus",
    "inspect_corpus",
    "open_readonly",
]
