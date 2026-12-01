"""Tests for Wave 2C statistical guardrails and Tier 2 verification gates."""

from __future__ import annotations

import math
from collections.abc import Callable
from datetime import date, timedelta

import numpy as np
import polars as pl
import pytest

from stratminer.stats import (
    CombinatorialPurgedKFold,
    PurgedKFold,
    WalkForwardSplitter,
    annualized_sharpe,
    cscv_pbo,
    deflated_sharpe_ratio,
    expected_max_sharpe,
    minimum_backtest_length,
    non_annualized_sharpe,
    onc_effective_trials,
    probabilistic_sharpe_ratio,
    run_hansen_spa,
)
from stratminer.types import (
    BacktestResult,
    ExperimentConfig,
    PerformanceMetrics,
    StrategySpec,
    TradeRecord,
    UniverseRules,
    VerifyGates,
)
from stratminer.verify import (
    causality_perturbation_test,
    run_verification_suite,
    trim_top_trades_test,
)

# ---------------------------------------------------------------------------
# Synthetic data helpers
# ---------------------------------------------------------------------------


def _latent_factor_matrix(
    n_obs: int = 1000,
    n_factors: int = 4,
    per_factor: int = 25,
    noise: float = 0.01,
    seed: int = 7,
) -> np.ndarray:
    rng = np.random.default_rng(seed)
    factors = rng.normal(0.0, 1.0, size=(n_obs, n_factors))
    columns: list[np.ndarray] = []
    for factor in range(n_factors):
        for _ in range(per_factor):
            columns.append(factors[:, factor] + rng.normal(0.0, noise, size=n_obs))
    return np.column_stack(columns)


def _trade(
    index: int,
    net_pnl: float,
    *,
    start: date = date(2024, 1, 1),
    holding_days: int = 5,
) -> TradeRecord:
    entry = start + timedelta(days=index * holding_days)
    exit_ = entry + timedelta(days=holding_days)
    return TradeRecord(
        isin=f"INE{index:07d}",
        symbol=f"SYM{index:03d}",
        entry_date=entry,
        exit_date=exit_,
        shares=10,
        entry_price=100.0,
        exit_price=100.0 + net_pnl / 10.0,
        gross_pnl=net_pnl,
        total_cost=0.0,
        net_pnl=net_pnl,
        return_pct=net_pnl / 100.0,
        holding_days=holding_days,
    )


def _causality_panel(n_days: int = 80, n_isins: int = 2) -> pl.DataFrame:
    rows: list[dict[str, object]] = []
    dates = [date(2024, 1, 1) + timedelta(days=i) for i in range(n_days)]
    for isin_index in range(n_isins):
        isin = f"INE{isin_index:03d}"
        for day_index, when in enumerate(dates):
            base = 100.0 + isin_index * 10.0 + day_index * 0.3
            close = base + 3.0 * math.sin(day_index / 4.0)
            rows.append(
                {
                    "trade_date": when,
                    "isin": isin,
                    "symbol": f"SYM{isin_index}",
                    "open": close - 0.2,
                    "high": close + 0.5,
                    "low": close - 0.5,
                    "close": close,
                    "prev_close": close - 0.1,
                    "adj_close": close,
                    "ret_1d": 0.001 * day_index,
                    "volume": 1000 + day_index,
                    "turnover_lacs": 5.0 + day_index * 0.1,
                }
            )
    return pl.DataFrame(rows).sort(["trade_date", "isin"])


def _causal_signal(panel: pl.DataFrame, params: dict) -> pl.DataFrame:
    window = int(params.get("window", 5))
    return (
        panel.sort(["isin", "trade_date"])
        .with_columns(
            pl.col("close").rolling_mean(window).over("isin").alias("signal")
        )
        .select(["trade_date", "isin", "signal"])
    )


def _leaky_shift_signal(panel: pl.DataFrame, params: dict) -> pl.DataFrame:
    return (
        panel.sort(["isin", "trade_date"])
        .with_columns(pl.col("close").shift(-1).over("isin").alias("signal"))
        .select(["trade_date", "isin", "signal"])
    )


def _leaky_zscore_signal(panel: pl.DataFrame, params: dict) -> pl.DataFrame:
    return (
        panel.with_columns(
            (
                (pl.col("close") - pl.col("close").mean())
                / pl.col("close").std()
            ).alias("signal")
        )
        .select(["trade_date", "isin", "signal"])
    )


# ---------------------------------------------------------------------------
# Basic Sharpe / DSR identities
# ---------------------------------------------------------------------------


