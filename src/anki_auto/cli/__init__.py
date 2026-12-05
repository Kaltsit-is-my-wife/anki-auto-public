"""CLI package: command handlers and parser.

The public names below are re-exported for backwards compatibility with
`anki_auto.cli` and the installed `anki-auto` entry point.
"""

from __future__ import annotations

from .commands.accept import cmd_accept
from .commands.build import _build_cards, cmd_build
from .commands.candidates import cmd_candidates
from .commands.config import cmd_config
from .commands.corpus import cmd_corpus
from .commands.doctor import cmd_doctor
from .commands.draft import _draft_stage, cmd_draft
from .commands.exports import cmd_exports
from .commands.gui import cmd_gui
from .commands.init import cmd_init
from .commands.inspect import cmd_inspect
from .commands.lookup import cmd_lookup
from .commands.merge import cmd_merge
from .commands.notebook import cmd_notebook
from .commands.plan import cmd_plan
from .commands.review import cmd_review
from .commands.run import cmd_run
from .commands.verify import cmd_verify
from .commands.weekly import cmd_auto
from .commands.words import cmd_words
from .parser import build_parser, main

__all__ = [
    "_build_cards",
    "_draft_stage",
    "build_parser",
    "cmd_accept",
    "cmd_auto",
    "cmd_build",
    "cmd_candidates",
    "cmd_config",
    "cmd_corpus",
    "cmd_doctor",
    "cmd_draft",
    "cmd_exports",
    "cmd_gui",
    "cmd_init",
    "cmd_inspect",
    "cmd_lookup",
    "cmd_merge",
    "cmd_notebook",
    "cmd_plan",
    "cmd_review",
    "cmd_run",
    "cmd_verify",
    "cmd_words",
    "main",
]
