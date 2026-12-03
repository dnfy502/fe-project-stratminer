"""Read-only data provider for the localhost research dashboard.

The dashboard is an observer, never a participant: every read here goes through
a short-lived read-only SQLite connection or a plain file read, so a live mining
run can keep appending while the browser polls every few seconds. Missing
artifacts are normal (a fresh checkout has no database, an experiment may have no
verification yet), so every accessor degrades to an empty structure rather than
raising.
"""

from __future__ import annotations

import difflib
import json
import math
import os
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

# -- OpenCode live-session reader -------------------------------------------
_OPENCODE_SCAN_LIMIT = 200
_OPENCODE_LIVE_BUSY_WINDOW_MS = 600_000
_OPENCODE_LIVE_RECENT_WINDOW_MS = 45_000
_OPENCODE_DEFAULT_DB = Path(".local") / "share" / "opencode" / "opencode.db"
_ACTIVE_HEARTBEAT_STATUSES = {
    "mining",
    "verifying",
    "verification",
    "researching",
    "research",
    "scoring",
    "running",
    "busy",
    "exploring",
    "planning",
    "live",
}

# Tokens that must never reach the browser: bearer headers, provider keys and
# webhook secrets. The replacement keeps the surrounding command readable.
_TOKEN_SECRET_PATTERNS = (
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-+/=]{6,}"),
    re.compile(r"\bsk-[A-Za-z0-9._\-]{6,}"),
    re.compile(r"\bghp_[A-Za-z0-9_]{6,}"),
    re.compile(r"\bAIza[A-Za-z0-9_\-]{8,}"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{5,}"),
)
_KEY_VALUE_SECRET_RE = re.compile(
    r"(?i)\b([A-Z0-9_]*(?:API_?KEY|SECRET|TOKEN|PASS(?:WORD)?|AUTH(?:ORIZATION)?|COOKIE|"
    r"PRIVATE_KEY)[A-Z0-9_]*)\s*([:=])\s*(['\"]?)[^\s'\",;]{6,}\3"
)
_INLINE_SECRET_FLAG_RE = re.compile(
    r"(?i)(--(?:token|api-key|apikey|password|secret|auth)\s+)(['\"]?)[^\s'\"]{4,}\2"
)
_INLINE_AUTH_RE = re.compile(r"(?i)(authorization\s*:\s*)\S+")


def _redact_secrets(text: str) -> str:
    """Scrub bearer tokens, provider keys and ``KEY=value`` credentials."""

    redacted = str(text)
    for pattern in _TOKEN_SECRET_PATTERNS:
        redacted = pattern.sub("<REDACTED>", redacted)
    redacted = _KEY_VALUE_SECRET_RE.sub(r"\1\2<REDACTED>", redacted)
    redacted = _INLINE_SECRET_FLAG_RE.sub(r"\1<REDACTED>", redacted)
    redacted = _INLINE_AUTH_RE.sub(r"\1<REDACTED>", redacted)
    return redacted


def _truncate(value: Any, limit: int) -> str | None:
    if value is None:
        return None
    text = str(value)
    if len(text) <= limit:
        return text
    if limit <= 1:
        return text[:limit]
    return text[: limit - 1].rstrip() + "…"


def _code_excerpt(value: Any, max_lines: int, max_chars: int) -> str | None:
    if value is None:
        return None
    text = str(value)
    if not text.strip():
        return None
    excerpt = "\n".join(text.splitlines()[:max_lines])
    return _truncate(excerpt, max_chars)


def _unified_diff(
    before: Any,
    after: Any,
    *,
    path: str | None = None,
    max_lines: int = 35,
    max_chars: int = 1600,
) -> str | None:
    diff_lines = list(
        difflib.unified_diff(
            str(before or "").splitlines(),
            str(after or "").splitlines(),
            fromfile=path or "before",
            tofile=path or "after",
            lineterm="",
            n=2,
        )
    )
    if not diff_lines:
        return None
    return _truncate("\n".join(diff_lines[:max_lines]), max_chars)


def _token_pattern(value: str | None) -> re.Pattern[str] | None:
    normalized = (value or "").strip()
    if not normalized or normalized.lower() == "default":
        return None
    return re.compile(
        r"(?<![A-Za-z0-9_])" + re.escape(normalized) + r"(?![A-Za-z0-9_])",
        re.IGNORECASE,
    )


