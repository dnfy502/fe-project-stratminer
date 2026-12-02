"""Read-only data provider for the localhost research dashboard.

The dashboard is an observer, never a participant: every read here goes through
a short-lived read-only SQLite connection or a plain file read, so a live mining
run can keep appending while the browser polls every few seconds. Missing
artifacts are normal (a fresh checkout has no database, an experiment may have no
verification yet), so every accessor degrades to an empty structure rather than
raising.
"""

from __future__ import annotations

import json
import math
import re
import sqlite3
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import polars as pl

from ..registry.feedback import load_feedback

__all__ = ["DashboardDataProvider"]

_MAX_EQUITY_POINTS = 200
_MAX_SOURCE_CHARS = 400_000
_HEARTBEAT_FRESH_SECONDS = 180
_CLONE_CORR_THRESHOLD = 0.85
_COST_PROFILE_ORDER = ("gross", "statutory", "base", "stress")
_GATE_ORDER = (
    "causality_perturbation",
    "trim_top_trades",
    "execution_delay",
    "parameter_stability",
    "dsr",
    "pbo",
    "base_cost_sharpe",
    "min_trades",
)
_VERIFIED_EVENTS = {"verify", "verified", "verification"}
_MINED_EVENTS = {"mine", "mined", "mine_candidate", "candidate", "log_trial"}


# ---------------------------------------------------------------------------
# Small coercion helpers
# ---------------------------------------------------------------------------


def _slug(value: Any) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(value)).strip("._")
    return cleaned or "experiment"


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _as_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _as_int(value: Any) -> int | None:
    number = _as_float(value)
    return int(number) if number is not None else None


def _as_bool(value: Any) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in {"true", "1", "yes", "y", "pass", "passed"}:
        return True
    if text in {"false", "0", "no", "n", "fail", "failed"}:
        return False
    return None


def _as_datetime(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=UTC)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        seconds = float(value)
        if seconds > 1e12:  # milliseconds since epoch
            seconds /= 1000.0
        try:
            return datetime.fromtimestamp(seconds, tz=UTC)
        except (OverflowError, OSError, ValueError):
            return None
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _jsonable(value: Any) -> Any:
    """Recursively coerce a payload into strict JSON (non-finite floats -> null)."""

    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(item) for item in value]
    return str(value)


def _loads(payload: Any, fallback: Any) -> Any:
    if isinstance(payload, (dict, list)):
        return payload
    if not isinstance(payload, str) or not payload:
        return fallback
    try:
        return json.loads(payload)
    except (TypeError, ValueError):
        return fallback


def _sample_indices(length: int, limit: int) -> list[int]:
    """Evenly spaced indices that always keep the first and last observation."""

    if length <= 0:
        return []
    if length <= limit:
        return list(range(length))
    if limit <= 1:
        return [length - 1]
    step = (length - 1) / (limit - 1)
    indices: list[int] = []
    for position in range(limit):
        index = round(position * step)
        if not indices or index != indices[-1]:
            indices.append(index)
    if indices[-1] != length - 1:
        indices[-1] = length - 1
    return indices


def _date_text(value: Any) -> str:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)[:10]


def _fmt_number(value: Any, digits: int = 2) -> str:
    number = _as_float(value)
    return "—" if number is None else f"{number:.{digits}f}"


# ---------------------------------------------------------------------------
# Provider
# ---------------------------------------------------------------------------


