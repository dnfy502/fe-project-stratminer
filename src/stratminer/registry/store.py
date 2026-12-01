"""Append-only trial registry.

The registry is the memory of the research process and the only defence against
the multiple-testing trap. Two invariants are enforced in code, not by
convention:

1. **Append-only.** Trials are inserted, never updated or deleted. There is no
   ``delete_trial`` and no update path on ``trials``.
2. **Freeze before holdout.** Once an experiment is frozen, no new trials can be
   logged and the holdout can be read exactly once per trial. Repeating a
   holdout run raises :class:`HoldoutAccessError` unless explicitly allowed.

Trial metadata lives in SQLite (WAL, so a parallel mining process can write
while an analysis process reads); the daily return series live in a
per-experiment parquet file for fast matrix loads by the DSR / PBO checks.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
import uuid
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import polars as pl

from ..types import BacktestResult, ExperimentConfig, VerificationReport

__all__ = [
    "RegistryFrozenError",
    "HoldoutAccessError",
    "TrialRegistry",
]

_SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS experiments (
        experiment_id TEXT PRIMARY KEY,
        config_json   TEXT,
        created_at    TEXT,
        frozen_at     TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS trials (
        trial_id       TEXT PRIMARY KEY,
        experiment_id  TEXT,
        created_at     TEXT,
        strategy_name  TEXT,
        strategy_family TEXT,
        strategy_json  TEXT,
        tier           TEXT,
        cost_profile   TEXT,
        fill_mode      TEXT,
        start_date     TEXT,
        end_date       TEXT,
        metrics_json   TEXT,
        metadata_json  TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS verifications (
        verification_id TEXT PRIMARY KEY,
        trial_id        TEXT,
        experiment_id   TEXT,
        created_at      TEXT,
        overall_passed  INTEGER,
        dsr             REAL,
        n_eff           REAL,
        pbo             REAL,
        causality_passed INTEGER,
        report_json     TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS holdout_runs (
        run_id         TEXT PRIMARY KEY,
        experiment_id  TEXT,
        trial_id       TEXT,
        created_at     TEXT,
        metrics_json   TEXT,
        result_json    TEXT
    )
    """,
)


class RegistryFrozenError(RuntimeError):
    """Raised when a trial is logged against an experiment frozen for holdout."""


