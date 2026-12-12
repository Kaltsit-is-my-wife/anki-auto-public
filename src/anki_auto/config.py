"""全局配置与路径约定。"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from importlib.resources import files
from importlib.resources.abc import Traversable
from pathlib import Path

from dotenv import load_dotenv


def _resolve_package_root() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        frozen_pkg = Path(sys._MEIPASS) / "anki_auto"  # type: ignore[attr-defined]
        if frozen_pkg.is_dir():
            return frozen_pkg
    return Path(__file__).resolve().parent


PACKAGE_ROOT = _resolve_package_root()
# In a source checkout this is the repository root; in a wheel it is the
# parent of site-packages. Installed builds must not rely on it for user data.
PROJECT_ROOT = PACKAGE_ROOT.parents[1]
PACKAGE_PROMPTS = PACKAGE_ROOT / "resources" / "prompts"
APP_DIR_NAME = "anki-auto"
HOME_ENV = "ANKI_AUTO_HOME"


def is_source_checkout() -> bool:
    """True only when running from the repository, not from an installed wheel."""
    return (PROJECT_ROOT / "pyproject.toml").is_file() and (
        PROJECT_ROOT / "src" / "anki_auto"
    ).is_dir()


if is_source_checkout():
    load_dotenv(PROJECT_ROOT / ".env")

DEFAULT_MAX_EXAMPLE_CHARS = 240


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _env_optional_float(name: str) -> float | None:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return None
    try:
        return float(raw)
    except ValueError:
        return None


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() not in {"0", "false", "no", "off"}


def _env_str(name: str, default: str) -> str:
    raw = os.getenv(name)
    return raw.strip() if raw and raw.strip() else default


def user_data_dir() -> Path:
    """Platform user-data directory used when no home is configured."""
    if sys.platform.startswith("win"):
        base = Path(os.getenv("APPDATA") or Path.home() / "AppData" / "Roaming")
        return base / APP_DIR_NAME
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_DIR_NAME
    base = Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / APP_DIR_NAME


def resolve_home(explicit: str | Path | None = None) -> Path:
    """Resolve the data home: --home, ANKI_AUTO_HOME, repo root, or user data."""
    raw = explicit if explicit not in (None, "") else os.getenv(HOME_ENV)
    if raw:
        return Path(raw).expanduser().resolve()
    if is_source_checkout():
        return PROJECT_ROOT
    return user_data_dir().expanduser().resolve()


@dataclass(frozen=True)
class Settings:
    project_root: Path = PROJECT_ROOT
    home: Path = PROJECT_ROOT
    max_example_chars: int = field(
        default_factory=lambda: _env_int("MAX_EXAMPLE_CHARS", DEFAULT_MAX_EXAMPLE_CHARS)
    )

    master_path: Path = PROJECT_ROOT / "data" / "master" / "master.csv"
    deferred_path: Path = PROJECT_ROOT / "data" / "deferred" / "deferred.json"
    raw_root: Path = PROJECT_ROOT / "data" / "raw"
    accepted_root: Path = PROJECT_ROOT / "data" / "accepted"
    reference_root: Path = PROJECT_ROOT / "data" / "reference"
    runs_root: Path = PROJECT_ROOT / "runs"
    out_root: Path = PROJECT_ROOT / "out"
    prompts_root: Path = PACKAGE_PROMPTS
    dictionaries_root: Path = PROJECT_ROOT / "dictionaries"
    corpus_path: Path = PROJECT_ROOT / "corpus" / "corpus.sqlite"
    notebook_path: Path = PROJECT_ROOT / "notebook" / "notebook.json"

    llm_base_url: str = field(
        default_factory=lambda: _env_str("LLM_BASE_URL", "https://api.deepseek.com")
    )
    llm_api_key: str = field(default_factory=lambda: _env_str("LLM_API_KEY", ""))
    llm_model: str = field(
        default_factory=lambda: _env_str("LLM_MODEL", "deepseek-flash")
    )
    llm_timeout_seconds: float = field(
        default_factory=lambda: _env_float("LLM_TIMEOUT_SECONDS", 30.0)
    )
    llm_max_retries: int = field(
        default_factory=lambda: _env_int("LLM_MAX_RETRIES", 2)
    )
    llm_max_tokens: int = field(
        default_factory=lambda: _env_int("LLM_MAX_TOKENS", 12000)
    )
    llm_temperature: float = field(
        default_factory=lambda: _env_float("LLM_TEMPERATURE", 0.0)
    )
    llm_json_mode: bool = field(
        default_factory=lambda: _env_bool("LLM_JSON_MODE", True)
    )
    llm_daily_budget: float | None = field(
        default_factory=lambda: _env_optional_float("LLM_DAILY_BUDGET")
    )

    @classmethod
    def for_home(cls, home: str | Path, *, project_root: Path = PROJECT_ROOT) -> Settings:
        """Build settings rooted at a data home.

        The home owns master/accepted/deferred/runs/out and may carry its own
        `.env`. Package prompts remain inside the installed package.
        """
        home_path = Path(home).expanduser().resolve()
        load_dotenv(home_path / ".env", override=False)
        dictionaries_root = Path(
            os.getenv("ANKI_AUTO_DICTIONARIES") or home_path / "dictionaries"
        ).expanduser().resolve()
        return cls(
            project_root=project_root,
            home=home_path,
            master_path=home_path / "data" / "master" / "master.csv",
            deferred_path=home_path / "data" / "deferred" / "deferred.json",
            raw_root=home_path / "data" / "raw",
            accepted_root=home_path / "data" / "accepted",
            reference_root=home_path / "data" / "reference",
            runs_root=home_path / "runs",
            out_root=home_path / "out",
            prompts_root=PACKAGE_PROMPTS,
            dictionaries_root=dictionaries_root,
            corpus_path=home_path / "corpus" / "corpus.sqlite",
            notebook_path=home_path / "notebook" / "notebook.json",
        )

    def raw_dir(self, batch: str) -> Path:
        return self.raw_root / batch

    def runs_dir(self, batch: str) -> Path:
        return self.runs_root / batch

    def accepted_path(self, batch: str) -> Path:
        return self.accepted_root / batch / "accepted.json"

    def out_dir(self, batch: str) -> Path:
        return self.out_root / batch


def quality_rule_source(
    settings: Settings, name: str = "skip_examples.json"
) -> Path | Traversable:
    """Resolve a public quality rule, preferring a data-home override.

    Packaged rules keep installed builds functional; a file under
    `{home}/data/quality/` overrides the packaged copy.
    """
    override = settings.home / "data" / "quality" / name
    if override.exists():
        return override
    bundled = PACKAGE_ROOT / "resources" / "quality" / name
    if bundled.is_file():
        return bundled
    return files("anki_auto").joinpath("resources", "quality", name)
