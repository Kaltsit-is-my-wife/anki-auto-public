"""Dictionary format adapters."""

from .base import DictionaryAdapter
from .eudic import EudicAdapter
from .mdx import MdxAdapter

__all__ = ["DictionaryAdapter", "EudicAdapter", "MdxAdapter"]