def test_sharpe_helpers_are_consistent() -> None:
    rng = np.random.default_rng(0)
    returns = rng.normal(0.001, 0.01, size=2000)
    per_period = non_annualized_sharpe(returns)
    assert annualized_sharpe(returns) == pytest.approx(per_period * math.sqrt(252))
    assert 0.0 <= probabilistic_sharpe_ratio(returns) <= 1.0


def test_expected_max_sharpe_degenerate_cases() -> None:
    assert expected_max_sharpe(1.0, 0.01) == pytest.approx(0.0)
    assert expected_max_sharpe(100.0, 0.0) == pytest.approx(0.0)
    assert expected_max_sharpe(100.0, 0.01) > expected_max_sharpe(10.0, 0.01)


def test_minimum_backtest_length_monotone() -> None:
    long_bt = minimum_backtest_length(1.0, 1000.0)
    short_bt = minimum_backtest_length(2.0, 1000.0)
    assert long_bt > short_bt > 0.0
    assert minimum_backtest_length(0.0, 1000.0) == float("inf")


# ---------------------------------------------------------------------------
# ONC effective trials
# ---------------------------------------------------------------------------


def test_onc_recovers_latent_factor_count() -> None:
    matrix = _latent_factor_matrix(n_obs=1000, n_factors=4, per_factor=25)
    result = onc_effective_trials(matrix)
    assert 3 <= result.n_eff <= 6, result
    assert 3.0 <= result.participation_ratio <= 5.0, result.participation_ratio
    assert result.n_raw_trials == 100
    assert len(result.cluster_labels) == 100


def test_onc_identical_strategies_collapse_to_one() -> None:
    rng = np.random.default_rng(3)
    base = rng.normal(0.0, 0.01, size=500)
    matrix = np.column_stack([base + rng.normal(0, 1e-6, 500) for _ in range(10)])
    result = onc_effective_trials(matrix)
    assert result.n_eff == pytest.approx(1.0)


def test_onc_two_columns_correlation_rule() -> None:
    rng = np.random.default_rng(4)
    base = rng.normal(0.0, 0.01, 500)
    corr_pair = np.column_stack([base, base + rng.normal(0, 1e-5, 500)])
    assert onc_effective_trials(corr_pair).n_eff == 1.0
    independent = rng.normal(0.0, 0.01, size=(500, 2))
    assert onc_effective_trials(independent).n_eff == 2.0


# ---------------------------------------------------------------------------
# Monte Carlo overfitting: DSR and PBO must reject pure noise
# ---------------------------------------------------------------------------


def test_pure_noise_is_rejected_by_dsr_and_pbo() -> None:
    rng = np.random.default_rng(5)
    matrix = rng.normal(0.0, 0.01, size=(1000, 150))
    sharpes = np.array([annualized_sharpe(matrix[:, i]) for i in range(matrix.shape[1])])
    best = int(np.argmax(sharpes))

    # The best of 150 noise strategies looks deceptively good...
    assert sharpes[best] > 0.8, sharpes[best]

    # ...but DSR against 150 independent trials says "not significant".
    result = deflated_sharpe_ratio(matrix[:, best], n_eff=150.0, trial_returns_matrix=matrix)
    assert result.dsr < 0.95, result
    assert result.n_obs == 1000

    # CSCV PBO should be close to the coin-flip null.
    pbo = cscv_pbo(matrix)
    assert pbo.pbo >= 0.45, pbo.pbo
    assert pbo.n_combinations == 12870
    assert -0.5 < pbo.median_logit < 0.5


# ---------------------------------------------------------------------------
# Genuine alpha: DSR and Hansen's SPA must accept it
# ---------------------------------------------------------------------------


def test_true_alpha_passes_dsr_and_spa() -> None:
    rng = np.random.default_rng(99)
    n_obs, n_models = 600, 40
    matrix = rng.normal(0.0, 0.01, size=(n_obs, n_models))
    alpha_column = matrix[:, 0] + 0.003  # 0.3 per-period SR among ~0.08 noise maxima
    matrix[:, 0] = alpha_column

    result = deflated_sharpe_ratio(matrix[:, 0], n_eff=float(n_models))
    assert result.dsr > 0.95, result
    assert result.observed_sr_ann > result.expected_max_sr_ann

    spa = run_hansen_spa(matrix, reps=500, block_size=10, seed=42)
    assert spa.p_value_consistent < 0.05, spa
    assert spa.p_value_lower < 0.05, spa