def _stream_event(
    *,
    event_id: str,
    kind: str,
    title: str,
    timestamp: Any,
    status: str = "info",
    text: Any = None,
    command: Any = None,
    output: Any = None,
    file_path: Any = None,
    code_preview: Any = None,
    trial_id: Any = None,
    strategy_name: Any = None,
    sharpe: Any = None,
) -> dict[str, Any]:
    """One normalized agent-stream event (secrets are scrubbed on finalize)."""

    return {
        "id": event_id,
        "seq": 0,
        "kind": kind,
        "title": title,
        "timestamp": timestamp,
        "status": status,
        "text": text,
        "command": command,
        "output": output,
        "file_path": file_path,
        "code_preview": code_preview,
        "trial_id": trial_id,
        "strategy_name": strategy_name,
        "sharpe": sharpe,
    }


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

    def __init__(
        self,
        project_root: Path,
        experiment_id: str | None = None,
        opencode_db_path: Path | None = None,
    ) -> None:
        self.project_root = Path(project_root)
        self.registry_dir = self.project_root / "registry"
        self.reports_dir = self.project_root / "reports"
        self.db_path = self.registry_dir / "trials.sqlite"
        self._experiment_id = experiment_id or self._discover_experiment_id()
        self.opencode_db_path = self._resolve_opencode_db_path(opencode_db_path)

    @staticmethod
    def _resolve_opencode_db_path(explicit: Path | None) -> Path:
        if explicit is not None:
            return Path(explicit)
        env_value = os.environ.get("STRATMINER_OPENCODE_DB")
        if env_value:
            return Path(env_value).expanduser()
        return Path.home() / _OPENCODE_DEFAULT_DB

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

    # -- OpenCode live-session reader --------------------------------------
    def _opencode_query(self, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        """Read-only query against OpenCode's v2 SQLite DB, never raising."""

        path = Path(self.opencode_db_path)
        if not path.is_file():
            return []
        try:
            uri = path.resolve().as_uri() + "?mode=ro"
            connection = sqlite3.connect(uri, uri=True, timeout=3.0)
        except (sqlite3.Error, OSError, ValueError):
            return []
        try:
            connection.row_factory = sqlite3.Row
            try:
                return connection.execute(sql, params).fetchall()
            except sqlite3.Error:
                return []
        finally:
            connection.close()

    def _opencode_session_rows(self) -> list[sqlite3.Row]:
        return self._opencode_query(
            "SELECT id, title, directory, model, agent, time_created, time_updated, "
            "time_busy, time_idle, idle_outcome FROM session_v2 "
            "ORDER BY time_updated DESC LIMIT ?",
            (_OPENCODE_SCAN_LIMIT,),
        )

    @staticmethod
    def _opencode_is_live(row: Any, now_ms: int) -> bool:
        time_updated = _as_int(row["time_updated"]) or 0
        time_busy = _as_int(row["time_busy"])
        time_idle = _as_int(row["time_idle"])
        busy_live = (
            time_busy is not None
            and (time_idle is None or time_busy > time_idle)
            and now_ms - time_updated <= _OPENCODE_LIVE_BUSY_WINDOW_MS
        )
        return busy_live or now_ms - time_updated <= _OPENCODE_LIVE_RECENT_WINDOW_MS

    def _opencode_directory_relevant(self, directory: Any) -> bool:
        if not directory:
            return False
        text = str(directory)
        try:
            project = self.project_root.resolve()
        except (OSError, RuntimeError):
            project = self.project_root
        try:
            resolved = Path(text).expanduser().resolve()
        except (OSError, RuntimeError, ValueError):
            resolved = None
        if resolved is not None and (
            resolved == project or project in resolved.parents or resolved in project.parents
        ):
            return True
        lowered = text.lower()
        markers = {"stratminer", project.name.lower(), project.parent.name.lower()}
        return any(marker and marker in lowered for marker in markers)

    def _opencode_mentions(self, session_id: str, patterns: list[re.Pattern[str]]) -> bool:
        if not patterns:
            return False
        rows = self._opencode_query(
            "SELECT p.data FROM session_part p JOIN session_message m "
            "ON m.id = p.message_id "
            "WHERE p.session_id = ? AND m.type = 'assistant' AND p.type = 'tool' "
            "ORDER BY m.seq DESC, p.ordinal DESC LIMIT 30",
            (session_id,),
        )
        for row in rows:
            payload = row["data"]
            text = payload if isinstance(payload, str) else json.dumps(_jsonable(payload))
            if any(pattern.search(text) for pattern in patterns):
                return True
        return False

    def _match_opencode_session(
        self, island: str | None, agent: str | None
    ) -> dict[str, Any] | None:
        sessions = self._opencode_session_rows()
        if not sessions:
            return None

        island_pattern = _token_pattern(island)
        agent_pattern = _token_pattern(agent)
        patterns = [pattern for pattern in (island_pattern, agent_pattern) if pattern is not None]
        now_ms = int(datetime.now(UTC).timestamp() * 1000)

        candidates: list[dict[str, Any]] = []
        for row in sessions:
            title = str(row["title"] or "")
            title_score = 0
            if island_pattern is not None and island_pattern.search(title):
                title_score += 100
            if agent_pattern is not None and agent_pattern.search(title):
                title_score += 80
            directory_relevant = self._opencode_directory_relevant(row["directory"])
            candidates.append(
                {
                    "row": dict(row),
                    "score": title_score + (25 if directory_relevant else 0),
                    "title_score": title_score,
                    "directory_relevant": directory_relevant,
                    "is_live": self._opencode_is_live(row, now_ms),
                }
            )

        max_title_score = max(candidate["title_score"] for candidate in candidates)
        if patterns and max_title_score < 80:
            relevant = sorted(
                (c for c in candidates if c["directory_relevant"]),
                key=lambda c: _as_int(c["row"].get("time_updated")) or 0,
                reverse=True,
            )[:15]
            for candidate in relevant:
                if self._opencode_mentions(str(candidate["row"]["id"]), patterns):
                    candidate["score"] += 50

        threshold = 50 if patterns else 25
        qualified = [candidate for candidate in candidates if candidate["score"] >= threshold]
        if not qualified:
            return None
        qualified.sort(
            key=lambda c: (
                c["title_score"] > 0,
                c["is_live"],
                c["score"],
                _as_int(c["row"].get("time_updated")) or 0,
            ),
            reverse=True,
        )
        return qualified[0]

    @staticmethod
    def _opencode_model_display(raw: Any) -> str | None:
        payload = _loads(raw, {})
        if isinstance(payload, dict):
            provider = payload.get("providerID") or payload.get("provider")
            model = payload.get("id") or payload.get("modelID") or payload.get("name")
            if provider and model:
                return f"{provider}/{model}"
            if model:
                return str(model)
            if provider:
                return str(provider)
        if isinstance(raw, str) and raw.strip() and not raw.strip().startswith("{"):
            return raw.strip()
        return None

    @staticmethod
    def _opencode_tool_event(row: sqlite3.Row, payload: dict[str, Any], timestamp: Any) -> dict:
        state = payload.get("state") or {}
        if not isinstance(state, dict):
            state = {}
        status = str(state.get("status") or "info")
        if status not in {"running", "completed", "error"}:
            status = "info"
        tool_input = state.get("input") or {}
        if not isinstance(tool_input, dict):
            tool_input = {}
        name = str(payload.get("name") or "tool")
        content = state.get("content") or []
        output_text = "\n".join(
            str(part.get("text", ""))
            for part in content
            if isinstance(part, dict) and part.get("text")
        )
        output = _truncate(output_text, 600) or None

        path_value = None
        for key in ("path", "filePath", "filename", "file_path"):
            if tool_input.get(key):
                path_value = str(tool_input[key])
                break
        try:
            basename = Path(path_value).name if path_value else None
        except (OSError, ValueError):
            basename = None

        command = None
        code_preview = None
        if name in {"shell", "bash"}:
            raw_command = str(tool_input.get("command") or tool_input.get("cmd") or "")
            command = _truncate(raw_command, 400)
            lowered = raw_command.lower()
            if "stratminer mine" in lowered:
                kind, title = "tool_mine", "stratminer mine"
            elif "stratminer verify" in lowered:
                kind, title = "tool_verify", "stratminer verify"
            elif "stratminer inspect" in lowered or "stratminer history" in lowered:
                kind, title = "tool_inspect", "stratminer inspect"
            elif "stratminer feedback" in lowered:
                kind, title = "tool_feedback", "stratminer feedback"
            else:
                kind, title = "tool_shell", "shell"
            text = _truncate(raw_command, 400)
        elif name in {"write", "create"}:
            kind, title = "tool_code", (f"write · {basename}" if basename else "write")
            body = tool_input.get("content") or tool_input.get("text") or ""
            code_preview = _code_excerpt(body, 40, 1600)
            text = title
        elif name in {"edit", "patch", "replace"}:
            kind, title = "tool_code", (f"edit · {basename}" if basename else "edit")
            old_text = tool_input.get("oldString") or tool_input.get("old_string") or ""
            new_text = tool_input.get("newString") or tool_input.get("new_string") or ""
            code_preview = _unified_diff(
                old_text, new_text, path=basename, max_lines=35, max_chars=1400
            )
            text = title
        elif name in {"read", "glob", "grep", "list"}:
            kind = "tool"
            title = f"{name} · {basename}" if basename else name
            text = title
        else:
            kind, title, text = "tool", name, name

        return _stream_event(
            event_id=f"oc:{row['message_id']}:{row['ordinal']}",
            kind=kind,
            title=title,
            timestamp=timestamp,
            status=status,
            text=text,
            command=command,
            output=output,
            file_path=basename,
            code_preview=code_preview,
        )

    def _opencode_events(self, session_id: str, limit: int) -> list[dict[str, Any]]:
        rows = self._opencode_query(
            "SELECT p.message_id, p.ordinal, p.type, p.time_created, p.data "
            "FROM session_part p JOIN session_message m ON m.id = p.message_id "
            "WHERE p.session_id = ? AND m.type = 'assistant' "
            "ORDER BY m.seq ASC, p.ordinal ASC",
            (session_id,),
        )
        events: list[dict[str, Any]] = []
        for row in rows:
            payload = _loads(row["data"], {})
            if not isinstance(payload, dict):
                continue
            part_type = row["type"] or payload.get("type")
            created = _as_datetime(row["time_created"])
            timestamp = created.isoformat() if created is not None else None
            if part_type == "reasoning":
                text = _truncate(payload.get("text"), 900)
                if not text:
                    continue
                events.append(
                    _stream_event(
                        event_id=f"oc:{row['message_id']}:{row['ordinal']}",
                        kind="reasoning",
                        title="Thinking",
                        timestamp=timestamp,
                        status="info",
                        text=text,
                    )
                )
            elif part_type == "text":
                text = _truncate(payload.get("text"), 1200)
                if not text:
                    continue
                events.append(
                    _stream_event(
                        event_id=f"oc:{row['message_id']}:{row['ordinal']}",
                        kind="assistant",
                        title="Research Note",
                        timestamp=timestamp,
                        status="info",
                        text=text,
                    )
                )
            elif part_type == "tool":
                events.append(self._opencode_tool_event(row, payload, timestamp))
        selected = events[-limit:] if limit > 0 else []
        return self._finalize_events(selected)

    # -- per-agent stream files --------------------------------------------
    def _stream_file_paths(self, island: str | None, agent: str | None) -> list[Path]:
        directory = self.registry_dir / "islands"
        paths: list[Path] = []
        if island:
            paths.append(directory / f"{_slug(island)}.stream.jsonl")
        if agent:
            paths.append(directory / f"{_slug(agent)}.stream.jsonl")
        return paths

    def _stream_file_events(self, path: Path, limit: int) -> list[dict[str, Any]]:
        if not path.is_file():
            return []
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        records: list[dict[str, Any]] = []
        for line in lines[-(max(limit, 1) * 4) :]:
            stripped = line.strip()
            if not stripped:
                continue
            try:
                payload = json.loads(stripped)
            except ValueError:
                continue
            if isinstance(payload, dict):
                records.append(payload)

        events: list[dict[str, Any]] = []
        for index, payload in enumerate(records[-limit:] if limit > 0 else [], start=1):
            kind = str(payload.get("kind") or payload.get("event") or "event")
            title = str(payload.get("title") or payload.get("message") or kind)
            raw_timestamp = (
                payload.get("timestamp") or payload.get("time") or payload.get("created_at")
            )
            parsed = _as_datetime(raw_timestamp)
            timestamp = parsed.isoformat() if parsed is not None else (
                str(raw_timestamp) if raw_timestamp else None
            )
            events.append(
                _stream_event(
                    event_id=str(payload.get("id") or f"stream:{path.name}:{index}"),
                    kind=kind,
                    title=title,
                    timestamp=timestamp,
                    status=str(payload.get("status") or "info"),
                    text=_truncate(
                        payload.get("text") or payload.get("message") or payload.get("detail"),
                        1200,
                    ),
                    command=_truncate(payload.get("command"), 400),
                    output=_truncate(payload.get("output") or payload.get("stdout"), 600),
                    file_path=payload.get("file_path") or payload.get("path"),
                    code_preview=_truncate(
                        payload.get("code_preview") or payload.get("code"), 1600
                    ),
                    trial_id=payload.get("trial_id"),
                    strategy_name=payload.get("strategy_name"),
                    sharpe=_as_float(payload.get("sharpe")),
                )
            )
        return self._finalize_events(events)

    @staticmethod
    def _finalize_events(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
        finalized: list[dict[str, Any]] = []
        for index, event in enumerate(events, start=1):
            record = dict(event)
            record["seq"] = index
            for key in ("title", "text", "command", "output", "file_path", "code_preview"):
                value = record.get(key)
                if isinstance(value, str):
                    record[key] = _redact_secrets(value)
            finalized.append(record)
        return finalized

    # -- reconstructed agent timeline --------------------------------------
    def _agent_trials(self, island: str | None, agent: str | None) -> list[dict[str, Any]]:
        trials = self._build_trials()
        selected = [
            trial
            for trial in trials
            if (island is None or trial["island"] == island)
            and (agent is None or trial["agent"] == agent)
        ]
        selected.sort(key=lambda item: (str(item.get("created_at") or ""), item["trial_id"]))
        return selected

    def _agent_timeline(
        self,
        agent_trials: list[dict[str, Any]],
        island: str | None,
        agent: str | None,
        limit: int,
    ) -> list[dict[str, Any]]:
        raw_by_id = {str(trial.get("trial_id")): trial for trial in self._raw_trials()}
        verifications = self._latest_verifications()
        events: list[dict[str, Any]] = []
        previous_source: dict[str, str] = {}

        for trial in agent_trials:
            trial_id = trial["trial_id"]
            raw = raw_by_id.get(trial_id) or {}
            metadata = raw.get("metadata") or {}
            source = self._candidate_source(trial_id, metadata)
            candidate = self._candidate_path(trial_id, metadata)
            filename = candidate.name if candidate is not None else None

            code_preview = None
            prior = previous_source.get(trial["agent"])
            if source:
                if prior is not None and prior != source:
                    code_preview = _unified_diff(
                        prior, source, path=filename, max_lines=35, max_chars=1600
                    ) or _code_excerpt(source, 28, 1200)
                else:
                    code_preview = _code_excerpt(source, 28, 1200)
                previous_source[trial["agent"]] = source

            hypothesis = trial.get("hypothesis") or (
                f"Tier 1 Sharpe {_fmt_number(trial.get('tier1_sharpe'))}"
            )
            events.append(
                _stream_event(
                    event_id=f"trial:{trial_id}:mined",
                    kind="trial_mined",
                    title=str(trial.get("strategy_name") or trial_id),
                    timestamp=trial.get("created_at"),
                    status="info",
                    text=_truncate(hypothesis, 1200),
                    file_path=filename,
                    code_preview=code_preview,
                    trial_id=trial_id,
                    strategy_name=trial.get("strategy_name"),
                    sharpe=_as_float(trial.get("tier1_sharpe")),
                )
            )

            verification = verifications.get(trial_id)
            if verification is not None:
                passed = bool(verification.get("overall_passed"))
                failed = trial.get("failed_gates") or []
                parts = [
                    f"Base Sharpe {_fmt_number(trial.get('base_sharpe'))}",
                    f"trimmed {_fmt_number(trial.get('trimmed_sharpe'))}",
                    f"DSR {_fmt_number(trial.get('dsr'))}",
                    f"PBO {_fmt_number(trial.get('pbo'))}",
                ]
                if failed:
                    parts.append("failed gates: " + ", ".join(map(str, failed)))
                events.append(
                    _stream_event(
                        event_id=f"trial:{trial_id}:verification",
                        kind="verification",
                        title=f"Tier 2 Verification · {'PASS' if passed else 'FAIL'}",
                        timestamp=verification.get("created_at") or trial.get("created_at"),
                        status="pass" if passed else "fail",
                        text=" · ".join(parts),
                        trial_id=trial_id,
                        strategy_name=trial.get("strategy_name"),
                        sharpe=_as_float(trial.get("base_sharpe")),
                    )
                )

        for record in load_feedback(self.project_root, island=island, agent=agent, limit=200):
            severity = str(record.get("severity") or "medium")
            events.append(
                _stream_event(
                    event_id=f"feedback:{record.get('feedback_id')}",
                    kind="feedback",
                    title=str(record.get("title") or "Agent feedback"),
                    timestamp=record.get("timestamp"),
                    status="fail" if severity in {"high", "blocker"} else "warn",
                    text=_truncate(record.get("detail") or "", 1200),
                    trial_id=record.get("trial_id"),
                )
            )

        heartbeat = self._find_heartbeat(island, agent, self._heartbeats())
        if heartbeat is not None:
            events.append(
                _stream_event(
                    event_id=f"heartbeat:{heartbeat.get('source')}:{heartbeat.get('updated_at')}",
                    kind="heartbeat",
                    title=str(heartbeat.get("status") or "heartbeat"),
                    timestamp=heartbeat.get("updated_at"),
                    status="live" if heartbeat.get("fresh") else "idle",
                    text=_truncate(
                        heartbeat.get("current_action")
                        or heartbeat.get("step")
                        or heartbeat.get("status")
                        or "",
                        600,
                    ),
                )
            )

        events.sort(key=lambda item: self._timestamp_sort_key(item.get("timestamp")))
        bounded = events[-limit:] if limit > 0 else []
        return self._finalize_events(bounded)

    @staticmethod
    def _find_heartbeat(
        island: str | None, agent: str | None, heartbeats: list[dict[str, Any]]
    ) -> dict[str, Any] | None:
        island_level: dict[str, Any] | None = None
        for heartbeat in heartbeats:
            if island is not None and heartbeat["island"] != island:
                continue
            if agent is not None:
                if heartbeat["agent"] == agent:
                    return heartbeat
                if island is not None and island_level is None:
                    island_level = heartbeat
            elif island is not None:
                island_level = heartbeat
            else:
                return heartbeat
        return island_level

    # -- public: agent stream ---------------------------------------------
    def get_agent_stream(
        self,
        island: str | None = None,
        agent: str | None = None,
        limit: int = 60,
    ) -> dict[str, Any]:
        limit = max(1, min(int(limit), 200))
        island = (island or "").strip() or None
        agent = (agent or "").strip() or None

        agent_trials = self._agent_trials(island, agent)
        timeline = self._agent_timeline(agent_trials, island, agent, limit)

        match = self._match_opencode_session(island, agent)
        opencode_events: list[dict[str, Any]] = []
        session_meta: dict[str, Any] | None = None
        model_display: str | None = None
        opencode_live = False
        if match is not None:
            row = match["row"]
            opencode_live = bool(match["is_live"])
            model_display = self._opencode_model_display(row.get("model"))
            updated = _as_datetime(row.get("time_updated"))
            session_meta = {
                "id": row.get("id"),
                "title": row.get("title"),
                "updated_at": updated.isoformat() if updated is not None else None,
                "is_live": opencode_live,
                "outcome": row.get("idle_outcome"),
            }
            opencode_events = self._opencode_events(str(row.get("id")), limit)

        stream_events: list[dict[str, Any]] = []
        stream_found = False
        for candidate_path in self._stream_file_paths(island, agent):
            candidate_events = self._stream_file_events(candidate_path, limit)
            if candidate_events:
                stream_events = candidate_events
                stream_found = True
                break

        sources_available: list[str] = []
        if match is not None:
            sources_available.append("opencode")
        if stream_found:
            sources_available.append("stream_file")
        sources_available.append("reconstructed")

        if opencode_events:
            source, primary_events = "opencode", opencode_events
        elif stream_events:
            source, primary_events = "stream_file", stream_events
        else:
            source, primary_events = "reconstructed", timeline

        heartbeat = self._find_heartbeat(island, agent, self._heartbeats())
        heartbeat_meta = None
        if heartbeat is not None:
            heartbeat_meta = {
                "status": heartbeat.get("status"),
                "step": heartbeat.get("step"),
                "max_steps": heartbeat.get("max_steps"),
                "current_action": heartbeat.get("current_action"),
                "updated_at": heartbeat.get("updated_at"),
                "fresh": bool(heartbeat.get("fresh")),
            }

        heartbeat_live = bool(
            heartbeat
            and heartbeat.get("fresh")
            and str(heartbeat.get("status") or "").lower() in _ACTIVE_HEARTBEAT_STATUSES
        )
        is_live = bool(opencode_live or heartbeat_live)

        if heartbeat is not None and heartbeat.get("fresh"):
            live_status = str(heartbeat.get("status") or "live")
        elif opencode_live:
            live_status = "live"
        elif session_meta is not None and session_meta.get("outcome"):
            live_status = str(session_meta["outcome"])
        elif heartbeat is not None:
            live_status = str(heartbeat.get("status") or "idle")
        else:
            live_status = "offline"

        resolved_island = island or (
            agent_trials[-1]["island"] if agent_trials else "default"
        )
        resolved_agent = agent or (agent_trials[-1]["agent"] if agent_trials else None)

        summary = self._agent_summary(agent_trials, primary_events)

        return _jsonable(
            {
                "experiment_id": self.experiment_id,
                "island": resolved_island,
                "agent": resolved_agent,
                "source": source,
                "sources_available": sources_available,
                "is_live": is_live,
                "live_status": live_status,
                "model": model_display,
                "session": session_meta,
                "heartbeat": heartbeat_meta,
                "summary": summary,
                "events": primary_events,
                "timeline": timeline,
                "updated_at_utc": _utc_now(),
            }
        )

    def _agent_summary(
        self, agent_trials: list[dict[str, Any]], primary_events: list[dict[str, Any]]
    ) -> dict[str, Any]:
        sharpes = [
            trial["tier1_sharpe"] for trial in agent_trials if trial["tier1_sharpe"] is not None
        ]
        base_sharpes = [
            trial["base_sharpe"] for trial in agent_trials if trial["base_sharpe"] is not None
        ]
        latest = agent_trials[-1] if agent_trials else None

        latest_code: str | None = None
        latest_code_path: str | None = None
        latest_created: datetime | None = None
        if latest is not None:
            raw = next(
                (
                    trial
                    for trial in self._raw_trials()
                    if str(trial.get("trial_id")) == latest["trial_id"]
                ),
                None,
            )
            metadata = (raw or {}).get("metadata") or {}
            source = self._candidate_source(latest["trial_id"], metadata)
            candidate = self._candidate_path(latest["trial_id"], metadata)
            if source:
                latest_code = _truncate(source, 8000)
                latest_code_path = candidate.name if candidate is not None else None
            latest_created = _as_datetime(latest.get("created_at"))

        write_event = None
        for event in primary_events:
            if (
                event.get("kind") == "tool_code"
                and str(event.get("title") or "").startswith("write")
                and event.get("code_preview")
            ):
                write_event = event
        if write_event is not None:
            write_time = _as_datetime(write_event.get("timestamp"))
            if latest_code is None or (
                write_time is not None
                and (latest_created is None or write_time > latest_created)
            ):
                latest_code = write_event.get("code_preview")
                latest_code_path = write_event.get("file_path")

        return {
            "n_trials": len(agent_trials),
            "n_verified": sum(1 for trial in agent_trials if trial["verified"]),
            "n_passed": sum(1 for trial in agent_trials if trial["overall_passed"] is True),
            "best_sharpe": max(sharpes) if sharpes else None,
            "best_base_sharpe": max(base_sharpes) if base_sharpes else None,
            "latest_hypothesis": (latest or {}).get("hypothesis"),
            "latest_strategy": (latest or {}).get("strategy_name"),
            "latest_trial_id": (latest or {}).get("trial_id"),
            "latest_code": latest_code,
            "latest_code_path": latest_code_path,
        }

    # -- public: curves ----------------------------------------------------
    def _nifty50_benchmark_curve(
        self, curves: list[dict[str, Any]], island: str | None
    ) -> dict[str, Any] | None:
        """Build a Nifty 50 total-return overlay aligned to the strategy window."""

        dates: list[date] = []
        for curve in curves:
            for point in curve.get("points") or []:
                try:
                    dates.append(date.fromisoformat(str(point["date"])[:10]))
                except (KeyError, TypeError, ValueError):
                    continue
        if not dates:
            return None
        start_date, end_date = min(dates), max(dates)

        splits_dir = self.project_root / "data" / "splits"
        path = splits_dir / "train_2020-01-01_2023-12-31" / "indices_daily.parquet"
        if not path.is_file():
            candidates = sorted(splits_dir.glob("train_*/indices_daily.parquet"))
            path = candidates[0] if candidates else path
        if not path.is_file():
            return None

        try:
            frame = pl.read_parquet(path)
        except Exception:  # missing/corrupt benchmark parquet is non-fatal
            return None
        if not {"trade_date", "index_name", "close"} <= set(frame.columns):
            return None

        try:
            benchmark = (
                frame.select(["trade_date", "index_name", "close"])
                .with_columns(
                    pl.col("trade_date").cast(pl.Date, strict=False),
                    pl.col("index_name").cast(pl.Utf8, strict=False),
                    pl.col("close").cast(pl.Float64, strict=False),
                )
                .filter(pl.col("index_name").str.to_lowercase() == "nifty 50")
                .drop_nulls(["trade_date", "close"])
                .filter(pl.col("close") > 0)
                .filter(
                    (pl.col("trade_date") >= start_date) & (pl.col("trade_date") <= end_date)
                )
                .sort("trade_date")
            )
        except Exception:  # pragma: no cover - defensive against odd parquet dtypes
            return None
        if benchmark.is_empty():
            return None

        closes = [float(value) for value in benchmark["close"].to_list()]
        first_close = closes[0]
        raw: list[dict[str, Any]] = []
        for when, close in zip(
            benchmark["trade_date"].to_list(), closes, strict=False
        ):
            raw.append({"date": _date_text(when), "equity": round(close / first_close, 6)})

        sharpe: float | None = None
        returns = [
            closes[index] / closes[index - 1] - 1.0
            for index in range(1, len(closes))
            if closes[index - 1] > 0
        ]
        if len(returns) >= 2:
            mean = sum(returns) / len(returns)
            variance = sum((value - mean) ** 2 for value in returns) / (len(returns) - 1)
            std = math.sqrt(variance)
            if std > 0:
                sharpe = mean / std * math.sqrt(252)

        indices = _sample_indices(len(raw), _MAX_EQUITY_POINTS)
        points = [raw[index] for index in indices]
        if not points:
            return None
        return {
            "trial_id": "__benchmark_nifty50__",
            "strategy_name": "Nifty 50",
            "island": island or "benchmark",
            "agent": "benchmark",
            "is_benchmark": True,
            "sharpe": round(sharpe, 4) if sharpe is not None else None,
            "base_sharpe": None,
            "overall_passed": None,
            "total_return": round(points[-1]["equity"] - 1.0, 6),
            "points": points,
        }

    def get_equity_curves(
        self,
        trial_ids: list[str] | None = None,
        island: str | None = None,
        limit: int = 8,
        include_benchmark: bool = True,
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
                    "is_benchmark": False,
                    "sharpe": item["tier1_sharpe"],
                    "base_sharpe": item["base_sharpe"],
                    "overall_passed": item["overall_passed"],
                    "total_return": (round(points[-1]["equity"] - 1.0, 6) if points else None),
                    "points": points,
                }
            )

        if include_benchmark and curves:
            benchmark = self._nifty50_benchmark_curve(curves, island)
            if benchmark is not None:
                curves.append(benchmark)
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
