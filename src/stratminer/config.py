"""Configuration loading and project path helpers.

YAML is validated into the shared Pydantic models, so a typo in a rate or a
mistyped experiment key fails loudly here rather than silently mid-backtest.
"""

from __future__ import annotations

import os
from pathlib import Path

import yaml

from .types import CostsConfig, ExperimentConfig

COSTS_FILENAME = "india_costs_2026.yaml"
EXPERIMENT_FILENAME = "experiment_01.yaml"

DOTENV_FILENAME = ".env"


def get_project_root() -> Path:
    """Return the repository root (the parent of `src/`)."""
    return Path(__file__).resolve().parents[2]


def _strip_optional_quotes(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        return value[1:-1]
    return value


def load_dotenv_if_present(root: Path | None = None) -> bool:
    """Load simple ``KEY=VALUE`` pairs from ``(root or project_root) / '.env'``.

    The loader is intentionally minimal and safe:

    * blank lines and ``#`` comments are ignored;
    * one pair of surrounding single or double quotes is stripped;
    * values are applied with :func:`os.environ.setdefault`, so a real
      environment variable always wins over the file;
    * values are never logged or echoed.

    Returns ``True`` when a file was found and parsed (even if it was empty),
    ``False`` when no ``.env`` exists.
    """

    base = root if root is not None else get_project_root()
    path = Path(base) / DOTENV_FILENAME
    if not path.is_file():
        return False

    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return False

    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        key, separator, value = line.partition("=")
        key = key.strip()
        if not separator or not key:
            continue
        value = _strip_optional_quotes(value.strip())
        os.environ.setdefault(key, value)
    return True


def get_data_dirs(root: Path | None = None) -> dict[str, Path]:
    """Return the canonical data/registry/report directories.

    Directories are not created here; callers own their lifecycle and the whole
    tree is gitignored.
    """
    base = root if root is not None else get_project_root()
    return {
        "data": base / "data",
        "raw": base / "data" / "raw",
        "curated": base / "data" / "curated",
        "splits": base / "data" / "splits",
        "registry": base / "registry",
        "reports": base / "reports",
    }


def _load_yaml(path: Path) -> dict:
    if not path.is_file():
        raise FileNotFoundError(f"config file not found: {path}")
    with path.open("r", encoding="utf-8") as handle:
        payload = yaml.safe_load(handle)
    if not isinstance(payload, dict):
        raise ValueError(f"config file did not contain a mapping: {path}")
    return payload


def load_costs_config(path: str | Path | None = None) -> CostsConfig:
    """Load and validate the Indian cost schedule + profiles."""
    target = Path(path) if path is not None else get_project_root() / "configs" / COSTS_FILENAME
    return CostsConfig.model_validate(_load_yaml(target))


def load_experiment_config(path: str | Path | None = None) -> ExperimentConfig:
    """Load and validate a pre-registered experiment config."""
    if path is not None:
        target = Path(path)
    else:
        target = get_project_root() / "configs" / EXPERIMENT_FILENAME
    return ExperimentConfig.model_validate(_load_yaml(target))


__all__ = [
    "DOTENV_FILENAME",
    "get_project_root",
    "get_data_dirs",
    "load_costs_config",
    "load_dotenv_if_present",
    "load_experiment_config",
]