def test_spa_does_not_reject_pure_noise() -> None:
    rng = np.random.default_rng(5)
    matrix = rng.normal(0.0, 0.01, size=(500, 20))
    spa = run_hansen_spa(matrix, reps=300, block_size=10, seed=7)
    assert spa.p_value_consistent > 0.05, spa


# ---------------------------------------------------------------------------
# Purged cross-validation
# ---------------------------------------------------------------------------


def test_purged_kfold_has_no_overlap_and_embargoes() -> None:
    n_samples = 100
    t1 = np.arange(n_samples) + 5
    kfold = PurgedKFold(n_splits=5, embargo_pct=0.02)
    seen_folds = 0
    for train_idx, test_idx in kfold.split(n_samples, t1):
        seen_folds += 1
        test_start, test_end = int(test_idx[0]), int(test_idx[-1])
        assert np.intersect1d(train_idx, test_idx).size == 0
        for i in train_idx:
            assert not (t1[i] >= test_start and i <= test_end), (i, t1[i], test_start)
        # Embargo: the two samples after the test fold must not be in train.
        for embargoed in range(test_end + 1, min(test_end + 3, n_samples)):
            assert embargoed not in set(train_idx.tolist())
    assert seen_folds == 5


def test_combinatorial_purged_kfold_count_and_purging() -> None:
    n_samples = 120
    t1 = np.arange(n_samples) + 3
    cpkf = CombinatorialPurgedKFold(n_splits=6, n_test_splits=2, embargo_pct=0.01)
    splits = list(cpkf.split(n_samples, t1))
    assert len(splits) == 15
    for train_idx, test_idx in splits:
        test_set = set(test_idx.tolist())
        train_set = set(train_idx.tolist())
        assert not train_set & test_set
        for block in np.array_split(np.arange(n_samples), 6):
            if set(block.tolist()) <= test_set:
                start, end = int(block[0]), int(block[-1])
                for i in train_set:
                    assert not (t1[i] >= start and i <= end)


def test_walk_forward_splitter_chronological() -> None:
    splitter = WalkForwardSplitter(
        train_size=50, test_size=10, step_size=10, embargo_size=2
    )
    splits = list(splitter.split(100))
    assert splits
    for train_idx, test_idx in splits:
        assert train_idx.max() < test_idx.min()
        assert test_idx.max() - test_idx.min() + 1 == 10
    expanding = WalkForwardSplitter(train_size=50, test_size=10, expanding=True)
    first_train, _ = next(expanding.split(100))
    last_train, _ = list(expanding.split(100))[-1]
    assert len(last_train) > len(first_train)


# ---------------------------------------------------------------------------
# Causality perturbation gates
# ---------------------------------------------------------------------------


def test_causality_clean_strategy_passes() -> None:
    panel = _causality_panel()
    result = causality_perturbation_test(_causal_signal, panel, {"window": 5})
    assert result.passed, result
    assert result.status == "PASS"


def test_causality_shift_leak_fails() -> None:
    panel = _causality_panel()
    result = causality_perturbation_test(_leaky_shift_signal, panel, {})
    assert not result.passed, result
    assert result.status == "FAIL"
    assert result.details["first_failing_date"] is not None


def test_causality_whole_sample_zscore_leak_fails() -> None:
    panel = _causality_panel()
    result = causality_perturbation_test(_leaky_zscore_signal, panel, {})
    assert not result.passed, result
    assert result.details["max_abs_diff"] > 1e-6


# ---------------------------------------------------------------------------
# Top-trade trimming
# ---------------------------------------------------------------------------


def test_trim_survives_steady_edge() -> None:
    trades = [_trade(i, 500.0 + (i % 9) * 20.0) for i in range(50)]
    metrics, gate = trim_top_trades_test(
        trades,
        initial_capital_inr=100_000.0,
        start_date=date(2024, 1, 1),
        end_date=date(2024, 12, 31),
        trim_pct=0.05,
        min_trimmed_sharpe=0.5,
    )
    assert gate.passed, gate
    assert metrics.num_trades == 47  # ceil(50 * 0.05) == 3 trimmed
    assert metrics.total_return > 0.0


def test_trim_fails_lottery_ticket_strategy() -> None:
    trades = [_trade(i, -800.0) for i in range(47)]
    trades += [_trade(47 + i, 40_000.0) for i in range(3)]
    metrics, gate = trim_top_trades_test(
        trades,
        initial_capital_inr=100_000.0,
        start_date=date(2024, 1, 1),
        end_date=date(2024, 12, 31),
        trim_pct=0.05,
        min_trimmed_sharpe=0.5,
    )
    assert not gate.passed, gate
    assert gate.status == "FAIL"
    assert metrics.total_return < 0.0


