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

import importlib.util
import json
import time
import uuid
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from types import ModuleType
from typing import Any

import numpy as np
import polars as pl

from ..backtest import (
    SignalFn,
    prepare_panel_matrices,
    run_event_backtest,
    run_vectorized_backtest,
)
from ..registry import HoldoutAccessError, RegistryFrozenError, TrialRegistry
from ..sandbox import SandboxViolationError, run_strategy_in_sandbox, validate_strategy_source
from ..stats import cscv_pbo, deflated_sharpe_ratio, onc_effective_trials
from ..strategies import generate_candidate_grid, get_param_neighbors, get_signal_fn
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
) -> SignalFn:
    """Resolve a signal function, preferring caller-supplied custom functions."""

    if custom_signal_fns:
        for key in (trial_id, spec.family, spec.name):
            fn = custom_signal_fns.get(key)
            if fn is not None:
                return fn
    return get_signal_fn(spec.family)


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
        )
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
) -> BacktestResult:
    """Run one user-supplied candidate file, then log its Tier 1 result."""

    candidate_path = Path(candidate_path)
    train_parquet_path = Path(train_parquet_path)
    experiment_id = registry.register_experiment(experiment_config)
    if registry.is_frozen(experiment_id):
        raise RegistryFrozenError(
            f"experiment {experiment_id!r} is frozen; no trials may be logged after freeze"
        )

    if use_sandbox:
        run = run_strategy_in_sandbox(
            candidate_path,
            train_parquet_path,
            dict(strategy.params),
            timeout_sec=timeout_sec,
        )
        signals = run.signals
        backend = run.backend
    else:
        source = candidate_path.read_text(encoding="utf-8")
        validation = validate_strategy_source(source)
        if not validation.ok:
            raise SandboxViolationError(validation.violations)
        module = _import_candidate(candidate_path)
        panel = pl.read_parquet(train_parquet_path)
        signals = module.generate_signals(panel, dict(strategy.params))
        backend = "direct_import"

    panel = pl.read_parquet(train_parquet_path)
    result = run_vectorized_backtest(
        panel,
        signals,
        strategy,
        costs_config,
        cost_profile=experiment_config.mining_cost_profile,
        fill_mode=fill_mode,
        initial_capital_inr=experiment_config.initial_capital_inr,
    )
    result.metadata["sandbox_backend"] = backend
    result.metadata["custom_candidate"] = str(candidate_path)
    registry.log_trial(experiment_id, result)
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
) -> list[VerificationReport]:
    """Run the exact Tier 2 suite on explicit trials or the top Tier 1 sharpes."""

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
    trial_returns_matrix: np.ndarray | None = matrix
    if matrix.ndim != 2 or matrix.shape[0] < 2 or matrix.shape[1] < 1:
        trial_returns_matrix = None

    reports: list[VerificationReport] = []
    for trial in selected:
        spec = _trial_spec(trial)
        signal_fn = _resolve_signal_fn(trial["trial_id"], spec, custom_signal_fns)

        try:
            neighbors = get_param_neighbors(spec)[:MAX_PARAM_NEIGHBORS]
        except ValueError:
            neighbors = []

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
            )

        report = run_verification_suite(
            trial["trial_id"],
            spec,
            signal_fn,
            train_panel,
            run_backtest_fn,
            experiment_config,
            trial_returns_matrix=trial_returns_matrix,
            param_neighbors=neighbors,
            benchmark_dates=benchmark_dates,
            benchmark_closes=benchmark_closes,
        )
        registry.log_verification(experiment_id, report)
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
        signal_fn = _resolve_signal_fn(trial_id, spec, custom_signal_fns)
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
        )
        registry.record_holdout_run(experiment_id, result)
        results.append(result)

    return results
