"""Wave 6A: open-ended direct weights, parallel registry, novelty and speedups."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from stratminer.backtest import (
    build_target_weights,
    compute_metrics,
    run_event_backtest,
    run_vectorized_backtest,
)
from stratminer.cli import build_parser
from stratminer.config import load_costs_config
from stratminer.mining.runner import _filter_ever_tradable
from stratminer.registry import TrialRegistry
from stratminer.sandbox import validate_strategy_source
from stratminer.types import (
    BacktestResult,
    ExperimentConfig,
    StrategySpec,
    UniverseRules,
    VerifyGates,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _business_days(n_days: int, start: date = date(2021, 1, 4)) -> list[date]:
    days: list[date] = []
    cursor = start
    while len(days) < n_days:
        if cursor.weekday() < 5:
            days.append(cursor)
        cursor += timedelta(days=1)
    return days


def _panel_from_paths(
    paths: dict[str, list[tuple[float, float]]], dates: list[date]
) -> pl.DataFrame:
    rows: list[dict[str, object]] = []
    for isin, series in paths.items():
        for i, day in enumerate(dates):
            open_px, close_px = series[i]
            rows.append(
                {
                    "trade_date": day,
                    "isin": isin,
                    "symbol": isin,
                    "open": float(open_px),
                    "high": float(max(open_px, close_px)),
                    "low": float(min(open_px, close_px)),
                    "close": float(close_px),
                    "adj_open": float(open_px),
                    "adj_close": float(close_px),
                    "ret_1d": 0.0,
                    "tradable_mask": True,
                    "limit_lock_mask": False,
                    "vol_20d": 0.012,
                    "spread_proxy_bps": 10.0,
                    "adv_20d_inr": 1.0e10,
                }
            )
    return pl.DataFrame(rows).sort(["trade_date", "isin"])


def _random_paths(
    n_isins: int, n_days: int, *, seed: int = 7
) -> dict[str, list[tuple[float, float]]]:
    rng = np.random.default_rng(seed)
    paths: dict[str, list[tuple[float, float]]] = {}
    for k in range(n_isins):
        daily = rng.normal(0.0005 + 0.0002 * k, 0.011, n_days)
        close = 100.0 * np.cumprod(1.0 + daily)
        open_px = np.empty(n_days)
        open_px[0] = close[0]
        open_px[1:] = close[:-1] * 1.0005
        paths[f"INE{k:03d}"] = list(zip(open_px.tolist(), close.tolist(), strict=True))
    return paths


def _signals(
    dates: list[date], isins: list[str], score_fn
) -> pl.DataFrame:
    rows = [
        {"trade_date": day, "isin": isin, "signal": float(score_fn(i, k))}
        for i, day in enumerate(dates)
        for k, isin in enumerate(isins)
    ]
    return pl.DataFrame(rows)


def _experiment_config() -> ExperimentConfig:
    dates = _business_days(80)
    return ExperimentConfig(
        experiment_id="exp_wave6a",
        train_start=dates[0],
        train_end=dates[-1],
        holdout_start=dates[-1] + timedelta(days=1),
        holdout_end=dates[-1] + timedelta(days=40),
        universe=UniverseRules(
            series="EQ",
            min_median_turnover_lacs=0.0,
            top_k_liquid=50,
            rebalance_universe_freq="M",
        ),
        initial_capital_inr=1_000_000.0,
        mining_cost_profile="mining_light",
        verify_cost_profiles=["gross", "statutory", "base", "stress"],
        verify_gates=VerifyGates(
            min_dsr=0.0,
            max_pbo=1.0,
            trim_top_pct=0.05,
            min_trimmed_sharpe=-10.0,
            require_causality_pass=True,
            min_trades=0,
        ),
    )


def _result(
    trial_id: str, dates: list[date], returns: np.ndarray
) -> BacktestResult:
    spec = StrategySpec(
        name=trial_id,
        family="test",
        rebalance_freq="W",
        top_n=1,
        weighting="equal",
        max_weight=1.0,
        min_holding_days=0,
    )
    values = np.asarray(returns, dtype=np.float64)
    return BacktestResult(
        trial_id=trial_id,
        strategy=spec,
        tier="tier1_vectorized",
        cost_profile="gross",
        fill_mode="next_open",
        start_date=dates[0],
        end_date=dates[-1],
        metrics=compute_metrics(dates, values.tolist()),
        daily_dates=list(dates),
        daily_returns=[float(value) for value in values],
    )


def _target(scores: list[float], *, top_n: int, max_weight: float) -> np.ndarray:
    values = np.asarray(scores, dtype=np.float64)
    n = values.size
    return build_target_weights(
        values,
        np.full(n, 0.02),
        np.ones(n, dtype=bool),
        np.zeros(n),
        np.zeros(n),
        top_n=top_n,
        weighting="direct",
        max_weight=max_weight,
        min_holding_days=0,
    )


# ---------------------------------------------------------------------------
# 1. Direct weighting: exact open-ended portfolio construction
# ---------------------------------------------------------------------------


def test_direct_weighting_leaves_deliberate_cash() -> None:
    weights = _target([0.30, 0.25, 0.10], top_n=2, max_weight=1.0)
    assert weights.sum() == pytest.approx(0.55)
    assert weights[0] == pytest.approx(0.30)
    assert weights[1] == pytest.approx(0.25)
    assert weights[2] == 0.0
    # Cash is an explicit decision, never renormalised away.
    assert 1.0 - weights.sum() == pytest.approx(0.45)


def test_direct_weighting_single_stock_timing() -> None:
    weights = _target([0.60], top_n=1, max_weight=1.0)
    assert weights[0] == pytest.approx(0.60)
    assert 1.0 - weights.sum() == pytest.approx(0.40)


def test_direct_weighting_caps_then_scales_above_one() -> None:
    weights = _target([0.80, 0.70], top_n=2, max_weight=1.0)
    assert weights.sum() == pytest.approx(1.0)
    assert weights[0] == pytest.approx(0.8 / 1.5)
    assert weights[1] == pytest.approx(0.7 / 1.5)

    capped = _target([0.80, 0.70], top_n=2, max_weight=0.3)
    assert capped.max() <= 0.3 + 1e-12
    assert capped.sum() == pytest.approx(0.6)


def test_direct_weighting_sticky_position_retains_current_weight() -> None:
    scores = np.array([-1.0, 0.50], dtype=np.float64)
    target = build_target_weights(
        scores,
        np.full(2, 0.02),
        np.ones(2, dtype=bool),
        np.array([0.40, 0.0]),
        np.array([1.0, 0.0]),  # first name is younger than min_holding_days
        top_n=2,
        weighting="direct",
        max_weight=0.50,
        min_holding_days=5,
    )
    assert target[0] == pytest.approx(0.40)
    assert target[1] == pytest.approx(0.50)


def test_direct_weighting_reconciles_across_tiers() -> None:
    costs = load_costs_config()
    dates = _business_days(260)
    panel = _panel_from_paths(_random_paths(3, 260, seed=31), dates)
    isins = [f"INE{k:03d}" for k in range(3)]
    signals = _signals(dates, isins, lambda i, k: 0.6 if k == 0 else 0.0)
    strategy = StrategySpec(
        name="direct_sizing",
        family="test",
        rebalance_freq="M",
        top_n=1,
        weighting="direct",
        max_weight=1.0,
        min_holding_days=0,
    )

    tier1 = run_vectorized_backtest(
        panel,
        signals,
        strategy,
        costs,
        cost_profile="gross",
        initial_capital_inr=1e8,
        trial_id="t1-direct",
    )
    tier2 = run_event_backtest(
        panel,
        signals,
        strategy,
        costs,
        cost_profile="gross",
        initial_capital_inr=1e8,
        t1_settlement=False,
        trial_id="t2-direct",
    )

    assert abs(tier1.metrics.total_return - tier2.metrics.total_return) * 1e4 < 5.0
    assert abs(tier1.metrics.cagr - tier2.metrics.cagr) * 1e4 < 5.0
    # The book is intentionally only 60% invested.
    assert tier2.metrics.exposure == pytest.approx(0.6, abs=0.05)


# ---------------------------------------------------------------------------
# 2. sklearn is legal inside the AST guard
# ---------------------------------------------------------------------------


def test_sklearn_import_passes_ast_guard() -> None:
    source = '''
import numpy as np
import sklearn
from sklearn.covariance import LedoitWolf
from sklearn.linear_model import Ridge


def generate_signals(panel, params):
    frame = panel.sort(["isin", "trade_date"])
    return frame.select("trade_date", "isin")
'''
    result = validate_strategy_source(source)
    assert result.ok, result.violations


# ---------------------------------------------------------------------------
# 3. Parallel-safe registry and immutable per-trial returns
# ---------------------------------------------------------------------------


def test_registry_per_trial_files_legacy_merge_and_concurrency(tmp_path: Path) -> None:
    experiment = _experiment_config()
    experiment_id = experiment.experiment_id
    registry_dir = tmp_path / "registry"
    dates = _business_days(60)
    rng = np.random.default_rng(101)
    returns = {
        "trial-a": rng.normal(0.0004, 0.008, len(dates)),
        "trial-b": rng.normal(-0.0001, 0.009, len(dates)),
        "trial-c": rng.normal(0.0007, 0.007, len(dates)),
    }

    with TrialRegistry(registry_dir) as registry:
        registry.register_experiment(experiment)
        for trial_id in ("trial-a", "trial-b", "trial-c"):
            registry.log_trial(experiment_id, _result(trial_id, dates, returns[trial_id]))

        trials_dir = registry_dir / "returns" / experiment_id
        assert (trials_dir / "trial-a.parquet").is_file()
        assert (trials_dir / "trial-b.parquet").is_file()

        loaded_dates, loaded_returns = registry.load_trial_returns(
            experiment_id, "trial-a"
        )
        assert loaded_dates == dates
        assert loaded_returns == pytest.approx(returns["trial-a"].tolist())

        before_ids, before_dates, before_matrix = registry.load_return_matrix(
            experiment_id
        )
        assert before_ids == ["trial-a", "trial-b", "trial-c"]
        assert before_matrix.shape == (len(dates), 3)

        # Simulate a pre-Wave-6 registry: trial-c lives only in the old
        # monolithic file, and trial-a has a stale duplicate row there.
        (trials_dir / "trial-c.parquet").unlink()
        legacy_rows = []
        for i, when in enumerate(dates):
            legacy_rows.append(
                {
                    "trial_id": "trial-c",
                    "trade_date": when,
                    "daily_return": float(returns["trial-c"][i]),
                    "tier": "tier1_vectorized",
                    "created_at": "legacy",
                }
            )
        legacy_rows.append(
            {
                "trial_id": "trial-a",
                "trade_date": dates[0],
                "daily_return": 999.0,
                "tier": "tier1_vectorized",
                "created_at": "legacy",
            }
        )
        pl.DataFrame(legacy_rows).write_parquet(
            registry_dir / f"returns_{experiment_id}.parquet"
        )

        merged_ids, merged_dates, merged_matrix = registry.load_return_matrix(
            experiment_id
        )
        assert merged_ids == before_ids
        assert merged_dates == before_dates
        # Legacy-only trial-c is recovered and the per-trial trial-a row wins
        # over the stale duplicate.
        assert np.allclose(merged_matrix, before_matrix)

    # Four independent connections write concurrently without a lock error.
    def _write(index: int) -> str:
        with TrialRegistry(registry_dir) as registry:
            local_dates = _business_days(40)
            local_rng = np.random.default_rng(500 + index)
            result = _result(
                f"parallel-{index}",
                local_dates,
                local_rng.normal(0.0002, 0.006, len(local_dates)),
            )
            return registry.log_trial(experiment_id, result)

    with ThreadPoolExecutor(max_workers=4) as pool:
        written = list(pool.map(_write, range(4)))
    assert written == [f"parallel-{i}" for i in range(4)]

    with TrialRegistry(registry_dir) as registry:
        trial_ids, _dates, matrix = registry.load_return_matrix(experiment_id)
        assert matrix.shape[1] == 7
        assert len(trial_ids) == 7
        for index in range(4):
            assert (
                registry_dir / "returns" / experiment_id / f"parallel-{index}.parquet"
            ).is_file()


# ---------------------------------------------------------------------------
# 4. Novelty check
# ---------------------------------------------------------------------------


def test_compute_max_corr_detects_clone_vs_independent(tmp_path: Path) -> None:
    experiment = _experiment_config()
    experiment_id = experiment.experiment_id
    dates = _business_days(80)
    rng = np.random.default_rng(77)
    base = rng.normal(0.0005, 0.010, len(dates))
    other = rng.normal(0.0001, 0.009, len(dates))

    with TrialRegistry(tmp_path / "registry") as registry:
        registry.register_experiment(experiment)
        registry.log_trial(experiment_id, _result("base", dates, base))
        registry.log_trial(experiment_id, _result("other", dates, other))

        clone = base + rng.normal(0.0, 1e-5, len(dates))
        clone_corr, clone_id = registry.compute_max_corr_with_existing(
            experiment_id, dates, clone.tolist()
        )
        assert clone_corr is not None and clone_corr > 0.95
        assert clone_id == "base"

        # Orthogonalise a candidate against both prior columns so its sample
        # correlation is mathematically ~0.
        z = rng.normal(size=len(dates))
        design = np.column_stack([np.ones(len(dates)), base, other])
        coefficients, *_ = np.linalg.lstsq(design, z, rcond=None)
        residual = z - design @ coefficients
        independent = 0.002 * residual / float(np.std(residual))
        indep_corr, _indep_id = registry.compute_max_corr_with_existing(
            experiment_id, dates, independent.tolist()
        )
        assert indep_corr is not None and abs(indep_corr) < 0.2

        # Excluding the true source falls back to the other (uncorrelated) trial.
        excluded_corr, excluded_id = registry.compute_max_corr_with_existing(
            experiment_id, dates, clone.tolist(), exclude_trial_id="base"
        )
        assert excluded_id == "other"
        assert excluded_corr is not None and abs(excluded_corr) < 0.2


# ---------------------------------------------------------------------------
# 5. Tier 2 pre-filter is trading-equivalent
# ---------------------------------------------------------------------------


def test_filter_ever_tradable_is_bit_for_bit_equivalent() -> None:
    costs = load_costs_config()
    dates = _business_days(80)
    paths = _random_paths(4, 80, seed=13)
    panel = _panel_from_paths(paths, dates).with_columns(
        pl.when(pl.col("isin") == "INE003")
        .then(False)
        .otherwise(pl.col("tradable_mask"))
        .alias("tradable_mask")
    )
    isins = [f"INE{k:03d}" for k in range(4)]
    signals = _signals(dates, isins, lambda i, k: 10.0 - k)
    strategy = StrategySpec(
        name="filter_check",
        family="test",
        rebalance_freq="W",
        top_n=2,
        weighting="equal",
        max_weight=0.5,
        min_holding_days=0,
    )

    filtered = _filter_ever_tradable(panel)
    assert filtered["isin"].unique().sort().to_list() == ["INE000", "INE001", "INE002"]

    full_result = run_event_backtest(
        panel,
        signals,
        strategy,
        costs,
        cost_profile="gross",
        initial_capital_inr=1e8,
        t1_settlement=False,
    )
    filtered_result = run_event_backtest(
        filtered,
        signals,
        strategy,
        costs,
        cost_profile="gross",
        initial_capital_inr=1e8,
        t1_settlement=False,
    )
    assert np.array_equal(
        np.asarray(full_result.daily_returns), np.asarray(filtered_result.daily_returns)
    )
    assert full_result.metrics == filtered_result.metrics
    assert [trade.isin for trade in full_result.trades] == [
        trade.isin for trade in filtered_result.trades
    ]


# ---------------------------------------------------------------------------
# 6. CLI parser
# ---------------------------------------------------------------------------


def test_cli_exposes_direct_weights_island_metadata_and_dashboard() -> None:
    parser = build_parser()
    args = parser.parse_args(
        [
            "mine",
            "--candidate",
            "candidate.py",
            "--weighting",
            "direct",
            "--max-weight",
            "0.4",
            "--island",
            "island-2",
            "--agent",
            "agent-7",
        ]
    )
    assert args.weighting == "direct"
    assert args.max_weight == pytest.approx(0.4)
    assert args.island == "island-2"
    assert args.agent == "agent-7"

    dashboard = parser.parse_args(["dashboard", "--host", "0.0.0.0", "--port", "9001"])
    assert dashboard.host == "0.0.0.0"
    assert dashboard.port == 9001
    assert dashboard.func.__name__ == "_cmd_dashboard"