# ---------------------------------------------------------------------------
# Portfolio-level top-trade trimming (Wave 7)
# ---------------------------------------------------------------------------


def _portfolio_trade(index: int, entry: date, exit_: date, net_pnl: float) -> TradeRecord:
    return TradeRecord(
        isin=f"INE{index:07d}",
        symbol=f"SYM{index:03d}",
        entry_date=entry,
        exit_date=exit_,
        shares=10,
        entry_price=100.0,
        exit_price=100.0 + net_pnl / 10.0,
        gross_pnl=net_pnl,
        total_cost=0.0,
        net_pnl=net_pnl,
        return_pct=net_pnl / 100.0,
        holding_days=(exit_ - entry).days,
    )


def _staggered_portfolio(
    pnl_for_index: Callable[[int], float],
) -> tuple[list[TradeRecord], list[date], list[tuple[int, int]]]:
    """20 stocks, 10 staggered trades each, so ~10 names are always held."""

    n_stocks, n_per_stock, n_days, holding = 20, 10, 252, 12
    total = n_stocks * n_per_stock
    dates = [date(2024, 1, 1) + timedelta(days=i) for i in range(n_days)]
    trades: list[TradeRecord] = []
    windows: list[tuple[int, int]] = []
    for slot in range(n_per_stock):
        for stock in range(n_stocks):
            index = slot * n_stocks + stock
            start = int(index * n_days / total)
            end = min(start + holding, n_days - 1)
            trades.append(
                _portfolio_trade(index, dates[start], dates[end], float(pnl_for_index(index)))
            )
            windows.append((start, end + 1))
    return trades, dates, windows


def test_trim_portfolio_daily_pnl_passes_diversified_book() -> None:
    # Top 5% (10 of 200) trades carry ~30% of total PnL but are spread through
    # the year, so a diversified book must survive their removal.
    lucky = set(range(5, 200, 20))
    trades, dates, _ = _staggered_portfolio(
        lambda index: 4_000.0 if index in lucky else 500.0
    )
    rng = np.random.default_rng(3)
    daily_returns = rng.normal(0.0006, 0.006, size=len(dates))

    metrics, gate = trim_top_trades_test(
        trades,
        initial_capital_inr=1_000_000.0,
        start_date=dates[0],
        end_date=dates[-1],
        trim_pct=0.05,
        min_trimmed_sharpe=0.5,
        daily_dates=dates,
        daily_returns=daily_returns,
    )

    assert gate.details["method"] == "portfolio_daily_pnl"
    assert gate.passed, gate
    assert metrics.num_trades == 190
    assert metrics.sharpe >= 0.8
    assert 0.2 <= gate.details["removed_pnl_share"] <= 0.35
    assert gate.details["removed_trades"] == 10


def test_trim_portfolio_daily_pnl_fails_lottery_ticket_book() -> None:
    lucky = set(range(5, 200, 20))
    trades, dates, windows = _staggered_portfolio(
        lambda index: 50_000.0 if index in lucky else -100.0
    )
    initial = 1_000_000.0
    daily_returns = np.full(len(dates), -0.0008)
    for trade, (lo, hi) in zip(trades, windows, strict=True):
        if trade.net_pnl > 0.0:
            daily_returns[lo:hi] += trade.net_pnl / initial / (hi - lo)

    metrics, gate = trim_top_trades_test(
        trades,
        initial_capital_inr=initial,
        start_date=dates[0],
        end_date=dates[-1],
        trim_pct=0.05,
        min_trimmed_sharpe=0.5,
        daily_dates=dates,
        daily_returns=daily_returns,
    )

    assert gate.details["method"] == "portfolio_daily_pnl"
    assert not gate.passed, gate
    assert gate.details["removed_pnl_share"] > 1.0
    assert metrics.total_return <= 0.0 or metrics.sharpe < 0.5


def test_trim_removing_losers_never_inflates_sharpe() -> None:
    trades, dates, _ = _staggered_portfolio(
        lambda index: -100.0 - (index % 5) * 25.0
    )
    rng = np.random.default_rng(17)
    daily_returns = rng.normal(-0.0004, 0.004, size=len(dates))
    base_sharpe = float(
        np.mean(daily_returns) / np.std(daily_returns, ddof=1) * math.sqrt(252.0)
    )

    metrics, gate = trim_top_trades_test(
        trades,
        initial_capital_inr=1_000_000.0,
        start_date=dates[0],
        end_date=dates[-1],
        trim_pct=0.05,
        min_trimmed_sharpe=0.5,
        daily_dates=dates,
        daily_returns=daily_returns,
    )

    assert gate.details["method"] == "portfolio_daily_pnl"
    assert metrics.sharpe <= base_sharpe + 1e-9
    assert gate.details["trimmed_sharpe"] <= base_sharpe + 1e-9