class HoldoutAccessError(PermissionError):
    """Raised on premature or repeated holdout access."""


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _slug(experiment_id: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", experiment_id).strip("._")
    return cleaned or "experiment"


class TrialRegistry:
    """SQLite + parquet append-only registry."""

    def __init__(self, registry_dir: Path) -> None:
        self.registry_dir = Path(registry_dir)
        self.registry_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.registry_dir / "trials.sqlite"
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            for statement in _SCHEMA:
                self._conn.execute(statement)
            self._conn.commit()

    # -- lifecycle ---------------------------------------------------------
    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def __enter__(self) -> TrialRegistry:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    # -- helpers -----------------------------------------------------------
    def _returns_path(self, experiment_id: str) -> Path:
        return self.registry_dir / f"returns_{_slug(experiment_id)}.parquet"

    def _experiment_row(self, experiment_id: str) -> sqlite3.Row:
        row = self._conn.execute(
            "SELECT * FROM experiments WHERE experiment_id = ?", (experiment_id,)
        ).fetchone()
        if row is None:
            raise KeyError(f"unknown experiment: {experiment_id!r}")
        return row

    # -- experiments -------------------------------------------------------
    def register_experiment(self, config: ExperimentConfig) -> str:
        """Register an experiment configuration.

        Idempotent when the stored configuration is byte-identical. A *different*
        configuration for an already registered id is a hard error: silently
        overwriting it would invalidate every trial already logged.
        """

        config_json = config.model_dump_json()
        with self._lock:
            row = self._conn.execute(
                "SELECT config_json FROM experiments WHERE experiment_id = ?",
                (config.experiment_id,),
            ).fetchone()
            if row is not None:
                if row["config_json"] != config_json:
                    raise ValueError(
                        f"experiment {config.experiment_id!r} is already registered "
                        "with a different configuration"
                    )
                return config.experiment_id

            self._conn.execute(
                "INSERT INTO experiments (experiment_id, config_json, created_at, frozen_at) "
                "VALUES (?, ?, ?, NULL)",
                (config.experiment_id, config_json, _utc_now()),
            )
            self._conn.commit()
        return config.experiment_id

    def freeze_experiment(self, experiment_id: str) -> str:
        """Freeze an experiment before holdout access. Idempotent."""

        with self._lock:
            row = self._experiment_row(experiment_id)
            if row["frozen_at"]:
                return str(row["frozen_at"])
            frozen_at = _utc_now()
            self._conn.execute(
                "UPDATE experiments SET frozen_at = ? "
                "WHERE experiment_id = ? AND frozen_at IS NULL",
                (frozen_at, experiment_id),
            )
            self._conn.commit()
            return frozen_at

    def is_frozen(self, experiment_id: str) -> bool:
        with self._lock:
            return bool(self._experiment_row(experiment_id)["frozen_at"])

    # -- trials ------------------------------------------------------------
    def log_trial(self, experiment_id: str, result: BacktestResult) -> str:
        """Persist one backtest result and its daily return series.

        Raises :class:`RegistryFrozenError` if the experiment has been frozen
        and ``ValueError`` if the ``trial_id`` was already logged.
        """

        with self._lock:
            experiment = self._experiment_row(experiment_id)
            if experiment["frozen_at"]:
                raise RegistryFrozenError(
                    f"experiment {experiment_id!r} is frozen; "
                    "no trials may be logged after freeze"
                )

            duplicate = self._conn.execute(
                "SELECT 1 FROM trials WHERE trial_id = ?", (result.trial_id,)
            ).fetchone()
            if duplicate is not None:
                raise ValueError(f"trial {result.trial_id!r} is already registered")

            created_at = _utc_now()
            # Write the return series first: load_return_matrix filters parquet
            # rows against the trials table, so an orphaned append from a failed
            # insert can never leak into a verification matrix.
            self._append_returns(experiment_id, result, created_at)

            self._conn.execute(
                "INSERT INTO trials (trial_id, experiment_id, created_at, strategy_name, "
                "strategy_family, strategy_json, tier, cost_profile, fill_mode, start_date, "
                "end_date, metrics_json, metadata_json) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    result.trial_id,
                    experiment_id,
                    created_at,
                    result.strategy.name,
                    result.strategy.family,
                    result.strategy.model_dump_json(),
                    result.tier,
                    result.cost_profile,
                    result.fill_mode,
                    result.start_date.isoformat(),
                    result.end_date.isoformat(),
                    result.metrics.model_dump_json(),
                    json.dumps(result.metadata, default=str, sort_keys=True),
                ),
            )
            self._conn.commit()

        return result.trial_id

    def _append_returns(
        self, experiment_id: str, result: BacktestResult, created_at: str
    ) -> None:
        path = self._returns_path(experiment_id)
        row_count = len(result.daily_dates)
        if row_count != len(result.daily_returns):
            raise ValueError(
                "daily_dates and daily_returns must have the same length to be registered"
            )

        frame = pl.DataFrame(
            {
                "trial_id": [result.trial_id] * row_count,
                "trade_date": list(result.daily_dates),
                "daily_return": [float(value) for value in result.daily_returns],
                "tier": [result.tier] * row_count,
                "created_at": [created_at] * row_count,
            },
            schema_overrides={"trade_date": pl.Date, "daily_return": pl.Float64},
        )

        if path.exists():
            existing = pl.read_parquet(path)
            frame = pl.concat([existing, frame], how="vertical_relaxed")

        tmp_path = path.with_name(path.name + ".tmp")
        frame.write_parquet(tmp_path)
        os.replace(tmp_path, path)

    def list_trials(self, experiment_id: str, tier: str | None = None) -> list[dict]:
        """List logged trials, newest last, with parsed metric/metadata dicts."""

        query = (
            "SELECT * FROM trials WHERE experiment_id = ?"
            if tier is None
            else "SELECT * FROM trials WHERE experiment_id = ? AND tier = ?"
        )
        params: tuple[object, ...] = (
            (experiment_id,) if tier is None else (experiment_id, tier)
        )
        with self._lock:
            rows = self._conn.execute(query + " ORDER BY created_at, rowid", params).fetchall()

        out: list[dict] = []
        for row in rows:
            out.append(
                {
                    "trial_id": row["trial_id"],
                    "experiment_id": row["experiment_id"],
                    "created_at": row["created_at"],
                    "strategy_name": row["strategy_name"],
                    "strategy_family": row["strategy_family"],
                    "strategy": json.loads(row["strategy_json"]),
                    "tier": row["tier"],
                    "cost_profile": row["cost_profile"],
                    "fill_mode": row["fill_mode"],
                    "start_date": row["start_date"],
                    "end_date": row["end_date"],
                    "metrics": json.loads(row["metrics_json"]),
                    "metadata": json.loads(row["metadata_json"]),
                }
            )
        return out

    def load_return_matrix(
        self, experiment_id: str, tier: str = "tier1_vectorized"
    ) -> tuple[list[str], list[date], np.ndarray]:
        """Return ``(trial_ids, aligned_dates, matrix_T_by_N)`` for verification.

        Trials missing a date contribute 0.0 for that row (they were not running),
        which keeps the matrix rectangular for DSR / ONC / PBO maths.
        """

        path = self._returns_path(experiment_id)
        if not path.exists():
            return [], [], np.zeros((0, 0), dtype=np.float64)

        with self._lock:
            registered = {
                row["trial_id"]
                for row in self._conn.execute(
                    "SELECT trial_id FROM trials WHERE experiment_id = ? AND tier = ?",
                    (experiment_id, tier),
                ).fetchall()
            }
        if not registered:
            return [], [], np.zeros((0, 0), dtype=np.float64)

        frame = pl.read_parquet(path)
        if tier:
            frame = frame.filter(pl.col("tier") == tier)
        frame = frame.filter(pl.col("trial_id").is_in(sorted(registered)))
        if frame.is_empty():
            return [], [], np.zeros((0, 0), dtype=np.float64)

        pivot = (
            frame.select(["trade_date", "trial_id", "daily_return"])
            .pivot(on="trial_id", index="trade_date", values="daily_return")
            .sort("trade_date")
        )
        trial_ids = sorted(col for col in pivot.columns if col != "trade_date")
        if not trial_ids:
            return [], [], np.zeros((0, 0), dtype=np.float64)

        pivot = pivot.select(["trade_date", *trial_ids]).fill_null(0.0)
        aligned_dates = pivot["trade_date"].to_list()
        matrix = pivot.select(trial_ids).to_numpy().astype(np.float64, copy=False)
        return trial_ids, aligned_dates, matrix

    # -- verification ------------------------------------------------------
    def log_verification(self, experiment_id: str, report: VerificationReport) -> str:
        """Persist a verification report (allowed before and after freeze)."""

        verification_id = f"ver-{uuid.uuid4().hex}"
        with self._lock:
            self._experiment_row(experiment_id)
            self._conn.execute(
                "INSERT INTO verifications (verification_id, trial_id, experiment_id, "
                "created_at, overall_passed, dsr, n_eff, pbo, causality_passed, report_json) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    verification_id,
                    report.trial_id,
                    experiment_id,
                    _utc_now(),
                    1 if report.overall_passed else 0,
                    report.dsr,
                    report.n_eff,
                    report.pbo,
                    1 if report.causality_passed else 0,
                    report.model_dump_json(),
                ),
            )
            self._conn.commit()
        return verification_id

    def list_verifications(self, experiment_id: str) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM verifications WHERE experiment_id = ? "
                "ORDER BY created_at, rowid",
                (experiment_id,),
            ).fetchall()
        return [
            {
                "verification_id": row["verification_id"],
                "trial_id": row["trial_id"],
                "created_at": row["created_at"],
                "overall_passed": bool(row["overall_passed"]),
                "dsr": row["dsr"],
                "n_eff": row["n_eff"],
                "pbo": row["pbo"],
                "causality_passed": bool(row["causality_passed"]),
                "report": json.loads(row["report_json"]),
            }
            for row in rows
        ]

    # -- holdout -----------------------------------------------------------
    def record_holdout_run(
        self,
        experiment_id: str,
        result: BacktestResult,
        *,
        allow_repeat: bool = False,
    ) -> str:
        """Record a one-shot holdout evaluation.

        Raises :class:`HoldoutAccessError` when the experiment is not frozen, or
        when this trial already consumed its holdout read and ``allow_repeat`` is
        false.
        """

        run_id = f"hold-{uuid.uuid4().hex}"
        with self._lock:
            experiment = self._experiment_row(experiment_id)
            if not experiment["frozen_at"]:
                raise HoldoutAccessError(
                    f"experiment {experiment_id!r} is not frozen; "
                    "holdout data is sealed until freeze"
                )

            existing = self._conn.execute(
                "SELECT run_id FROM holdout_runs WHERE experiment_id = ? AND trial_id = ?",
                (experiment_id, result.trial_id),
            ).fetchone()
            if existing is not None and not allow_repeat:
                raise HoldoutAccessError(
                    f"holdout already recorded for trial {result.trial_id!r} "
                    f"in experiment {experiment_id!r}"
                )

            self._conn.execute(
                "INSERT INTO holdout_runs (run_id, experiment_id, trial_id, created_at, "
                "metrics_json, result_json) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    run_id,
                    experiment_id,
                    result.trial_id,
                    _utc_now(),
                    result.metrics.model_dump_json(),
                    result.model_dump_json(),
                ),
            )
            self._conn.commit()
        return run_id

    def list_holdout_runs(self, experiment_id: str) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM holdout_runs WHERE experiment_id = ? "
                "ORDER BY created_at, rowid",
                (experiment_id,),
            ).fetchall()
        return [
            {
                "run_id": row["run_id"],
                "experiment_id": row["experiment_id"],
                "trial_id": row["trial_id"],
                "created_at": row["created_at"],
                "metrics": json.loads(row["metrics_json"]),
            }
            for row in rows
        ]
