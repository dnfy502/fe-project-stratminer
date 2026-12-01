"""Standalone worker executed inside the bubblewrap sandbox.

This module must depend only on the standard library plus Polars: it is copied
into the sandbox as ``/work/worker_entry.py`` and run by the sandboxed Python
interpreter. It loads the candidate module, calls its entry point on the
train-only panel, and writes the resulting signal frame to ``/out``.

Invocation (as constructed by :mod:`stratminer.sandbox.bwrap_runner`)::

    python worker_entry.py \
        --candidate /work/candidate.py \
        --panel /data/train.parquet \
        --params /work/params.json \
        --out /out/signals.parquet
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

import polars as pl

REQUIRED_COLUMNS: tuple[str, ...] = ("trade_date", "isin", "signal")
SIGNAL_COLUMN = "signal"
ENTRY_POINT = "generate_signals"


class WorkerError(RuntimeError):
    """Raised when the candidate produced unusable output."""


def _load_candidate(candidate_path: Path) -> ModuleType:
    """Load the candidate as a fresh module from an explicit file path."""
    spec = importlib.util.spec_from_file_location("stratminer_candidate", candidate_path)
    if spec is None or spec.loader is None:
        raise WorkerError(f"cannot load candidate module from {candidate_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    if not hasattr(module, ENTRY_POINT):
        raise WorkerError(f"candidate does not define '{ENTRY_POINT}(panel, params)'")
    return module


def _normalise_signals(signals: Any) -> pl.DataFrame:
    """Validate the required schema and coerce the signal column to Float64."""
    if not isinstance(signals, pl.DataFrame):
        raise WorkerError(
            f"'{ENTRY_POINT}' must return a polars.DataFrame, got {type(signals).__name__}"
        )

    missing = [column for column in REQUIRED_COLUMNS if column not in signals.columns]
    if missing:
        raise WorkerError(f"signals frame is missing required columns: {missing}")

    return signals.with_columns(pl.col(SIGNAL_COLUMN).cast(pl.Float64))


def run(
    *,
    candidate_path: Path,
    panel_path: Path,
    params_path: Path,
    out_path: Path,
) -> pl.DataFrame:
    """Execute the candidate and persist its signals to ``out_path``."""
    panel = pl.read_parquet(panel_path)
    params = json.loads(params_path.read_text(encoding="utf-8"))
    if not isinstance(params, dict):
        raise WorkerError("params file must contain a JSON object")

    module = _load_candidate(candidate_path)
    signals = _normalise_signals(module.generate_signals(panel, params))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    signals.write_parquet(out_path)
    return signals


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run one strategy candidate in the sandbox")
    parser.add_argument("--candidate", required=True, type=Path)
    parser.add_argument("--panel", required=True, type=Path)
    parser.add_argument("--params", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        run(
            candidate_path=args.candidate,
            panel_path=args.panel,
            params_path=args.params,
            out_path=args.out,
        )
    except Exception as exc:  # noqa: BLE001 - the sandbox must report every failure
        print(f"worker error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