# ---------------------------------------------------------------------------
# Full suite smoke test
# ---------------------------------------------------------------------------


def _experiment_config() -> ExperimentConfig:
    return ExperimentConfig(
        experiment_id="test_exp",
        train_start=date(2024, 1, 1),
        train_end=date(2024, 6, 30),
        holdout_start=date(2024, 7, 1),
        holdout_end=date(2024, 12, 31),
        universe=UniverseRules(
            series="EQ",
            min_median_turnover_lacs=1.0,
            top_k_liquid=50,
            rebalance_universe_freq="M",
        ),
        initial_capital_inr=100_000.0,
        mining_cost_profile="base",
        verify_cost_profiles=["gross", "base", "stress"],
        verify_gates=VerifyGates(
            min_dsr=0.5,
            max_pbo=0.95,
            trim_top_pct=0.05,
            min_trimmed_sharpe=0.5,
            require_causality_pass=True,
            min_trades=5,
        ),
    )


def _fake_runner(panel: pl.DataFrame, strategy: StrategySpec, profile: str, fill_mode: str):
    rng = np.random.default_rng(11)
    n_days = 250
    daily_dates = [date(2024, 1, 1) + timedelta(days=i) for i in range(n_days)]
    daily_returns = rng.normal(0.002, 0.01, size=n_days).tolist()
    trades = [_trade(i, 300.0 + (i % 5) * 15.0) for i in range(40)]
    profile_sharpe = {
        "gross": 1.4,
        "base": 1.0,
        "mining_light": 1.1,
        "statutory": 1.2,
        "stress": 0.6,
    }
    fill_penalty = {"next_open": 1.0, "next_close": 0.9, "t2_open": 0.85}.get(fill_mode, 1.0)
    sharpe = profile_sharpe.get(str(profile), 1.0) * fill_penalty
    metrics = PerformanceMetrics(
        cagr=0.15 * fill_penalty,
        ann_vol=0.12,
        sharpe=sharpe,
        sortino=sharpe * 1.3,
        calmar=1.2,
        max_drawdown=-0.1,
        max_dd_duration_days=20,
        annual_turnover=2.0,
        avg_holding_days=5.0,
        win_rate=0.6,
        profit_factor=1.6,
        payoff_ratio=1.2,
        exposure=0.8,
        num_trades=len(trades),
        total_return=0.18 * fill_penalty,
    )
    return BacktestResult(
        trial_id="trial_1",
        strategy=strategy,
        tier="tier1_vectorized",
        cost_profile=profile,  # type: ignore[arg-type]
        fill_mode=fill_mode,  # type: ignore[arg-type]
        start_date=date(2024, 1, 1),
        end_date=date(2024, 12, 31),
        metrics=metrics,
        daily_dates=daily_dates,
        daily_returns=daily_returns,
        trades=trades,
    )


def test_run_verification_suite_smoke() -> None:
    panel = _causality_panel()
    strategy = StrategySpec(name="causal_ma", family="trend", params={"window": 5})
    rng = np.random.default_rng(21)
    trial_matrix = rng.normal(0.0, 0.01, size=(300, 12))
    trial_matrix[:, 0] += 0.001

    report = run_verification_suite(
        trial_id="trial_1",
        strategy=strategy,
        signal_fn=_causal_signal,
        panel=panel,
        run_backtest_fn=_fake_runner,
        experiment_config=_experiment_config(),
        trial_returns_matrix=trial_matrix,
        param_neighbors=[{"window": 3}, {"window": 7}, {"window": 9}],
    )
    assert report.trial_id == "trial_1"
    assert report.causality_passed
    assert report.dsr is not None and 0.0 <= report.dsr <= 1.0
    assert report.pbo is not None and 0.0 <= report.pbo <= 1.0
    assert report.trimmed_metrics is not None
    assert {"next_open", "next_close", "t2_open"} <= set(report.delay_metrics)
    assert {"gross", "base", "stress"} <= set(report.cost_regime_metrics)
    assert report.regime_breakdown["years"]
    assert report.gates
    assert report.overall_passed is True