class DashboardDataProvider:
    """Read-only view over the registry, returns, reports and heartbeats."""

    def __init__(self, project_root: Path, experiment_id: str | None = None) -> None:
        self.project_root = Path(project_root)
        self.registry_dir = self.project_root / "registry"
        self.reports_dir = self.project_root / "reports"
        self.db_path = self.registry_dir / "trials.sqlite"
        self._experiment_id = experiment_id or self._discover_experiment_id()

    # -- identity ----------------------------------------------------------
    @property
    def experiment_id(self) -> str:
        return self._experiment_id

    def list_experiments(self) -> list[dict[str, Any]]:
        """All registered experiments, newest first, with trial counts."""

        rows = self._query(
            "SELECT experiment_id, created_at, frozen_at FROM experiments "
            "ORDER BY created_at DESC"
        )
        if not rows:
            return []
        counts = {
            str(row["experiment_id"]): int(row["n"])
            for row in self._query(
                "SELECT experiment_id, COUNT(*) AS n FROM trials GROUP BY experiment_id"
            )
        }
        experiments: list[dict[str, Any]] = []
        for row in rows:
            experiment_id = str(row["experiment_id"])
            experiments.append(
                {
                    "experiment_id": experiment_id,
                    "created_at": row["created_at"],
                    "frozen": bool(row["frozen_at"]),
                    "frozen_at": row["frozen_at"],
                    "n_trials": counts.get(experiment_id, 0),
                }
            )
        return _jsonable(experiments)

    def _discover_experiment_id(self) -> str:
        rows = self._query("SELECT experiment_id FROM experiments ORDER BY created_at DESC LIMIT 1")
        if rows:
            value = rows[0]["experiment_id"]
            if value:
                return str(value)

        if self.reports_dir.is_dir():
            candidates = [
                path
                for path in self.reports_dir.iterdir()
                if path.is_dir()
                and (
                    (path / "research_log.jsonl").is_file()
                    or (path / "mining_summary.json").is_file()
                )
            ]
            if candidates:
                newest = max(candidates, key=lambda path: path.stat().st_mtime)
                return newest.name
        return "default"

    # -- raw reads ---------------------------------------------------------
    def _query(self, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        if not self.db_path.is_file():
            return []
        uri = self.db_path.resolve().as_uri() + "?mode=ro"
        try:
            connection = sqlite3.connect(uri, uri=True, timeout=10.0)
        except sqlite3.Error:
            return []
        try:
            connection.row_factory = sqlite3.Row
            try:
                return connection.execute(sql, params).fetchall()
            except sqlite3.Error:
                return []
        finally:
            connection.close()

    def _experiment_row(self) -> dict[str, Any] | None:
        rows = self._query(
            "SELECT * FROM experiments WHERE experiment_id = ?", (self.experiment_id,)
        )
        return dict(rows[0]) if rows else None

    def _raw_trials(self) -> list[dict[str, Any]]:
        rows = self._query(
            "SELECT * FROM trials WHERE experiment_id = ? ORDER BY created_at, rowid",
            (self.experiment_id,),
        )
        trials: list[dict[str, Any]] = []
        for row in rows:
            record = dict(row)
            record["strategy"] = _loads(record.get("strategy_json"), {})
            record["metrics"] = _loads(record.get("metrics_json"), {})
            record["metadata"] = _loads(record.get("metadata_json"), {})
            trials.append(record)
        return trials

    def _verification_rows(self) -> list[dict[str, Any]]:
        rows = self._query(
            "SELECT * FROM verifications WHERE experiment_id = ? ORDER BY created_at, rowid",
            (self.experiment_id,),
        )
        records: list[dict[str, Any]] = []
        for row in rows:
            record = dict(row)
            record["report"] = _loads(record.get("report_json"), {})
            records.append(record)
        return records

    def _latest_verifications(self) -> dict[str, dict[str, Any]]:
        latest: dict[str, dict[str, Any]] = {}
        for record in self._verification_rows():
            trial_id = record.get("trial_id")
            if trial_id:
                latest[str(trial_id)] = record
        return latest

    def _holdout_count(self) -> int:
        rows = self._query(
            "SELECT COUNT(*) AS n FROM holdout_runs WHERE experiment_id = ?",
            (self.experiment_id,),
        )
        return int(rows[0]["n"]) if rows else 0

    def _mining_summary(self) -> dict[str, Any]:
        path = self.reports_dir / _slug(self.experiment_id) / "mining_summary.json"
        if not path.is_file():
            return {}
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return payload if isinstance(payload, dict) else {}

    # -- heartbeats --------------------------------------------------------
    def _heartbeats(self) -> list[dict[str, Any]]:
        directory = self.registry_dir / "islands"
        if not directory.is_dir():
            return []

        heartbeats: list[dict[str, Any]] = []
        for path in sorted(directory.glob("*.json")):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            records = payload if isinstance(payload, list) else [payload]
            for record in records:
                if not isinstance(record, dict):
                    continue
                updated_at = record.get("updated_at")
                parsed = _as_datetime(updated_at)
                fresh = False
                if parsed is not None:
                    age = (datetime.now(UTC) - parsed).total_seconds()
                    fresh = -60 <= age <= _HEARTBEAT_FRESH_SECONDS
                status = str(record.get("status") or "").strip()
                heartbeats.append(
                    {
                        "island": str(record.get("island") or "default"),
                        "agent": str(record.get("agent") or "default"),
                        "status": status,
                        "step": record.get("step"),
                        "max_steps": record.get("max_steps"),
                        "current_action": record.get("current_action"),
                        "updated_at": updated_at,
                        "fresh": fresh,
                        "source": path.name,
                    }
                )
        return heartbeats

    @staticmethod
    def _matching_heartbeat(
        island: str, agent: str | None, heartbeats: list[dict[str, Any]]
    ) -> dict[str, Any] | None:
        island_level: dict[str, Any] | None = None
        for heartbeat in heartbeats:
            if heartbeat["island"] != island:
                continue
            if agent is not None and heartbeat["agent"] == agent:
                return heartbeat
            if island_level is None:
                island_level = heartbeat
        return island_level

    @classmethod
    def _live_status(cls, island: str, agent: str | None, heartbeats: list[dict[str, Any]]) -> str:
        match = cls._matching_heartbeat(island, agent, heartbeats)
        if match is None:
            return "offline"
        if not match["fresh"]:
            return "idle"
        return match["status"] or "live"

    # -- return series -----------------------------------------------------
    def _returns_dir(self) -> Path:
        return self.registry_dir / "returns" / _slug(self.experiment_id)

    def _legacy_returns_path(self) -> Path:
        return self.registry_dir / f"returns_{_slug(self.experiment_id)}.parquet"

    @staticmethod
    def _date_column(frame: pl.DataFrame) -> str | None:
        for name in ("trade_date", "date", "datetime", "timestamp"):
            if name in frame.columns:
                return name
        return None

    @staticmethod
    def _return_column(frame: pl.DataFrame) -> str | None:
        for name in ("daily_return", "return", "returns", "ret", "ret_1d"):
            if name in frame.columns:
                return name
        return None

    def _read_returns_file(self, path: Path) -> pl.DataFrame | None:
        try:
            frame = pl.read_parquet(path)
        except Exception:  # corrupt/partial parquet while a miner is writing
            return None
        if self._date_column(frame) is None or self._return_column(frame) is None:
            return None
        return frame

    def _collect_return_frames(self) -> dict[str, pl.DataFrame]:
        """Map ``trial_id`` -> daily return frame.

        Per-trial files under ``registry/returns/<experiment>/*.parquet`` win over
        the legacy monolithic ``returns_<experiment>.parquet``; within each source
        the first file that mentions a trial wins, keeping the read deterministic.
        """

        frames: dict[str, pl.DataFrame] = {}

        def absorb(frame: pl.DataFrame, default_trial_id: str | None) -> None:
            if "trial_id" in frame.columns:
                for key, part in frame.partition_by("trial_id", as_dict=True).items():
                    trial_id = key[0] if isinstance(key, tuple) else key
                    if trial_id is None:
                        continue
                    frames.setdefault(str(trial_id), part)
                return
            if default_trial_id:
                frames.setdefault(default_trial_id, frame)

        directory = self._returns_dir()
        if directory.is_dir():
            for path in sorted(directory.glob("*.parquet")):
                frame = self._read_returns_file(path)
                if frame is not None:
                    absorb(frame, path.stem)

        legacy = self._legacy_returns_path()
        if legacy.is_file():
            frame = self._read_returns_file(legacy)
            if frame is not None:
                absorb(frame, legacy.stem.removeprefix("returns_"))

        return frames

    def _curve_points(
        self, frame: pl.DataFrame, *, with_drawdown: bool, limit: int = _MAX_EQUITY_POINTS
    ) -> list[dict[str, Any]]:
        date_col = self._date_column(frame)
        return_col = self._return_column(frame)
        if date_col is None or return_col is None:
            return []

        selected = frame.select([date_col, return_col])
        if "created_at" in frame.columns:
            selected = frame.select([date_col, return_col, "created_at"]).sort("created_at")
            selected = selected.select([date_col, return_col])
        selected = selected.drop_nulls().sort(date_col)
        if selected.is_empty():
            return []
        # A trial can appear with several tiers; keep the last row per day.
        try:
            selected = selected.unique(subset=[date_col], keep="last")
        except Exception:  # pragma: no cover - very old polars
            pass

        dates = selected[date_col].to_list()
        returns = selected[return_col].to_list()
        equity = 1.0
        peak = 1.0
        raw: list[dict[str, Any]] = []
        for day, value in zip(dates, returns, strict=False):
            rate = _as_float(value)
            if rate is None:
                continue
            equity *= 1.0 + rate
            peak = max(peak, equity)
            drawdown = (equity / peak - 1.0) if peak > 0 else 0.0
            point: dict[str, Any] = {
                "date": _date_text(day),
                "equity": round(equity, 6),
            }
            if with_drawdown:
                point["drawdown"] = round(drawdown, 6)
            raw.append(point)

        indices = _sample_indices(len(raw), limit)
        return [raw[index] for index in indices]

    def _trial_curve(self, trial_id: str) -> list[dict[str, Any]]:
        frames = self._collect_return_frames()
        frame = frames.get(trial_id)
        if frame is None:
            return []
        return self._curve_points(frame, with_drawdown=True)

    # -- trial summaries ---------------------------------------------------
    def _build_trials(self) -> list[dict[str, Any]]:
        verifications = self._latest_verifications()
        summaries = [
            self._summarize_trial(trial, verifications.get(str(trial["trial_id"])))
            for trial in self._raw_trials()
        ]
        summaries.sort(key=lambda item: item.get("created_at") or "", reverse=True)
        return summaries

    @staticmethod
    def _summarize_trial(
        trial: dict[str, Any], verification: dict[str, Any] | None
    ) -> dict[str, Any]:
        metrics = trial.get("metrics") or {}
        strategy = trial.get("strategy") or {}
        metadata = trial.get("metadata") or {}
        report = (verification or {}).get("report") or {}

        cost_metrics = report.get("cost_regime_metrics") or {}
        base_metrics = cost_metrics.get("base") or {}
        trimmed_metrics = report.get("trimmed_metrics") or {}
        gates = report.get("gates") or []
        failed_gates = [str(gate.get("name")) for gate in gates if not gate.get("passed")]

        max_corr = _as_float(metadata.get("max_corr_with_existing", metadata.get("max_corr")))
        clone_flag = _as_bool(metadata.get("is_clone_warning"))
        is_clone = bool(clone_flag) or (max_corr is not None and max_corr >= _CLONE_CORR_THRESHOLD)

        overall_passed: bool | None = None
        if verification is not None:
            overall_passed = bool(verification.get("overall_passed"))
        elif report:
            overall_passed = _as_bool(report.get("overall_passed"))

        return {
            "trial_id": str(trial.get("trial_id")),
            "experiment_id": trial.get("experiment_id"),
            "strategy_name": trial.get("strategy_name"),
            "family": trial.get("strategy_family") or strategy.get("family"),
            "island": str(metadata.get("island") or "default"),
            "agent": str(
                metadata.get("agent")
                or metadata.get("agent_id")
                or metadata.get("agent_name")
                or "default"
            ),
            "created_at": trial.get("created_at"),
            "tier": trial.get("tier"),
            "rebalance_freq": strategy.get("rebalance_freq") or metadata.get("rebalance_freq"),
            "top_n": strategy.get("top_n") or metadata.get("top_n"),
            "weighting": strategy.get("weighting") or metadata.get("weighting"),
            "hypothesis": metadata.get("hypothesis") or "",
            "tier1_sharpe": _as_float(metrics.get("sharpe")),
            "tier1_cagr": _as_float(metrics.get("cagr")),
            "tier1_max_dd": _as_float(metrics.get("max_drawdown")),
            "tier1_turnover": _as_float(metrics.get("annual_turnover")),
            "exposure": _as_float(metrics.get("exposure"))
            if metrics.get("exposure") is not None
            else _as_float(metadata.get("exposure")),
            "avg_names_held": _as_float(metadata.get("avg_names_held")),
            "max_corr_with_existing": max_corr,
            "most_similar_trial_id": metadata.get("most_similar_trial_id")
            or metadata.get("most_similar"),
            "is_clone_warning": is_clone,
            "verified": verification is not None,
            "overall_passed": overall_passed,
            "base_sharpe": _as_float(base_metrics.get("sharpe")),
            "base_cagr": _as_float(base_metrics.get("cagr")),
            "trimmed_sharpe": _as_float(trimmed_metrics.get("sharpe")),
            "dsr": _as_float((verification or {}).get("dsr"))
            if (verification or {}).get("dsr") is not None
            else _as_float(report.get("dsr")),
            "pbo": _as_float((verification or {}).get("pbo"))
            if (verification or {}).get("pbo") is not None
            else _as_float(report.get("pbo")),
            "causality_passed": _as_bool((verification or {}).get("causality_passed"))
            if verification is not None
            else _as_bool(report.get("causality_passed")),
            "gates_passed": sum(1 for gate in gates if gate.get("passed")),
            "gates_total": len(gates),
            "failed_gates": failed_gates,
        }

    # -- public: overview --------------------------------------------------
    def get_overview(self) -> dict[str, Any]:
        trials = self._build_trials()
        verification_rows = self._verification_rows()
        experiment = self._experiment_row()
        heartbeats = self._heartbeats()

        islands: dict[str, dict[str, Any]] = {}
        for trial in trials:
            island_name = trial["island"]
            island = islands.setdefault(
                island_name,
                {"agents": {}, "trials": [], "live_status": None},
            )
            island["trials"].append(trial)
            agent_name = trial["agent"]
            agent = island["agents"].setdefault(
                agent_name,
                {
                    "agent": agent_name,
                    "n_trials": 0,
                    "n_verified": 0,
                    "n_passed": 0,
                    "best_sharpe": None,
                    "latest_trial_id": None,
                    "latest_strategy": None,
                    "latest_hypothesis": None,
                    "last_active": None,
                    "live_status": None,
                },
            )
            agent["n_trials"] += 1
            if trial["verified"]:
                agent["n_verified"] += 1
            if trial["overall_passed"] is True:
                agent["n_passed"] += 1
            sharpe = trial["tier1_sharpe"]
            if sharpe is not None and (
                agent["best_sharpe"] is None or sharpe > agent["best_sharpe"]
            ):
                agent["best_sharpe"] = sharpe
            if agent["latest_trial_id"] is None or (trial.get("created_at") or "") > (
                agent["last_active"] or ""
            ):
                agent["latest_trial_id"] = trial["trial_id"]
                agent["latest_strategy"] = trial["strategy_name"]
                agent["latest_hypothesis"] = trial["hypothesis"]
                agent["last_active"] = trial.get("created_at")

        # Also surface heartbeat-only islands/agents before their first trial lands.
        for hb in heartbeats:
            island_name = hb["island"]
            agent_name = hb["agent"]
            island = islands.setdefault(
                island_name,
                {"agents": {}, "trials": [], "live_status": None},
            )
            island["agents"].setdefault(
                agent_name,
                {
                    "agent": agent_name,
                    "n_trials": 0,
                    "n_verified": 0,
                    "n_passed": 0,
                    "best_sharpe": None,
                    "latest_trial_id": None,
                    "latest_strategy": None,
                    "latest_hypothesis": None,
                    "last_active": hb.get("updated_at"),
                    "live_status": None,
                },
            )

        island_summaries: list[dict[str, Any]] = []
        for island_name, island in sorted(islands.items()):
            island_trials: list[dict[str, Any]] = island["trials"]
            agents = sorted(island["agents"].values(), key=lambda item: item["agent"])
            for agent in agents:
                hb = self._matching_heartbeat(island_name, agent["agent"], heartbeats)
                agent["live_status"] = self._live_status(island_name, agent["agent"], heartbeats)
                agent["step"] = hb.get("step") if hb else None
                agent["max_steps"] = hb.get("max_steps") if hb else None
                agent["current_action"] = hb.get("current_action") if hb else None
                if hb and hb.get("updated_at"):
                    agent["last_active"] = self._best(
                        [agent.get("last_active"), hb.get("updated_at")], textual=True
                    )
            island_hb = self._matching_heartbeat(island_name, None, heartbeats)
            island_summaries.append(
                {
                    "island": island_name,
                    "agents": agents,
                    "n_trials": len(island_trials),
                    "n_verified": sum(1 for item in island_trials if item["verified"]),
                    "n_passed": sum(1 for item in island_trials if item["overall_passed"] is True),
                    "best_sharpe": self._best([item["tier1_sharpe"] for item in island_trials]),
                    "last_active": self._best(
                        [item.get("created_at") for item in island_trials]
                        + ([island_hb.get("updated_at")] if island_hb else []),
                        textual=True,
                    ),
                    "live_status": self._live_status(island_name, None, heartbeats),
                    "step": island_hb.get("step") if island_hb else None,
                    "max_steps": island_hb.get("max_steps") if island_hb else None,
                    "current_action": island_hb.get("current_action") if island_hb else None,
                }
            )

        n_verified = len({row["trial_id"] for row in verification_rows if row["trial_id"]})
        n_passed = len(
            {
                row["trial_id"]
                for row in verification_rows
                if row["trial_id"] and row.get("overall_passed")
            }
        )
        n_eff = self._last_non_null(verification_rows, "n_eff")
        pbo = self._last_non_null(verification_rows, "pbo")
        if n_eff is None or pbo is None:
            summary = self._mining_summary()
            n_eff = n_eff if n_eff is not None else _as_float(summary.get("n_eff"))
            pbo = pbo if pbo is not None else _as_float(summary.get("pbo"))

        return _jsonable(
            {
                "experiment_id": self.experiment_id,
                "frozen": bool(experiment and experiment.get("frozen_at")),
                "n_trials": len(trials),
                "n_verified": n_verified,
                "n_verified_passed": n_passed,
                "n_holdout_runs": self._holdout_count(),
                "n_eff": n_eff,
                "pbo": pbo,
                "best_tier1_sharpe": self._best([item["tier1_sharpe"] for item in trials]),
                "best_verified_base_sharpe": self._best(
                    [item["base_sharpe"] for item in trials if item["verified"]]
                ),
                "updated_at_utc": _utc_now(),
                "islands": island_summaries,
            }
        )

    @staticmethod
    def _best(values: list[Any], *, textual: bool = False) -> Any:
        cleaned = [value for value in values if value is not None]
        if not cleaned:
            return None
        if textual:
            return max(str(value) for value in cleaned)
        numeric = [value for value in cleaned if isinstance(value, (int, float))]
        return max(numeric) if numeric else None

    @staticmethod
    def _last_non_null(rows: list[dict[str, Any]], key: str) -> float | None:
        for row in reversed(rows):
            value = _as_float(row.get(key))
            if value is not None:
                return value
        return None

    # -- public: trials ----------------------------------------------------
    def get_trials(
        self, island: str | None = None, agent: str | None = None
    ) -> list[dict[str, Any]]:
        trials = self._build_trials()
        if island:
            trials = [item for item in trials if item["island"] == island]
        if agent:
            trials = [item for item in trials if item["agent"] == agent]
        return _jsonable(trials)

    def get_trial_detail(self, trial_id: str) -> dict[str, Any] | None:
        trials = self._build_trials()
        summary = next((item for item in trials if item["trial_id"] == trial_id), None)
        if summary is None:
            return None

        raw = next(
            (trial for trial in self._raw_trials() if str(trial.get("trial_id")) == trial_id),
            None,
        )
        if raw is None:  # the registry changed between the two reads
            return None

        metadata = raw.get("metadata") or {}
        verification_row = self._latest_verifications().get(trial_id)
        report = (verification_row or {}).get("report") or {}

        verification: dict[str, Any] | None = None
        if verification_row is not None:
            gates = []
            for gate in report.get("gates") or []:
                gates.append(
                    {
                        "name": gate.get("name"),
                        "passed": bool(gate.get("passed")),
                        "status": gate.get("status") or ("PASS" if gate.get("passed") else "FAIL"),
                        "summary": gate.get("summary"),
                        "details": gate.get("details") or {},
                    }
                )
            verification = {
                "verification_id": verification_row.get("verification_id"),
                "created_at": verification_row.get("created_at"),
                "overall_passed": bool(verification_row.get("overall_passed")),
                "dsr": _as_float(verification_row.get("dsr"))
                if verification_row.get("dsr") is not None
                else _as_float(report.get("dsr")),
                "n_eff": _as_float(verification_row.get("n_eff"))
                if verification_row.get("n_eff") is not None
                else _as_float(report.get("n_eff")),
                "pbo": _as_float(verification_row.get("pbo"))
                if verification_row.get("pbo") is not None
                else _as_float(report.get("pbo")),
                "causality_passed": bool(verification_row.get("causality_passed")),
                "cost_regime_metrics": report.get("cost_regime_metrics") or {},
                "trimmed_metrics": report.get("trimmed_metrics"),
                "delay_metrics": report.get("delay_metrics") or {},
                "regime_breakdown": report.get("regime_breakdown") or {},
                "gates": gates,
                "gate_order": list(_GATE_ORDER),
                "cost_profile_order": list(_COST_PROFILE_ORDER),
            }

        detail = dict(summary)
        detail.update(
            {
                "strategy": raw.get("strategy") or {},
                "strategy_family": raw.get("strategy_family"),
                "tier1_metrics": raw.get("metrics") or {},
                "start_date": raw.get("start_date"),
                "end_date": raw.get("end_date"),
                "cost_profile": raw.get("cost_profile"),
                "fill_mode": raw.get("fill_mode"),
                "num_trades": (raw.get("metrics") or {}).get("num_trades"),
                "metadata": metadata,
                "verification": verification,
                "candidate_path": self._candidate_path(trial_id, metadata),
                "candidate_source": self._candidate_source(trial_id, metadata),
                "equity_curve": self._trial_curve(trial_id),
            }
        )
        return _jsonable(detail)

    # -- public: curves ----------------------------------------------------
    def get_equity_curves(
        self,
        trial_ids: list[str] | None = None,
        island: str | None = None,
        limit: int = 8,
    ) -> list[dict[str, Any]]:
        summaries = self._build_trials()
        by_id = {item["trial_id"]: item for item in summaries}

        if trial_ids:
            selected = [by_id[item] for item in trial_ids if item in by_id]
        else:
            pool = summaries
            if island:
                pool = [item for item in pool if item["island"] == island]
            ranked = sorted(
                pool,
                key=lambda item: (
                    item["tier1_sharpe"] is not None,
                    item["tier1_sharpe"] if item["tier1_sharpe"] is not None else -1e9,
                ),
                reverse=True,
            )
            selected = ranked[: max(int(limit), 1)]

        frames = self._collect_return_frames()
        curves: list[dict[str, Any]] = []
        for item in selected:
            frame = frames.get(item["trial_id"])
            if frame is None:
                continue
            points = self._curve_points(frame, with_drawdown=False)
            if not points:
                continue
            curves.append(
                {
                    "trial_id": item["trial_id"],
                    "strategy_name": item["strategy_name"],
                    "island": item["island"],
                    "agent": item["agent"],
                    "sharpe": item["tier1_sharpe"],
                    "base_sharpe": item["base_sharpe"],
                    "overall_passed": item["overall_passed"],
                    "total_return": (round(points[-1]["equity"] - 1.0, 6) if points else None),
                    "points": points,
                }
            )
        return _jsonable(curves)

    # -- public: agent feedback ------------------------------------------
    def get_feedback(
        self,
        island: str | None = None,
        agent: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """Newest-first feedback records for the Agent Feedback panel."""

        records = load_feedback(
            self.project_root,
            island=island,
            agent=agent,
            limit=max(int(limit), 0),
        )
        return _jsonable(records)

    # -- public: activity feed --------------------------------------------
    def get_activity_feed(self, limit: int = 40, island: str | None = None) -> list[dict[str, Any]]:
        trials = self._build_trials()
        by_id = {item["trial_id"]: item for item in trials}
        events: list[dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()

        log_path = self.reports_dir / _slug(self.experiment_id) / "research_log.jsonl"
        log_entries = self._read_log(log_path)
        for entry in log_entries:
            event_name = str(entry.get("event") or "").strip()
            lowered = event_name.lower()
            trial_id = str(entry.get("trial_id") or "")
            trial = by_id.get(trial_id)
            island_name = str(
                entry.get("island") or (trial["island"] if trial else "") or "default"
            )
            agent_name = str(entry.get("agent") or (trial["agent"] if trial else "default"))
            timestamp = entry.get("timestamp")
            strategy_name = entry.get("strategy_name") or (
                trial["strategy_name"] if trial else None
            )

            if lowered in _VERIFIED_EVENTS:
                passed = _as_bool(entry.get("overall_passed"))
                kind = (
                    "VERIFIED PASS"
                    if passed is True
                    else "VERIFIED FAIL"
                    if passed is False
                    else "VERIFIED"
                )
                dedupe_key = ("VERIFIED", trial_id)
                failed = entry.get("failed_gates") or []
                message = (
                    "all gates passed"
                    if passed is True
                    else f"{len(failed)} gate(s) failed: {', '.join(map(str, failed))}"
                    if failed
                    else "verification recorded"
                )
                events.append(
                    self._event(
                        kind=kind,
                        event=event_name or "verify",
                        timestamp=timestamp,
                        trial_id=trial_id or None,
                        strategy_name=strategy_name,
                        island=island_name,
                        agent=agent_name,
                        message=message,
                        hypothesis=entry.get("hypothesis")
                        or (trial["hypothesis"] if trial else ""),
                        sharpe=entry.get("base_sharpe", entry.get("sharpe")),
                        failed_gates=failed,
                    )
                )
            elif lowered in _MINED_EVENTS:
                kind = "MINED"
                dedupe_key = ("MINED", trial_id)
                events.append(
                    self._event(
                        kind=kind,
                        event=event_name or "mine_candidate",
                        timestamp=timestamp,
                        trial_id=trial_id or None,
                        strategy_name=strategy_name,
                        island=island_name,
                        agent=agent_name,
                        message=f"Tier 1 Sharpe {_fmt_number(entry.get('sharpe'))}",
                        hypothesis=entry.get("hypothesis")
                        or (trial["hypothesis"] if trial else ""),
                        sharpe=entry.get("sharpe"),
                    )
                )
            elif "holdout" in lowered:
                kind = "HOLDOUT"
                dedupe_key = ("HOLDOUT", trial_id)
                events.append(
                    self._event(
                        kind=kind,
                        event=event_name,
                        timestamp=timestamp,
                        trial_id=trial_id or None,
                        strategy_name=strategy_name,
                        island=island_name,
                        agent=agent_name,
                        message=str(entry.get("message") or "holdout recorded"),
                        hypothesis=entry.get("hypothesis"),
                        sharpe=entry.get("sharpe"),
                    )
                )
            else:
                kind = (event_name or "EVENT").upper()
                dedupe_key = (kind, trial_id or timestamp or "")
                events.append(
                    self._event(
                        kind=kind,
                        event=event_name,
                        timestamp=timestamp,
                        trial_id=trial_id or None,
                        strategy_name=strategy_name,
                        island=island_name,
                        agent=agent_name,
                        message=str(entry.get("message") or event_name or "event"),
                        hypothesis=entry.get("hypothesis"),
                        sharpe=entry.get("sharpe"),
                    )
                )
            seen.add(dedupe_key)

        # Registry events are the fallback when no research log exists (or is
        # truncated) and guarantee the feed reflects trials written by any agent.
        for trial in trials:
            key = ("MINED", trial["trial_id"])
            if key in seen:
                continue
            seen.add(key)
            events.append(
                self._event(
                    kind="MINED",
                    event="log_trial",
                    timestamp=trial.get("created_at"),
                    trial_id=trial["trial_id"],
                    strategy_name=trial.get("strategy_name"),
                    island=trial["island"],
                    agent=trial["agent"],
                    message=f"Tier 1 Sharpe {_fmt_number(trial.get('tier1_sharpe'))}",
                    hypothesis=trial.get("hypothesis"),
                    sharpe=trial.get("tier1_sharpe"),
                )
            )

        for row in self._verification_rows():
            trial_id = str(row.get("trial_id") or "")
            key = ("VERIFIED", trial_id)
            if key in seen:
                continue
            seen.add(key)
            trial = by_id.get(trial_id)
            report = row.get("report") or {}
            failed = [
                str(gate.get("name"))
                for gate in report.get("gates") or []
                if not gate.get("passed")
            ]
            passed = bool(row.get("overall_passed"))
            events.append(
                self._event(
                    kind="VERIFIED PASS" if passed else "VERIFIED FAIL",
                    event="verification",
                    timestamp=row.get("created_at"),
                    trial_id=trial_id or None,
                    strategy_name=(trial or {}).get("strategy_name"),
                    island=(trial or {}).get("island", "default"),
                    agent=(trial or {}).get("agent", "default"),
                    message="all gates passed"
                    if passed
                    else f"{len(failed)} gate(s) failed: {', '.join(failed)}"
                    if failed
                    else "verification recorded",
                    hypothesis=(trial or {}).get("hypothesis"),
                    sharpe=(report.get("cost_regime_metrics") or {}).get("base", {}).get("sharpe"),
                    failed_gates=failed,
                )
            )

        for heartbeat in self._heartbeats():
            action = (
                heartbeat.get("current_action")
                or heartbeat.get("step")
                or heartbeat.get("status")
                or "heartbeat"
            )
            events.append(
                self._event(
                    kind="HEARTBEAT",
                    event="heartbeat",
                    timestamp=heartbeat.get("updated_at"),
                    trial_id=None,
                    strategy_name=None,
                    island=heartbeat["island"],
                    agent=heartbeat["agent"],
                    message=str(action),
                    hypothesis=None,
                    sharpe=None,
                    status="live" if heartbeat["fresh"] else "idle",
                )
            )

        for record in self.get_feedback(island=island, limit=max(int(limit), 0)):
            severity = str(record.get("severity") or "medium")
            status = "fail" if severity in {"high", "blocker"} else "warn"
            events.append(
                self._event(
                    kind="feedback",
                    event=str(record.get("category") or "feedback"),
                    timestamp=record.get("timestamp"),
                    trial_id=record.get("trial_id"),
                    strategy_name=None,
                    island=str(record.get("island") or "default"),
                    agent=str(record.get("agent") or "default"),
                    message=str(record.get("title") or "agent feedback"),
                    hypothesis=record.get("detail"),
                    sharpe=None,
                    status=status,
                )
            )

        if island:
            events = [item for item in events if item["island"] == island]

        events.sort(
            key=lambda item: self._timestamp_sort_key(item.get("timestamp")),
            reverse=True,
        )
        return _jsonable(events[: max(int(limit), 0)])

    @staticmethod
    def _read_log(path: Path) -> list[dict[str, Any]]:
        if not path.is_file():
            return []
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        entries: list[dict[str, Any]] = []
        for line in lines[-1000:]:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if isinstance(entry, dict):
                entries.append(entry)
        return entries

    @staticmethod
    def _timestamp_sort_key(value: Any) -> tuple[int, float]:
        parsed = _as_datetime(value)
        return (0, parsed.timestamp()) if parsed is not None else (1, 0.0)

    @staticmethod
    def _event(
        *,
        kind: str,
        event: str | None,
        timestamp: Any,
        trial_id: str | None,
        strategy_name: str | None,
        island: str,
        agent: str,
        message: str,
        hypothesis: Any,
        sharpe: Any,
        failed_gates: list[Any] | None = None,
        status: str | None = None,
    ) -> dict[str, Any]:
        lowered = kind.lower()
        if status is None:
            if "pass" in lowered:
                status = "pass"
            elif "fail" in lowered:
                status = "fail"
            elif kind == "MINED":
                status = "info"
            else:
                status = "neutral"
        return {
            "id": f"{kind}:{trial_id or ''}:{timestamp or ''}",
            "kind": kind,
            "event": event,
            "timestamp": timestamp,
            "trial_id": trial_id,
            "strategy_name": strategy_name,
            "island": island,
            "agent": agent,
            "message": message,
            "hypothesis": hypothesis,
            "sharpe": _as_float(sharpe),
            "failed_gates": failed_gates or [],
            "status": status,
        }

    # -- candidate source --------------------------------------------------
    def _candidate_path(self, trial_id: str, metadata: dict[str, Any]) -> Path | None:
        raw = metadata.get("candidate_path")
        recipe_path: Path | None = None
        if raw:
            path = Path(str(raw))
            if not path.is_absolute():
                path = self.project_root / path
            if path.is_file():
                return path
            recipe_path = self.registry_dir / "candidates" / path.name
            if recipe_path.is_file():
                return recipe_path
        fallback = self.registry_dir / "candidates" / f"{trial_id}.py"
        if fallback.is_file():
            return fallback
        return recipe_path if recipe_path is not None and recipe_path.is_file() else None

    def _candidate_source(self, trial_id: str, metadata: dict[str, Any]) -> str | None:
        path = self._candidate_path(trial_id, metadata)
        if path is None:
            return None
        try:
            return path.read_text(encoding="utf-8", errors="replace")[:_MAX_SOURCE_CHARS]
        except OSError:
            return None
