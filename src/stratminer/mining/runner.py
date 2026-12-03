"""Mining orchestrator: Tier 1 sweep -> Tier 2 verification -> frozen holdout.

The orchestrator is deliberately thin on statistics and heavy on *ordering*.
Its job is to make the honest path the easy path:

* register the pre-registered experiment before a single trial is logged;
* pivot the panel **once** and replay every candidate on the cached matrices;
* cache signal frames by ``(family, params)`` so the rebalance/top-n grid does
  not recompute the same signals for every variant;
* quantify the search with ONC effective trials and CSCV PBO;
* verify the survivors against the *full* trial-return matrix, never a
  hand-picked subset;
* refuse holdout access until the experiment is frozen, and record every
  holdout read exactly once.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import tempfile
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from types import ModuleType
from typing import Any

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows fallback
    fcntl = None  # type: ignore[assignment]

import numpy as np
import polars as pl

from ..backtest import (
    SignalFn,
    apply_rebalance_deadband,
    build_signal_matrix,
    build_target_weights,
    prepare_panel_matrices,
    rebalance_signal_indices,
    run_event_backtest,
    run_vectorized_backtest,
)
from ..registry import HoldoutAccessError, RegistryFrozenError, TrialRegistry
from ..sandbox import SandboxViolationError, run_strategy_in_sandbox, validate_strategy_source
from ..stats import cscv_pbo, deflated_sharpe_ratio, onc_effective_trials
from ..strategies import (
    STRATEGY_REGISTRY,
    generate_candidate_grid,
    get_param_neighbors,
    get_signal_fn,
)
from ..types import (
    BacktestResult,
    CostProfileName,
    CostsConfig,
    ExperimentConfig,
    FillMode,
    StrategySpec,
    VerificationReport,
)
from ..verify import run_verification_suite

__all__ = [
    "MiningSummary",
    "compare_signals",
    "get_research_history",
    "inspect_trial",
    "make_custom_signal_fn",
    "run_mining_sweep",
    "run_custom_candidate_file",
    "verify_top_candidates",
    "evaluate_holdout",
]

#: Number of candidates reported in a mining summary.
TOP_TRIALS_REPORTED = 10

#: Maximum neighbouring parameter sets used by the Tier 2 stability gate.
MAX_PARAM_NEIGHBORS = 6


# ---------------------------------------------------------------------------
# Summary type
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class MiningSummary:
    """High-level outcome of one Tier 1 mining sweep."""

    experiment_id: str
    n_trials_logged: int
    n_eff: float | None
    pbo: float | None
    top_trials: list[dict[str, Any]] = field(default_factory=list)
    elapsed_sec: float = 0.0


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _params_key(family: str, params: dict[str, Any]) -> tuple[str, str]:
    """Cache key for a signal frame: identical params -> identical signals."""

    return family, json.dumps(params, sort_keys=True, default=str)


def _filter_ever_tradable(panel: pl.DataFrame) -> pl.DataFrame:
    """Drop ISINs that are never tradable anywhere in ``panel``.

    Dead / SME / BE listings can outnumber live names several-fold and still
    cost Tier 2 a full event replay. Keeping every row of an ever-tradable ISIN
    preserves all warmup bars, so trading output is bit-for-bit identical while
    the verification panel shrinks dramatically.
    """

    if panel.is_empty() or "tradable_mask" not in panel.columns:
        return panel
    ever_tradable = (
        panel.filter(
            pl.col("tradable_mask").cast(pl.Boolean, strict=False).fill_null(False)
        )
        .select("isin")
        .unique()
    )
    if ever_tradable.is_empty():
        return panel
    filtered = panel.filter(pl.col("isin").is_in(ever_tradable["isin"].to_list()))
    return filtered if not filtered.is_empty() else panel


def _resolve_max_concurrent_backtests() -> int:
    raw = os.environ.get("STRATMINER_MAX_CONCURRENT_BACKTESTS", "2").strip()
    try:
        return max(1, int(raw))
    except ValueError:
        return 2


@contextmanager
def _backtest_queue_slot(
    lock_dir: Path, *, max_slots: int | None = None, poll_interval_sec: float = 0.25
) -> Iterator[int]:
    """Crash-safe N-slot local queue using non-blocking ``fcntl.flock``.

    Limits how many heavy sandbox/backtest processes run simultaneously across
    parallel agents so memory stays bounded. The OS kernel automatically
    releases the lock if a worker exits or is killed.
    """

    if fcntl is None:
        yield 0
        return

    slots = max(1, int(max_slots)) if max_slots is not None else _resolve_max_concurrent_backtests()
    lock_dir.mkdir(parents=True, exist_ok=True)
    acquired_fh = None
    acquired_slot = -1
    try:
        while acquired_fh is None:
            for slot in range(slots):
                lock_path = lock_dir / f".backtest_slot_{slot}.lock"
                fh = lock_path.open("a+", encoding="utf-8")
                try:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    acquired_fh = fh
                    acquired_slot = slot
                    break
                except BlockingIOError:
                    fh.close()
            if acquired_fh is None:
                time.sleep(poll_interval_sec)
        yield acquired_slot
    finally:
        if acquired_fh is not None:
            try:
                fcntl.flock(acquired_fh.fileno(), fcntl.LOCK_UN)
            finally:
                acquired_fh.close()


def _cached_ever_tradable_parquet(train_parquet_path: Path) -> tuple[Path, pl.DataFrame]:
    """Return a cached ever-tradable parquet + DataFrame for ``train_parquet_path``.

    Drops permanently untradable ISINs (~75% fewer rows on real NSE splits),
    cutting Tier 1 sandbox peak RAM from ~2.0 GB to ~650 MB while matching Tier 2's
    universe identically. Cache invalidates automatically when source mtime/size changes.
    """

    source = Path(train_parquet_path).resolve()
    stat = source.stat()
    fingerprint = {"mtime_ns": stat.st_mtime_ns, "size": stat.st_size, "source": str(source)}
    cache_path = source.parent / f".{source.stem}_ever_tradable.parquet"
    meta_path = source.parent / f".{source.stem}_ever_tradable.meta.json"

    if cache_path.is_file() and meta_path.is_file():
        try:
            if json.loads(meta_path.read_text(encoding="utf-8")) == fingerprint:
                return cache_path, pl.read_parquet(cache_path)
        except Exception:
            pass

    raw_panel = pl.read_parquet(source)
    filtered = _filter_ever_tradable(raw_panel)
    if filtered.height == raw_panel.height:
        return source, raw_panel

    tmp_parquet = source.parent / f".{source.stem}_ever_tradable.{os.getpid()}.tmp.parquet"
    tmp_meta = source.parent / f".{source.stem}_ever_tradable.{os.getpid()}.tmp.json"
    try:
        filtered.write_parquet(tmp_parquet)
        os.replace(tmp_parquet, cache_path)
        tmp_meta.write_text(json.dumps(fingerprint), encoding="utf-8")
        os.replace(tmp_meta, meta_path)
        return cache_path, filtered
    except OSError:
        for leftover in (tmp_parquet, tmp_meta):
            leftover.unlink(missing_ok=True)
        return source, filtered


def _choose_pbo_blocks(n_obs: int) -> int:
    """Largest even block count that keeps at least ~10 obs per block.

    CSCV needs an even number of blocks (``>= 4``) and at least two observations
    per block. Short synthetic panels therefore get a smaller block count instead
    of crashing, while a multi-year panel reaches the canonical 16 blocks.
    """

    blocks = min(16, max(4, (max(int(n_obs), 0) // 20) * 2))
    if blocks % 2:
        blocks -= 1
    while blocks > 4 and n_obs // blocks < 2:
        blocks -= 2
    return max(4, blocks)


def _resolve_signal_fn(
    trial_id: str,
    spec: StrategySpec,
    custom_signal_fns: dict[str, SignalFn] | None,
    *,
    trial: dict[str, Any] | None = None,
    use_sandbox_for_custom: bool = True,
    static_panel_id: int | None = None,
    static_panel_path: Path | None = None,
) -> SignalFn:
    """Resolve a signal function for a logged trial.

    Precedence: an explicit caller-supplied function, then the snapshotted
    ``candidate_path`` stored in the trial metadata (run through the sandbox by
    default), then the built-in family library. This is what lets an agent mine
    a raw ``.py`` candidate and later verify/holdout it without re-supplying the
    function in memory.
    """

    if custom_signal_fns:
        for key in (trial_id, spec.family, spec.name):
            fn = custom_signal_fns.get(key)
            if fn is not None:
                return fn

    if trial is not None:
        metadata = trial.get("metadata") or {}
        candidate = metadata.get("candidate_path")
        if candidate:
            candidate_path = Path(str(candidate))
            if candidate_path.is_file():
                return make_custom_signal_fn(
                    candidate_path,
                    use_sandbox=use_sandbox_for_custom,
                    static_panel_id=static_panel_id,
                    static_panel_path=static_panel_path,
                )

    try:
        return get_signal_fn(spec.family)
    except ValueError as exc:
        raise ValueError(
            f"no signal function available for trial {trial_id!r} family "
            f"{spec.family!r}; it is not a built-in family and has no "
            "snapshotted candidate_path"
        ) from exc


def _relative_param_neighbors(spec: StrategySpec) -> list[dict[str, Any]]:
    """Perturb numeric custom parameters by +/-20% (never raises KeyError)."""

    current = dict(spec.params)
    neighbors: list[dict[str, Any]] = []
    seen: set[tuple[tuple[str, Any], ...]] = {
        tuple(sorted(current.items(), key=lambda kv: kv[0]))
    }
    for key, value in current.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        is_int = isinstance(value, int)
        for factor in (0.8, 1.2):
            scaled = float(value) * factor
            variant = max(1, int(round(scaled))) if is_int else float(scaled)
            if variant == value:
                continue
            candidate = dict(current)
            candidate[key] = variant
            marker = tuple(sorted(candidate.items(), key=lambda kv: kv[0]))
            if marker in seen:
                continue
            seen.add(marker)
            neighbors.append(candidate)
    return neighbors


def _param_neighbors_for(spec: StrategySpec) -> list[dict[str, Any]]:
    """Parameter neighbours for built-ins, or a clean +/-20% custom grid."""

    if spec.family in STRATEGY_REGISTRY:
        try:
            return get_param_neighbors(spec)
        except (KeyError, ValueError):
            return []
    return _relative_param_neighbors(spec)


# ---------------------------------------------------------------------------
# Research log
# ---------------------------------------------------------------------------


def _experiment_log_dir(reports_dir: Path | str, experiment_id: str) -> Path:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(experiment_id)).strip("._") or "experiment"
    return Path(reports_dir) / cleaned


def _append_research_log(
    reports_dir: Path | str | None,
    experiment_id: str,
    entry: dict[str, Any],
) -> Path | None:
    """Append one JSON line to ``reports/<experiment_id>/research_log.jsonl``."""

    if reports_dir is None:
        return None
    target_dir = _experiment_log_dir(reports_dir, experiment_id)
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / "research_log.jsonl"
    payload = {"timestamp": datetime.now(UTC).isoformat(), **entry}
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, default=str, sort_keys=True) + "\n")
    return path


def _read_research_log(
    reports_dir: Path | str | None, experiment_id: str, *, limit: int = 50
) -> list[dict[str, Any]]:
    if reports_dir is None:
        return []
    path = _experiment_log_dir(reports_dir, experiment_id) / "research_log.jsonl"
    if not path.is_file():
        return []
    entries: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict):
            entries.append(entry)
    return entries[-limit:]


def _jsonable(payload: dict[str, Any]) -> dict[str, Any]:
    """Round-trip through JSON so callers can dump the result unconditionally."""

    return json.loads(json.dumps(payload, default=str))


def _import_candidate(candidate_path: Path) -> ModuleType:
    """Import a validated candidate module directly (no sandbox)."""

    module_name = f"stratminer_candidate_{uuid.uuid4().hex[:8]}"
    spec = importlib.util.spec_from_file_location(module_name, candidate_path)
    if spec is None or spec.loader is None:
        raise SandboxViolationError([f"cannot import candidate module: {candidate_path}"])
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not hasattr(module, "generate_signals"):
        raise SandboxViolationError(
            ["candidate does not define 'generate_signals(panel, params)'"]
        )
    return module


def _trial_spec(trial: dict[str, Any]) -> StrategySpec:
    return StrategySpec.model_validate(trial["strategy"])


def _attach_eval_metadata(result: BacktestResult) -> BacktestResult:
    """Persist exposure / breadth next to every trial for dashboard + tooling."""

    result.metadata["exposure"] = float(result.metrics.exposure)
    try:
        result.metadata["avg_names_held"] = float(
            result.metadata.get("avg_names_held", 0.0)
        )
    except (TypeError, ValueError):
        result.metadata["avg_names_held"] = 0.0
    return result


def _sharpe_of(trial: dict[str, Any]) -> float:
    metrics = trial.get("metrics") or {}
    try:
        return float(metrics.get("sharpe", 0.0))
    except (TypeError, ValueError):
        return 0.0


# ---------------------------------------------------------------------------
# Tier 1 mining sweep
# ---------------------------------------------------------------------------


def run_mining_sweep(
    train_panel: pl.DataFrame,
    experiment_config: ExperimentConfig,
    costs_config: CostsConfig,
    registry: TrialRegistry,
    *,
    strategies: list[StrategySpec] | None = None,
    families: list[str] | None = None,
    max_trials: int = 50,
    seed: int = 42,
    fill_mode: FillMode = "next_open",
    benchmark_returns: np.ndarray | None = None,
) -> MiningSummary:
    """Run a Tier 1 vectorised sweep, log every trial and summarise the search."""

    started = time.monotonic()
    experiment_id = registry.register_experiment(experiment_config)
    if registry.is_frozen(experiment_id):
        raise RegistryFrozenError(
            f"experiment {experiment_id!r} is frozen; no trials may be logged after freeze"
        )

    if strategies is None:
        strategies = generate_candidate_grid(
            families=families, max_trials=max_trials, seed=seed
        )

    # The panel is pivoted exactly once for the whole sweep.
    matrices = prepare_panel_matrices(train_panel)
    signal_cache: dict[tuple[str, str], pl.DataFrame] = {}

    for spec in strategies:
        key = _params_key(spec.family, dict(spec.params))
        signals = signal_cache.get(key)
        if signals is None:
            signal_fn = get_signal_fn(spec.family)
            signals = signal_fn(train_panel, dict(spec.params))
            signal_cache[key] = signals

        result = run_vectorized_backtest(
            matrices,
            signals,
            spec,
            costs_config,
            cost_profile=experiment_config.mining_cost_profile,
            fill_mode=fill_mode,
            initial_capital_inr=experiment_config.initial_capital_inr,
            benchmark_returns=benchmark_returns,
            eval_start_date=experiment_config.train_start,
        )
        _attach_eval_metadata(result)
        registry.log_trial(experiment_id, result)

    trial_ids, _dates, matrix = registry.load_return_matrix(
        experiment_id, tier="tier1_vectorized"
    )

    n_eff: float | None = None
    pbo: float | None = None
    if matrix.ndim == 2 and matrix.shape[1] >= 2 and matrix.shape[0] >= 16:
        onc = onc_effective_trials(matrix)
        n_eff = float(onc.n_eff)
        pbo_result = cscv_pbo(matrix, n_blocks=_choose_pbo_blocks(matrix.shape[0]))
        pbo = float(pbo_result.pbo)

    column_of = {trial_id: index for index, trial_id in enumerate(trial_ids)}
    trials = registry.list_trials(experiment_id, tier="tier1_vectorized")
    ranked = sorted(trials, key=_sharpe_of, reverse=True)

    top_trials: list[dict[str, Any]] = []
    for trial in ranked[:TOP_TRIALS_REPORTED]:
        metrics = trial.get("metrics") or {}
        dsr_value: float | None = None
        column = column_of.get(trial["trial_id"])
        if column is not None and matrix.shape[0] >= 2:
            try:
                dsr_result = deflated_sharpe_ratio(
                    matrix[:, column],
                    n_eff=n_eff or 1.0,
                    trial_returns_matrix=matrix,
                )
                dsr_value = float(dsr_result.dsr)
            except ValueError:  # pragma: no cover - degenerate single-observation column
                dsr_value = None
        top_trials.append(
            {
                "trial_id": trial["trial_id"],
                "strategy_name": trial["strategy_name"],
                "family": trial["strategy_family"],
                "sharpe": _sharpe_of(trial),
                "cagr": float(metrics.get("cagr", 0.0)),
                "max_drawdown": float(metrics.get("max_drawdown", 0.0)),
                "annual_turnover": float(metrics.get("annual_turnover", 0.0)),
                "exposure": float(metrics.get("exposure", 0.0)),
                "avg_names_held": float((trial.get("metadata") or {}).get("avg_names_held", 0.0)),
                "dsr": dsr_value,
            }
        )
    top_trials.sort(key=lambda entry: entry["sharpe"], reverse=True)

    return MiningSummary(
        experiment_id=experiment_id,
        n_trials_logged=len(trials),
        n_eff=n_eff,
        pbo=pbo,
        top_trials=top_trials,
        elapsed_sec=time.monotonic() - started,
    )


# ---------------------------------------------------------------------------
# Custom candidate execution
# ---------------------------------------------------------------------------


def make_custom_signal_fn(
    candidate_path: Path,
    *,
    use_sandbox: bool = True,
    timeout_sec: float = 30.0,
    static_panel_id: int | None = None,
    static_panel_path: Path | None = None,
) -> SignalFn:
    """Build a ``SignalFn`` around an on-disk ``.py`` candidate.

    The source is always statically validated first. With ``use_sandbox=True``
    (the default) every call executes the candidate through the real bubblewrap
    sandbox, which is what lets
    :func:`stratminer.verify.causality_perturbation_test` and the frozen-holdout
    path re-run custom strategies safely.

    ``static_panel_id`` / ``static_panel_path`` are a Tier 2 speed optimisation:
    when the caller passes the *same* panel object that was already serialised
    once (the base run and every parameter neighbour), the existing parquet is
    reused instead of rewriting tens of megabytes per call. Any other panel
    object (the corrupted causality copies) is serialised freshly.
    """

    candidate = Path(candidate_path)
    if not candidate.is_file():
        raise SandboxViolationError([f"candidate not found: {candidate}"])
    source = candidate.read_text(encoding="utf-8")
    validation = validate_strategy_source(source)
    if not validation.ok:
        raise SandboxViolationError(validation.violations)

    if use_sandbox:

        def sandboxed_signal_fn(panel: pl.DataFrame, params: dict[str, Any]) -> pl.DataFrame:
            reusable = (
                static_panel_id is not None
                and static_panel_path is not None
                and id(panel) == static_panel_id
                and Path(static_panel_path).is_file()
            )
            if reusable:
                run = run_strategy_in_sandbox(
                    candidate,
                    Path(static_panel_path),
                    dict(params),
                    timeout_sec=timeout_sec,
                )
                return run.signals

            with tempfile.TemporaryDirectory(prefix="stratminer-resignals-") as work:
                panel_path = Path(work) / "panel.parquet"
                panel.write_parquet(panel_path)
                try:
                    run = run_strategy_in_sandbox(
                        candidate,
                        panel_path,
                        dict(params),
                        timeout_sec=timeout_sec,
                    )
                    return run.signals
                finally:
                    panel_path.unlink(missing_ok=True)

        return sandboxed_signal_fn

    module = _import_candidate(candidate)

    def direct_signal_fn(panel: pl.DataFrame, params: dict[str, Any]) -> pl.DataFrame:
        return module.generate_signals(panel, dict(params))

    return direct_signal_fn


def _daily_weight_matrix(
    matrices: Any,
    scores: np.ndarray,
    strategy: StrategySpec,
    fill_mode: FillMode,
) -> np.ndarray:
    """Materialise one ``(T, N)`` target-weight row per trading day.

    Signals follow the same selection, stickiness and deadband rules as both
    backtest tiers, but the comparison tool only needs the held sets, so target
    weights are carried forward between rebalance executions.
    """

    shift = {"next_open": 1, "next_close": 1, "t2_open": 2}[fill_mode]
    n_dates, n_isins = scores.shape
    current = np.zeros(n_isins)
    entry_index = np.full(n_isins, -1, dtype=np.int64)
    planned: list[tuple[int, np.ndarray]] = []

    for signal_idx in rebalance_signal_indices(
        matrices.date_list, strategy.rebalance_freq
    ):
        exec_idx = signal_idx + shift
        if exec_idx >= n_dates:
            continue
        held_days = np.zeros(n_isins, dtype=np.float64)
        for i in range(n_isins):
            if current[i] > 0.0 and entry_index[i] >= 0:
                held_days[i] = float(signal_idx - entry_index[i])
        target = build_target_weights(
            scores[signal_idx],
            matrices.vol_20d[signal_idx],
            matrices.tradable_mask[signal_idx],
            current,
            held_days,
            top_n=strategy.top_n,
            weighting=strategy.weighting,
            max_weight=strategy.max_weight,
            min_holding_days=strategy.min_holding_days,
            blocked=matrices.limit_lock_mask[signal_idx],
        )
        target = apply_rebalance_deadband(
            target, current, strategy.rebalance_deadband
        )
        planned.append((exec_idx, target))
        for i in range(n_isins):
            if target[i] > 0.0 and current[i] <= 0.0:
                entry_index[i] = exec_idx
            elif target[i] <= 0.0:
                entry_index[i] = -1
        current = target

    daily = np.zeros((n_dates, n_isins), dtype=np.float64)
    active = np.zeros(n_isins, dtype=np.float64)
    pointer = 0
    for day in range(n_dates):
        while pointer < len(planned) and planned[pointer][0] == day:
            active = planned[pointer][1]
            pointer += 1
        daily[day] = active
    return daily


def _mean_holding_jaccard(weights_a: np.ndarray, weights_b: np.ndarray) -> float:
    if weights_a.shape[0] == 0:
        return 0.0
    similarities: list[float] = []
    for row in range(weights_a.shape[0]):
        held_a = set(np.flatnonzero(weights_a[row] > 1e-6).tolist())
        held_b = set(np.flatnonzero(weights_b[row] > 1e-6).tolist())
        union = held_a | held_b
        if not union:
            similarities.append(1.0)
        else:
            similarities.append(len(held_a & held_b) / float(len(union)))
    return float(np.mean(similarities))


def compare_signals(
    trial_id: str,
    candidate_path: Path,
    train_panel: pl.DataFrame,
    experiment_config: ExperimentConfig,
    costs_config: CostsConfig,
    registry: TrialRegistry,
    *,
    params: dict[str, Any] | None = None,
    spec_overrides: dict[str, Any] | None = None,
    use_sandbox: bool = True,
    fill_mode: FillMode = "next_open",
) -> dict[str, Any]:
    """Compare a logged trial's holdings with an on-disk candidate.

    Both legs are re-run on the same train panel (warmup signals, eval-period
    accounting) and through the same Tier 1 engine. Nothing is written to the
    registry: this is a read-only diagnostic.
    """

    trials = registry.list_trials(experiment_config.experiment_id)
    trial = next((entry for entry in trials if entry["trial_id"] == trial_id), None)
    if trial is None:
        raise ValueError(f"unknown trial id for experiment: {trial_id!r}")

    spec_a = _trial_spec(trial)
    snapshot_path = registry.registry_dir / "candidates" / f"{trial_id}.py"
    if snapshot_path.is_file():
        signal_fn_a = make_custom_signal_fn(
            snapshot_path, use_sandbox=use_sandbox
        )
    else:
        signal_fn_a = _resolve_signal_fn(
            trial_id,
            spec_a,
            None,
            trial=trial,
            use_sandbox_for_custom=use_sandbox,
        )
    signals_a = signal_fn_a(train_panel, dict(spec_a.params))

    candidate = Path(candidate_path)
    if not candidate.is_file():
        raise FileNotFoundError(f"candidate not found: {candidate}")
    spec_data = spec_a.model_dump()
    spec_data["name"] = candidate.stem or spec_a.name
    if params is not None:
        spec_data["params"] = dict(params)
    for key, value in (spec_overrides or {}).items():
        if value is not None:
            spec_data[key] = value
    spec_b = StrategySpec.model_validate(spec_data)

    signal_fn_b = make_custom_signal_fn(candidate, use_sandbox=use_sandbox)
    signals_b = signal_fn_b(train_panel, dict(spec_b.params))

    matrices = prepare_panel_matrices(train_panel)
    eval_start = experiment_config.train_start
    result_a = run_vectorized_backtest(
        matrices,
        signals_a,
        spec_a,
        costs_config,
        cost_profile=experiment_config.mining_cost_profile,
        fill_mode=fill_mode,
        initial_capital_inr=experiment_config.initial_capital_inr,
        eval_start_date=eval_start,
    )
    result_b = run_vectorized_backtest(
        matrices,
        signals_b,
        spec_b,
        costs_config,
        cost_profile=experiment_config.mining_cost_profile,
        fill_mode=fill_mode,
        initial_capital_inr=experiment_config.initial_capital_inr,
        eval_start_date=eval_start,
    )

    eval_idx = matrices.num_dates
    for index, when in enumerate(matrices.date_list):
        if when >= eval_start:
            eval_idx = index
            break

    scores_a = build_signal_matrix(signals_a, matrices.date_list, matrices.isins)
    scores_b = build_signal_matrix(signals_b, matrices.date_list, matrices.isins)
    weights_a = _daily_weight_matrix(matrices, scores_a, spec_a, fill_mode)[eval_idx:]
    weights_b = _daily_weight_matrix(matrices, scores_b, spec_b, fill_mode)[eval_idx:]

    jaccard = _mean_holding_jaccard(weights_a, weights_b)
    if weights_a.size:
        mean_abs_diff = float(
            np.mean(0.5 * np.abs(weights_a - weights_b).sum(axis=1))
        )
    else:
        mean_abs_diff = 0.0

    returns_a = np.asarray(result_a.daily_returns, dtype=float)
    returns_b = np.asarray(result_b.daily_returns, dtype=float)
    n = min(returns_a.size, returns_b.size)
    daily_corr = 0.0
    if n >= 2:
        left = returns_a[:n]
        right = returns_b[:n]
        if float(np.std(left)) > 1e-12 and float(np.std(right)) > 1e-12:
            corr = float(np.corrcoef(left, right)[0, 1])
            daily_corr = corr if np.isfinite(corr) else 0.0

    return {
        "trial_id": trial_id,
        "candidate": str(candidate),
        "holding_jaccard": float(jaccard),
        "mean_abs_weight_diff": float(mean_abs_diff),
        "daily_return_corr": float(daily_corr),
        "tier1_sharpe_a": float(result_a.metrics.sharpe),
        "tier1_sharpe_b": float(result_b.metrics.sharpe),
        "exposure_a": float(result_a.metrics.exposure),
        "exposure_b": float(result_b.metrics.exposure),
        "avg_names_held_a": float(result_a.metadata.get("avg_names_held", 0.0)),
        "avg_names_held_b": float(result_b.metadata.get("avg_names_held", 0.0)),
        "n_days": int(n),
    }


def _snapshot_candidate(
    registry: TrialRegistry,
    trial_id: str,
    candidate_path: Path,
    source: str,
) -> tuple[Path, str]:
    """Copy the candidate into ``registry/candidates/{trial_id}.py``."""

    snapshot_dir = registry.registry_dir / "candidates"
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    snapshot = (snapshot_dir / f"{trial_id}.py").resolve()
    snapshot.write_text(source, encoding="utf-8")
    digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
    return snapshot, digest


def run_custom_candidate_file(
    candidate_path: Path,
    train_parquet_path: Path,
    strategy: StrategySpec,
    experiment_config: ExperimentConfig,
    costs_config: CostsConfig,
    registry: TrialRegistry,
    *,
    use_sandbox: bool = True,
    timeout_sec: float = 30.0,
    fill_mode: FillMode = "next_open",
    hypothesis: str = "",
    reports_dir: Path | None = None,
    island: str = "default",
    agent: str = "agent",
) -> BacktestResult:
    """Run one user-supplied candidate file, snapshot it, then log the trial."""

    candidate_path = Path(candidate_path)
    train_parquet_path = Path(train_parquet_path)
    experiment_id = registry.register_experiment(experiment_config)
    if registry.is_frozen(experiment_id):
        raise RegistryFrozenError(
            f"experiment {experiment_id!r} is frozen; no trials may be logged after freeze"
        )

    source = candidate_path.read_text(encoding="utf-8")
    validation = validate_strategy_source(source)
    if not validation.ok:
        raise SandboxViolationError(validation.violations)

    with _backtest_queue_slot(registry.db_path.parent):
        effective_parquet, panel = _cached_ever_tradable_parquet(train_parquet_path)
        if use_sandbox:
            run = run_strategy_in_sandbox(
                candidate_path,
                effective_parquet,
                dict(strategy.params),
                timeout_sec=timeout_sec,
            )
            signals = run.signals
            backend = run.backend
        else:
            module = _import_candidate(candidate_path)
            signals = module.generate_signals(panel, dict(strategy.params))
            backend = "direct_import"

        result = run_vectorized_backtest(
            panel,
            signals,
            strategy,
            costs_config,
            cost_profile=experiment_config.mining_cost_profile,
            fill_mode=fill_mode,
            initial_capital_inr=experiment_config.initial_capital_inr,
            eval_start_date=experiment_config.train_start,
        )
    _attach_eval_metadata(result)

    snapshot, digest = _snapshot_candidate(
        registry, result.trial_id, candidate_path, source
    )

    max_corr, most_similar = registry.compute_max_corr_with_existing(
        experiment_id,
        result.daily_dates,
        result.daily_returns,
        tier="tier1_vectorized",
        exclude_trial_id=result.trial_id,
    )
    is_clone_warning = bool(max_corr is not None and max_corr >= 0.85)

    result.metadata.update(
        {
            "sandbox_backend": backend,
            "custom_candidate": str(candidate_path),
            "candidate_path": str(snapshot),
            "candidate_source_name": candidate_path.name,
            "candidate_sha256": digest,
            "hypothesis": str(hypothesis or ""),
            "island": str(island or "default"),
            "agent": str(agent or "agent"),
            "max_corr_with_existing": max_corr,
            "most_similar_trial_id": most_similar,
            "is_clone_warning": is_clone_warning,
            "exposure": float(result.metrics.exposure),
            "avg_names_held": float(result.metadata.get("avg_names_held", 0.0)),
        }
    )
    registry.log_trial(experiment_id, result)

    metrics = result.metrics
    _append_research_log(
        reports_dir,
        experiment_id,
        {
            "event": "mine_candidate",
            "trial_id": result.trial_id,
            "strategy_name": result.strategy.name,
            "family": result.strategy.family,
            "hypothesis": str(hypothesis or ""),
            "candidate_path": str(snapshot),
            "candidate_sha256": digest,
            "sandbox_backend": backend,
            "island": str(island or "default"),
            "agent": str(agent or "agent"),
            "max_corr_with_existing": max_corr,
            "most_similar_trial_id": most_similar,
            "is_clone_warning": is_clone_warning,
            "sharpe": float(metrics.sharpe),
            "cagr": float(metrics.cagr),
            "max_drawdown": float(metrics.max_drawdown),
            "annual_turnover": float(metrics.annual_turnover),
        },
    )
    return result


# ---------------------------------------------------------------------------
# Tier 2 verification
# ---------------------------------------------------------------------------


def verify_top_candidates(
    train_panel: pl.DataFrame,
    experiment_config: ExperimentConfig,
    costs_config: CostsConfig,
    registry: TrialRegistry,
    *,
    trial_ids: list[str] | None = None,
    top_k: int = 3,
    benchmark_dates: list[date] | None = None,
    benchmark_closes: list[float] | None = None,
    custom_signal_fns: dict[str, SignalFn] | None = None,
    use_sandbox_for_custom: bool = True,
    reports_dir: Path | None = None,
) -> list[VerificationReport]:
    """Run the exact Tier 2 suite on explicit trials or the top Tier 1 sharpes.

    Custom ``.py`` candidates are re-loaded from their registry snapshot and run
    through the sandbox when no explicit ``custom_signal_fns`` entry is supplied.
    """

    experiment_id = registry.register_experiment(experiment_config)
    tier1 = registry.list_trials(experiment_id, tier="tier1_vectorized")
    if not tier1:
        raise ValueError(
            "no Tier 1 trials are logged for this experiment; run a mining sweep first"
        )

    by_id = {trial["trial_id"]: trial for trial in tier1}
    if trial_ids:
        missing = [trial_id for trial_id in trial_ids if trial_id not in by_id]
        if missing:
            raise ValueError(
                f"unknown Tier 1 trial ids: {missing}; logged ids: {sorted(by_id)}"
            )
        selected = [by_id[trial_id] for trial_id in trial_ids]
    else:
        wanted = max(int(top_k), 1)
        selected = sorted(tier1, key=_sharpe_of, reverse=True)[:wanted]

    _matrix_trial_ids, _matrix_dates, matrix = registry.load_return_matrix(
        experiment_id, tier="tier1_vectorized"
    )
    # The honest search space: DSR/ONC/PBO always see every Tier 1 trial.
    # CSCV needs at least two strategies, so a single-trial experiment simply
    # skips the matrix-derived statistics instead of failing the whole verify.
    trial_returns_matrix: np.ndarray | None = matrix
    if matrix.ndim != 2 or matrix.shape[0] < 2 or matrix.shape[1] < 2:
        trial_returns_matrix = None

    # Permanently untradable ISINs can never contribute a fill, so drop them
    # before the event-driven replay (~75% fewer rows on a real NSE panel).
    verify_panel = _filter_ever_tradable(train_panel)

    reports: list[VerificationReport] = []
    # Serialise the filtered panel once per verify run. The base backtest and
    # all six parameter neighbours share this exact object, so the sandbox
    # reuses this file instead of rewriting it for every call.
    with (
        _backtest_queue_slot(registry.db_path.parent),
        tempfile.TemporaryDirectory(prefix="stratminer-verify-panel-") as work,
    ):
        base_panel_path = Path(work) / "base_panel.parquet"
        verify_panel.write_parquet(base_panel_path)
        static_panel_id = id(verify_panel)

        for trial in selected:
            spec = _trial_spec(trial)
            signal_fn = _resolve_signal_fn(
                trial["trial_id"],
                spec,
                custom_signal_fns,
                trial=trial,
                use_sandbox_for_custom=use_sandbox_for_custom,
                static_panel_id=static_panel_id,
                static_panel_path=base_panel_path,
            )

            neighbors = _param_neighbors_for(spec)[:MAX_PARAM_NEIGHBORS]

            signal_cache: dict[tuple[str, str], pl.DataFrame] = {}

            def run_backtest_fn(
                panel: pl.DataFrame,
                strat: StrategySpec,
                cost_profile: CostProfileName,
                fill_mode: FillMode,
                *,
                _fn: SignalFn = signal_fn,
                _cache: dict[tuple[str, str], pl.DataFrame] = signal_cache,
            ) -> BacktestResult:
                key = _params_key(strat.family, dict(strat.params))
                signals = _cache.get(key)
                if signals is None:
                    signals = _fn(panel, dict(strat.params))
                    _cache[key] = signals
                return run_event_backtest(
                    panel,
                    signals,
                    strat,
                    costs_config,
                    cost_profile=cost_profile,
                    fill_mode=fill_mode,
                    initial_capital_inr=experiment_config.initial_capital_inr,
                    eval_start_date=experiment_config.train_start,
                )

            report = run_verification_suite(
                trial["trial_id"],
                spec,
                signal_fn,
                verify_panel,
                run_backtest_fn,
                experiment_config,
                trial_returns_matrix=trial_returns_matrix,
                param_neighbors=neighbors,
                benchmark_dates=benchmark_dates,
                benchmark_closes=benchmark_closes,
            )
            registry.log_verification(experiment_id, report)

            base_metrics = report.cost_regime_metrics.get("base")
            trimmed_metrics = report.trimmed_metrics
            failed_gates = [gate.name for gate in report.gates if not gate.passed]
            _append_research_log(
                reports_dir,
                experiment_id,
                {
                    "event": "verify",
                    "trial_id": report.trial_id,
                    "strategy_name": report.strategy.name,
                    "family": report.strategy.family,
                    "overall_passed": bool(report.overall_passed),
                    "dsr": report.dsr,
                    "n_eff": report.n_eff,
                    "pbo": report.pbo,
                    "causality_passed": bool(report.causality_passed),
                    "base_sharpe": None if base_metrics is None else float(base_metrics.sharpe),
                    "trimmed_sharpe": (
                        None if trimmed_metrics is None else float(trimmed_metrics.sharpe)
                    ),
                    "failed_gates": failed_gates,
                },
            )
            reports.append(report)

    return reports


# ---------------------------------------------------------------------------
# Frozen holdout evaluation
# ---------------------------------------------------------------------------


def evaluate_holdout(
    holdout_panel: pl.DataFrame,
    experiment_config: ExperimentConfig,
    costs_config: CostsConfig,
    registry: TrialRegistry,
    *,
    trial_ids: list[str] | None = None,
    freeze_now: bool = False,
    cost_profile: CostProfileName = "base",
    fill_mode: FillMode = "next_open",
    custom_signal_fns: dict[str, SignalFn] | None = None,
    use_sandbox_for_custom: bool = True,
    reports_dir: Path | None = None,
) -> list[BacktestResult]:
    """Evaluate verified candidates on the sealed holdout, exactly once each."""

    experiment_id = registry.register_experiment(experiment_config)
    if freeze_now:
        registry.freeze_experiment(experiment_id)
    if not registry.is_frozen(experiment_id):
        raise HoldoutAccessError(
            "Experiment must be frozen before holdout evaluation. Pass --freeze once "
            "mining and verification are finalized."
        )

    tier1 = {
        trial["trial_id"]: trial
        for trial in registry.list_trials(experiment_id, tier="tier1_vectorized")
    }

    if trial_ids is None:
        passing = [
            verification["trial_id"]
            for verification in registry.list_verifications(experiment_id)
            if verification["overall_passed"]
        ]
        chosen = list(dict.fromkeys(passing))
        if not chosen:
            raise ValueError(
                "No verified passing candidates found; pass explicit trial_ids to force "
                "holdout evaluation of a specific trial."
            )
    else:
        chosen = list(trial_ids)

    results: list[BacktestResult] = []
    for trial_id in chosen:
        trial = tier1.get(trial_id)
        if trial is None:
            raise ValueError(f"unknown Tier 1 trial id for holdout: {trial_id!r}")
        spec = _trial_spec(trial)
        signal_fn = _resolve_signal_fn(
            trial_id,
            spec,
            custom_signal_fns,
            trial=trial,
            use_sandbox_for_custom=use_sandbox_for_custom,
        )
        signals = signal_fn(holdout_panel, dict(spec.params))
        result = run_event_backtest(
            holdout_panel,
            signals,
            spec,
            costs_config,
            cost_profile=cost_profile,
            fill_mode=fill_mode,
            initial_capital_inr=experiment_config.initial_capital_inr,
            trial_id=trial_id,
            eval_start_date=experiment_config.holdout_start,
        )
        registry.record_holdout_run(experiment_id, result)
        _append_research_log(
            reports_dir,
            experiment_id,
            {
                "event": "holdout",
                "trial_id": result.trial_id,
                "strategy_name": result.strategy.name,
                "family": result.strategy.family,
                "cost_profile": result.cost_profile,
                "fill_mode": result.fill_mode,
                "sharpe": float(result.metrics.sharpe),
                "cagr": float(result.metrics.cagr),
                "max_drawdown": float(result.metrics.max_drawdown),
            },
        )
        results.append(result)

    return results


# ---------------------------------------------------------------------------
# Agent / CLI introspection
# ---------------------------------------------------------------------------


def _verification_summary(report: dict[str, Any] | None) -> dict[str, Any] | None:
    if report is None:
        return None
    gates = report.get("gates") or []
    return {
        "verification_id": report.get("verification_id"),
        "created_at": report.get("created_at"),
        "overall_passed": bool(report.get("overall_passed")),
        "dsr": report.get("dsr"),
        "n_eff": report.get("n_eff"),
        "pbo": report.get("pbo"),
        "causality_passed": bool(report.get("causality_passed")),
        "failed_gates": [gate.get("name") for gate in gates if not gate.get("passed")],
        "gates": gates,
    }


def get_research_history(
    experiment_id: str,
    registry: TrialRegistry,
    *,
    reports_dir: Path | None = None,
    top: int = 15,
) -> dict[str, Any]:
    """JSON-serialisable research leaderboard, budget usage and recent notes.

    Returns a single dict suitable for ``json.dumps``: it never contains NumPy
    scalars, dates or Polars frames, so an agent or CLI can consume it directly.
    """

    trials = registry.list_trials(experiment_id)
    verifications = registry.list_verifications(experiment_id)
    holdout_runs = registry.list_holdout_runs(experiment_id)
    try:
        frozen = registry.is_frozen(experiment_id)
    except KeyError:
        frozen = False

    verification_by_trial: dict[str, dict[str, Any]] = {}
    for entry in verifications:
        verification_by_trial[entry["trial_id"]] = entry

    matrix_trial_ids, _matrix_dates, matrix = registry.load_return_matrix(
        experiment_id, tier="tier1_vectorized"
    )
    n_eff: float | None = None
    pbo: float | None = None
    if matrix.ndim == 2 and matrix.shape[0] >= 16 and matrix.shape[1] >= 2:
        n_eff = float(onc_effective_trials(matrix).n_eff)
        pbo = float(cscv_pbo(matrix, n_blocks=_choose_pbo_blocks(matrix.shape[0])).pbo)

    ranked = sorted(trials, key=_sharpe_of, reverse=True)
    leaderboard: list[dict[str, Any]] = []
    for rank, trial in enumerate(ranked[: max(int(top), 1)], start=1):
        metrics = trial.get("metrics") or {}
        metadata = trial.get("metadata") or {}
        verification = verification_by_trial.get(trial["trial_id"])
        leaderboard.append(
            {
                "rank": rank,
                "trial_id": trial["trial_id"],
                "strategy_name": trial.get("strategy_name"),
                "family": trial.get("strategy_family"),
                "tier": trial.get("tier"),
                "created_at": trial.get("created_at"),
                "sharpe": _sharpe_of(trial),
                "cagr": float(metrics.get("cagr", 0.0)),
                "max_drawdown": float(metrics.get("max_drawdown", 0.0)),
                "annual_turnover": float(metrics.get("annual_turnover", 0.0)),
                "num_trades": int(metrics.get("num_trades", 0) or 0),
                "hypothesis": metadata.get("hypothesis", ""),
                "candidate_path": metadata.get("candidate_path"),
                "island": metadata.get("island", "default"),
                "agent": metadata.get("agent", "agent"),
                "max_corr_with_existing": metadata.get("max_corr_with_existing"),
                "most_similar_trial_id": metadata.get("most_similar_trial_id"),
                "is_clone_warning": bool(metadata.get("is_clone_warning", False)),
                "verification": _verification_summary(verification),
            }
        )

    recent_hypotheses = [
        {
            "trial_id": trial["trial_id"],
            "strategy_name": trial.get("strategy_name"),
            "family": trial.get("strategy_family"),
            "hypothesis": (trial.get("metadata") or {}).get("hypothesis", ""),
            "island": (trial.get("metadata") or {}).get("island", "default"),
            "agent": (trial.get("metadata") or {}).get("agent", "agent"),
            "max_corr_with_existing": (trial.get("metadata") or {}).get(
                "max_corr_with_existing"
            ),
            "most_similar_trial_id": (trial.get("metadata") or {}).get(
                "most_similar_trial_id"
            ),
            "is_clone_warning": bool(
                (trial.get("metadata") or {}).get("is_clone_warning", False)
            ),
            "created_at": trial.get("created_at"),
        }
        for trial in trials
        if (trial.get("metadata") or {}).get("hypothesis")
    ][-10:]

    payload = {
        "experiment_id": experiment_id,
        "frozen": frozen,
        "n_trials": len(trials),
        "trial_budget_used": len(trials),
        "n_tier1_trials": len([t for t in trials if t.get("tier") == "tier1_vectorized"]),
        "n_verified": len(verifications),
        "n_verified_passed": len(
            [entry for entry in verifications if entry.get("overall_passed")]
        ),
        "n_holdout_runs": len(holdout_runs),
        "n_eff": n_eff,
        "pbo": pbo,
        "return_matrix_columns": int(matrix.shape[1]) if matrix.ndim == 2 else 0,
        "matrix_trial_ids": list(matrix_trial_ids),
        "leaderboard": leaderboard,
        "recent_hypotheses": recent_hypotheses,
        "holdout_runs": [
            {
                "run_id": entry["run_id"],
                "trial_id": entry["trial_id"],
                "created_at": entry["created_at"],
                "metrics": entry["metrics"],
            }
            for entry in holdout_runs
        ],
        "recent_research_log": _read_research_log(
            reports_dir, experiment_id, limit=25
        ),
    }
    return _jsonable(payload)


def inspect_trial(
    experiment_id: str,
    trial_id: str,
    registry: TrialRegistry,
) -> dict[str, Any]:
    """Full JSON-serialisable diagnostic for one logged trial.

    Includes the strategy spec, candidate snapshot metadata, Tier 1 metrics, the
    latest Tier 2 cost/trim/delay/regime breakdown and every gate's exact
    PASS/WARN/FAIL status, plus any holdout reads.
    """

    trials = registry.list_trials(experiment_id)
    trial = next((entry for entry in trials if entry["trial_id"] == trial_id), None)
    if trial is None:
        return _jsonable(
            {
                "experiment_id": experiment_id,
                "trial_id": trial_id,
                "found": False,
                "error": "unknown trial id for this experiment",
            }
        )

    verifications = [
        entry
        for entry in registry.list_verifications(experiment_id)
        if entry["trial_id"] == trial_id
    ]
    latest = verifications[-1] if verifications else None
    holdout_runs = [
        entry
        for entry in registry.list_holdout_runs(experiment_id)
        if entry["trial_id"] == trial_id
    ]

    metadata = trial.get("metadata") or {}
    candidate_path = metadata.get("candidate_path")
    island = metadata.get("island") or "default"
    agent = metadata.get("agent") or "agent"
    max_corr = metadata.get("max_corr_with_existing")
    most_similar = metadata.get("most_similar_trial_id")
    is_clone_warning = bool(metadata.get("is_clone_warning", False))
    candidate_info = {
        "path": candidate_path,
        "exists": bool(candidate_path) and Path(str(candidate_path)).is_file(),
        "source_name": metadata.get("candidate_source_name"),
        "sha256": metadata.get("candidate_sha256"),
        "hypothesis": metadata.get("hypothesis", ""),
        "sandbox_backend": metadata.get("sandbox_backend"),
        "island": island,
        "agent": agent,
        "max_corr_with_existing": max_corr,
        "most_similar_trial_id": most_similar,
        "is_clone_warning": is_clone_warning,
    }

    verification_block: dict[str, Any] | None = None
    gate_diagnostics: dict[str, list[dict[str, Any]]] = {"PASS": [], "WARN": [], "FAIL": []}
    if latest is not None:
        report = latest.get("report") or {}
        gates = report.get("gates") or []
        for gate in gates:
            status = str(gate.get("status", "FAIL")).upper()
            gate_diagnostics.setdefault(status, []).append(
                {
                    "name": gate.get("name"),
                    "status": status,
                    "passed": bool(gate.get("passed")),
                    "summary": gate.get("summary"),
                    "details": gate.get("details") or {},
                }
            )
        verification_block = {
            "verification_id": latest.get("verification_id"),
            "created_at": latest.get("created_at"),
            "overall_passed": bool(latest.get("overall_passed")),
            "dsr": latest.get("dsr"),
            "n_eff": latest.get("n_eff"),
            "pbo": latest.get("pbo"),
            "causality_passed": bool(latest.get("causality_passed")),
            "cost_regime_metrics": report.get("cost_regime_metrics") or {},
            "trimmed_metrics": report.get("trimmed_metrics"),
            "delay_metrics": report.get("delay_metrics") or {},
            "regime_breakdown": report.get("regime_breakdown") or {},
            "gates": gates,
            "gate_count": len(gates),
            "gates_passed": len([gate for gate in gates if gate.get("passed")]),
        }

    payload = {
        "experiment_id": experiment_id,
        "trial_id": trial_id,
        "found": True,
        "trial": {
            "trial_id": trial["trial_id"],
            "strategy_name": trial.get("strategy_name"),
            "family": trial.get("strategy_family"),
            "tier": trial.get("tier"),
            "cost_profile": trial.get("cost_profile"),
            "fill_mode": trial.get("fill_mode"),
            "start_date": trial.get("start_date"),
            "end_date": trial.get("end_date"),
            "created_at": trial.get("created_at"),
            "island": island,
            "agent": agent,
        },
        "strategy": trial.get("strategy"),
        "candidate": candidate_info,
        "island": island,
        "agent": agent,
        "max_corr_with_existing": max_corr,
        "most_similar_trial_id": most_similar,
        "is_clone_warning": is_clone_warning,
        "novelty": {
            "max_corr_with_existing": max_corr,
            "most_similar_trial_id": most_similar,
            "is_clone_warning": is_clone_warning,
        },
        "tier1_metrics": trial.get("metrics") or {},
        "verification": verification_block,
        "gate_diagnostics": gate_diagnostics,
        "holdout_runs": [
            {
                "run_id": entry["run_id"],
                "created_at": entry["created_at"],
                "metrics": entry["metrics"],
            }
            for entry in holdout_runs
        ],
    }
    return _jsonable(payload)
