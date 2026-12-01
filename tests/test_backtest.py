"""Wave 2B tests: cost model, both engines, and the append-only registry.

Three families of assertions matter here:

* **Paisa-level cost maths** against the 2026 Zerodha/NSE schedule. If these
  drift, every reported net return is wrong.
* **Cross-tier reconciliation**: Tier 1 and Tier 2 must agree on buy-and-hold to
  within 5 bps. T+1 cash settlement is a deliberate Tier 2-only friction, so the
  reconciliation runs with ``t1_settlement=False`` to isolate engine arithmetic.
* **Execution realism**: engine-owned signal shift, T+1 cash lock and circuit-lock
  deferral each have a targeted scenario.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from stratminer.backtest import (
    compute_metrics,
    compute_order_cost,
    effective_one_way_rate,
    prepare_panel_matrices,
    run_event_backtest,
    run_vectorized_backtest,
    validate_signals_df,
)
from stratminer.config import load_costs_config
from stratminer.registry import HoldoutAccessError, RegistryFrozenError, TrialRegistry
from stratminer.types import (
    BacktestResult,
    CostProfileConfig,
    ExperimentConfig,
    StrategySpec,
    UniverseRules,
    VerificationReport,
    VerifyGates,
)

ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def costs():
    return load_costs_config()


@pytest.fixture(scope="module")
def intraday_profile() -> CostProfileConfig:
    """Statutory-style profile pointed at the intraday rate card.

    The shipped YAML only defines delivery profiles; intraday is exercised here
    through the same fee model so the ₹20 brokerage cap and the sell-side STT can
    be verified.
    """

    return CostProfileConfig(
        description="test intraday statutory",
        segment="intraday",
        fee_model="statutory",
        include_dp=True,
        slippage_mult=0.0,
    )


def _business_days(n_days: int, start: date = date(2021, 1, 4)) -> list[date]:
    days: list[date] = []
    cursor = start
    while len(days) < n_days:
        if cursor.weekday() < 5:
            days.append(cursor)
        cursor += timedelta(days=1)
    return days


def _panel_from_paths(
    paths: dict[str, list[tuple[float, float]]],
    dates: list[date],
    *,
    adv: float = 1.0e10,
    vol: float = 0.012,
    locked: dict[str, set[int]] | None = None,
) -> pl.DataFrame:
    """Build a panel from explicit ``(open, close)`` paths per ISIN."""

    locked = locked or {}
    rows: list[dict[str, object]] = []
    for isin, series in paths.items():
        assert len(series) == len(dates)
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
                    "limit_lock_mask": i in locked.get(isin, set()),
                    "vol_20d": vol,
                    "spread_proxy_bps": 10.0,
                    "adv_20d_inr": adv,
                }
            )
    return pl.DataFrame(rows).sort(["trade_date", "isin"])


def _random_paths(
    n_isins: int, n_days: int, *, seed: int = 7, gap: float = 1.0005
) -> dict[str, list[tuple[float, float]]]:
    rng = np.random.default_rng(seed)
    paths: dict[str, list[tuple[float, float]]] = {}
    for k in range(n_isins):
        daily = rng.normal(0.0008 + 0.0003 * k, 0.012, n_days)
        close = 100.0 * np.cumprod(1.0 + daily)
        open_px = np.empty(n_days)
        open_px[0] = close[0]
        open_px[1:] = close[:-1] * gap
        paths[f"INE{k:03d}"] = list(
            zip(open_px.tolist(), close.tolist(), strict=True)
        )
    return paths


def _panel_signals(
    dates: list[date], isins: list[str], score_fn
) -> pl.DataFrame:
    rows = [
        {"trade_date": day, "isin": isin, "signal": float(score_fn(i, k))}
        for i, day in enumerate(dates)
        for k, isin in enumerate(isins)
    ]
    return pl.DataFrame(rows)


def _buy_hold_strategy(**overrides) -> StrategySpec:
    base = {
        "name": "buy_and_hold",
        "family": "test",
        "rebalance_freq": "W",
        "top_n": 5,
        "weighting": "equal",
        "max_weight": 1.0,
        "min_holding_days": 0,
    }
    base.update(overrides)
    return StrategySpec(**base)


# ---------------------------------------------------------------------------
# Cost model: exact paisa-level verification
# ---------------------------------------------------------------------------


def test_delivery_round_trip_matches_2026_schedule(costs) -> None:
    profile = costs.get_profile("statutory")
    schedule = costs.get_schedule("statutory")
    notional = 100_000.0

    buy = compute_order_cost(notional, "buy", profile, schedule)
    assert buy.brokerage == pytest.approx(0.0)
    assert buy.stt == pytest.approx(100.0)
    assert buy.nse_txn == pytest.approx(2.97)
    assert buy.ipft == pytest.approx(0.1)
    assert buy.sebi == pytest.approx(0.1)
    assert buy.stamp_duty == pytest.approx(15.0)
    assert buy.gst == pytest.approx(0.18 * (0.0 + 2.97 + 0.1 + 0.1))
    assert buy.dp_charge == 0.0
    assert buy.total_bps == pytest.approx(11.87, abs=0.02)

    sell = compute_order_cost(notional, "sell", profile, schedule)
    assert sell.stt == pytest.approx(100.0)
    assert sell.stamp_duty == 0.0
    assert sell.dp_charge == pytest.approx(15.34)
    # Statutory-only sell rate before the fixed DP charge.
    assert (sell.total_cost - sell.dp_charge) / notional * 1e4 == pytest.approx(
        10.37, abs=0.02
    )
    assert sell.total_bps == pytest.approx(11.91, abs=0.02)

    round_trip_bps = (buy.total_cost + sell.total_cost) / notional * 1e4
    assert round_trip_bps == pytest.approx(23.78, abs=0.02)


def test_dp_charge_is_once_per_scrip_per_day(costs) -> None:
    profile = costs.get_profile("statutory")
    schedule = costs.get_schedule("statutory")
    first = compute_order_cost(
        100_000.0, "sell", profile, schedule, is_new_sell_scrip_today=True
    )
    repeat = compute_order_cost(
        100_000.0, "sell", profile, schedule, is_new_sell_scrip_today=False
    )
    assert first.dp_charge == pytest.approx(15.34)
    assert repeat.dp_charge == 0.0
    assert first.total_cost - repeat.total_cost == pytest.approx(15.34)


def test_intraday_round_trip_matches_schedule(costs, intraday_profile) -> None:
    schedule = costs.intraday
    notional = 100_000.0

    buy = compute_order_cost(notional, "buy", intraday_profile, schedule)
    sell = compute_order_cost(notional, "sell", intraday_profile, schedule)

    assert buy.brokerage == pytest.approx(20.0)  # capped at ₹20
    assert buy.stt == 0.0  # no buy-side STT intraday
    assert buy.stamp_duty == pytest.approx(3.0)
    assert sell.stt == pytest.approx(25.0)  # 0.025% sell-side
    assert sell.dp_charge == 0.0

    round_trip_bps = (buy.total_cost + sell.total_cost) / notional * 1e4
    assert round_trip_bps == pytest.approx(8.27, abs=0.02)


def test_cost_profiles_are_ordered(costs) -> None:
    notional = 100_000.0
    rates = {}
    for name in ("gross", "mining_light", "statutory", "base", "stress"):
        breakdown = compute_order_cost(
            notional, "sell", costs.get_profile(name), costs.get_schedule(name)
        )
        rates[name] = breakdown.total_bps

    assert rates["gross"] == 0.0
    assert rates["gross"] < rates["statutory"] < rates["base"] < rates["stress"]
    assert rates["mining_light"] == pytest.approx(15.0, abs=0.02)


def test_zero_notional_is_costless(costs) -> None:
    profile = costs.get_profile("stress")
    schedule = costs.get_schedule("stress")
    breakdown = compute_order_cost(0.0, "buy", profile, schedule)
    assert breakdown.total_cost == 0.0
    assert breakdown.total_bps == 0.0
    assert breakdown.slippage == 0.0


def test_effective_rate_matches_breakdown(costs) -> None:
    profile = costs.get_profile("statutory")
    schedule = costs.get_schedule("statutory")
    rate = effective_one_way_rate("buy", profile, schedule, avg_ticket_inr=100_000.0)
    assert rate == pytest.approx(11.87406 / 10_000.0, rel=1e-9)
    assert effective_one_way_rate(
        "buy", costs.get_profile("gross"), costs.get_schedule("gross")
    ) == 0.0


# ---------------------------------------------------------------------------
# Contracts
# ---------------------------------------------------------------------------


def test_validate_signals_rejects_duplicates_and_inf() -> None:
    good = pl.DataFrame(
        {
            "trade_date": [date(2021, 1, 4), date(2021, 1, 4)],
            "isin": ["A", "B"],
            "signal": [1.0, None],
        }
    )
    cleaned = validate_signals_df(good)
    assert cleaned["signal"].dtype == pl.Float64
    assert cleaned.columns == ["trade_date", "isin", "signal"]

    duplicate = pl.concat([good, good.head(1)])
    with pytest.raises(ValueError, match="duplicate"):
        validate_signals_df(duplicate)

    infinite = pl.DataFrame(
        {"trade_date": [date(2021, 1, 4)], "isin": ["A"], "signal": [float("inf")]}
    )
    with pytest.raises(ValueError, match="non-finite"):
        validate_signals_df(infinite)

    with pytest.raises(ValueError, match="missing required columns"):
        validate_signals_df(pl.DataFrame({"trade_date": [date(2021, 1, 4)]}))


def test_compute_metrics_is_numerically_safe() -> None:
    dates = _business_days(5)

    flat = compute_metrics(dates, [0.0] * 5)
    assert flat.cagr == 0.0
    assert flat.ann_vol == 0.0
    assert flat.sharpe == 0.0
    assert flat.sortino == 0.0
    assert flat.max_drawdown == 0.0
    assert flat.max_dd_duration_days == 0
    assert flat.profit_factor == 0.0
    assert flat.num_trades == 0
    assert flat.beta is None

    empty = compute_metrics([], [])
    assert empty.total_return == 0.0
    assert empty.cagr == 0.0
    assert empty.max_drawdown == 0.0

    dip = compute_metrics(dates, [0.0, -0.1, -0.1, 0.0, 0.0])
    assert dip.max_drawdown == pytest.approx(-0.19)
    assert dip.max_drawdown <= 0.0
    assert dip.max_dd_duration_days > 0
    assert dip.calmar < 0.0


def test_compute_metrics_benchmark_fields() -> None:
    dates = _business_days(6)
    strat = [0.01, 0.01, -0.005, 0.002, 0.004, 0.003]
    bench = [0.02, 0.01, -0.01, 0.0, 0.003, 0.002]
    metrics = compute_metrics(dates, strat, benchmark_returns=np.array(bench))
    assert metrics.benchmark_cagr is not None
    assert metrics.excess_cagr == pytest.approx(metrics.cagr - metrics.benchmark_cagr)
    assert metrics.beta is not None and np.isfinite(metrics.beta)
    assert metrics.alpha is not None and np.isfinite(metrics.alpha)


# ---------------------------------------------------------------------------
# Cross-tier reconciliation
# ---------------------------------------------------------------------------


def test_single_stock_buy_and_hold_reconciles(costs) -> None:
    dates = _business_days(260)
    paths = _random_paths(1, 260)
    panel = _panel_from_paths(paths, dates)
    signals = _panel_signals(dates, ["INE000"], lambda i, k: 1.0)

    strategy = _buy_hold_strategy(top_n=1, rebalance_freq="M")
    tier1 = run_vectorized_backtest(
        panel,
        signals,
        strategy,
        costs,
        cost_profile="statutory",
        initial_capital_inr=1e8,
        trial_id="t1-single",
    )
    tier2 = run_event_backtest(
        panel,
        signals,
        strategy,
        costs,
        cost_profile="statutory",
        initial_capital_inr=1e8,
        t1_settlement=False,
        trial_id="t2-single",
    )

    assert abs(tier1.metrics.cagr - tier2.metrics.cagr) * 1e4 < 5.0
    assert abs(tier1.metrics.total_return - tier2.metrics.total_return) * 1e4 < 5.0
    assert tier2.trades
    assert tier2.trades[-1].shares > 0


def test_five_stock_equal_weight_reconciles(costs) -> None:
    dates = _business_days(260)
    isins = [f"INE{k:03d}" for k in range(5)]
    panel = _panel_from_paths(_random_paths(5, 260), dates)
    signals = _panel_signals(dates, isins, lambda i, k: 1.0)

    strategy = _buy_hold_strategy()
    for profile in ("gross", "statutory"):
        tier1 = run_vectorized_backtest(
            panel,
            signals,
            strategy,
            costs,
            cost_profile=profile,
            initial_capital_inr=1e8,
            trial_id=f"t1-{profile}",
        )
        tier2 = run_event_backtest(
            panel,
            signals,
            strategy,
            costs,
            cost_profile=profile,
            initial_capital_inr=1e8,
            t1_settlement=False,
            trial_id=f"t2-{profile}",
        )
        assert abs(tier1.metrics.cagr - tier2.metrics.cagr) * 1e4 < 5.0
        assert abs(tier1.metrics.total_return - tier2.metrics.total_return) * 1e4 < 5.0
        # Exposure and turnover are structural, not path noise: they must agree
        # much more tightly than the return series.
        assert tier1.metrics.exposure == pytest.approx(tier2.metrics.exposure, abs=0.01)


def test_rotation_with_min_holding_reconciles(costs) -> None:
    dates = _business_days(180)
    isins = [f"INE{k:03d}" for k in range(6)]
    panel = _panel_from_paths(_random_paths(6, 180), dates)

    rng = np.random.default_rng(11)
    scores = np.cumsum(rng.normal(0.0, 1.0, (len(dates), 6)), axis=0)
    signals = _panel_signals(dates, isins, lambda i, k: scores[i, k])

    strategy = StrategySpec(
        name="rotation",
        family="test",
        rebalance_freq="W",
        top_n=3,
        weighting="inv_vol",
        max_weight=0.5,
        min_holding_days=7,
    )
    tier1 = run_vectorized_backtest(
        panel, signals, strategy, costs, cost_profile="gross", initial_capital_inr=1e8
    )
    tier2 = run_event_backtest(
        panel,
        signals,
        strategy,
        costs,
        cost_profile="gross",
        initial_capital_inr=1e8,
        t1_settlement=False,
    )
    assert abs(tier1.metrics.cagr - tier2.metrics.cagr) * 1e4 < 5.0
    assert len(tier2.trades) > 10


# ---------------------------------------------------------------------------
# Execution realism
# ---------------------------------------------------------------------------


def test_engine_owns_execution_shift(costs) -> None:
    """A signal at day t must not earn day t's return."""

    dates = _business_days(6)
    # Day 1 jumps +10% (close 100 -> 110), day 2 jumps another +10% (110 -> 121).
    paths = {
        "A": [(100.0, 100.0), (100.0, 110.0), (110.0, 121.0), (121.0, 121.0), (121.0, 121.0),
              (121.0, 121.0)]
    }
    panel = _panel_from_paths(paths, dates)
    signal_day = dates[1]
    signals = pl.DataFrame(
        {"trade_date": [signal_day], "isin": ["A"], "signal": [1.0]}
    )

    strategy = StrategySpec(
        name="shift",
        family="test",
        rebalance_freq="D",
        top_n=1,
        max_weight=1.0,
        min_holding_days=0,
    )

    for engine in ("vectorized", "event"):
        if engine == "vectorized":
            result = run_vectorized_backtest(
                panel, signals, strategy, costs, cost_profile="gross",
                initial_capital_inr=1e7,
            )
        else:
            result = run_event_backtest(
                panel, signals, strategy, costs, cost_profile="gross",
                initial_capital_inr=1e7, t1_settlement=False,
            )
        returns = list(result.daily_returns)
        assert returns[1] == pytest.approx(0.0, abs=1e-12), engine
        assert returns[2] == pytest.approx(0.10, abs=1e-3), engine


def test_t1_settlement_blocks_same_day_reuse(costs) -> None:
    """Sell proceeds must settle before they can fund a new buy."""

    dates = _business_days(10)
    flat = {isin: [(100.0, 100.0)] * 10 for isin in ("AAA", "BBB")}
    panel = _panel_from_paths(flat, dates)

    def score(i: int, k: int) -> float:
        # Hold AAA through day 3; prefer BBB from day 4 onwards.
        pair = (2.0, 1.0) if i < 4 else (1.0, 2.0)
        return pair[k]

    signals = _panel_signals(dates, ["AAA", "BBB"], score)
    strategy = StrategySpec(
        name="rotation",
        family="test",
        rebalance_freq="D",
        top_n=1,
        max_weight=1.0,
        min_holding_days=0,
    )

    locked = run_event_backtest(
        panel, signals, strategy, costs, cost_profile="gross",
        initial_capital_inr=1_000_000.0, t1_settlement=True,
    )
    instant = run_event_backtest(
        panel, signals, strategy, costs, cost_profile="gross",
        initial_capital_inr=1_000_000.0, t1_settlement=False,
    )

    # The switch signal is emitted at the close of day 4 -> fill day is day 5.
    assert any(trade.isin == "AAA" and trade.exit_date == dates[5] for trade in locked.trades)

    bbb_locked = [t for t in locked.trades if t.isin == "BBB"]
    bbb_instant = [t for t in instant.trades if t.isin == "BBB"]
    assert bbb_locked and bbb_instant
    assert bbb_locked[-1].entry_date == dates[6]  # day after settlement
    assert bbb_instant[-1].entry_date == dates[5]  # same day, no T+1


def test_circuit_lock_defers_sell_and_captures_gap(costs) -> None:
    dates = _business_days(10)
    a_path = [
        (100.0, 100.0),
        (100.0, 100.0),
        (100.0, 100.0),
        (100.0, 100.0),
        (100.0, 100.0),
        (95.0, 90.0),   # locked lower circuit on the first exit attempt
        (88.0, 86.0),   # still locked
        (85.0, 85.0),   # unlocked: the exit finally prints
        (85.0, 85.0),
        (85.0, 85.0),
    ]
    b_path = [(100.0, 100.0)] * 10
    panel = _panel_from_paths(
        {"AAA": a_path, "BBB": b_path}, dates, locked={"AAA": {5, 6}}
    )

    def score(i: int, k: int) -> float:
        pair = (2.0, 1.0) if i < 4 else (1.0, 2.0)
        return pair[k]

    signals = _panel_signals(dates, ["AAA", "BBB"], score)
    strategy = StrategySpec(
        name="locked_exit",
        family="test",
        rebalance_freq="D",
        top_n=1,
        max_weight=1.0,
        min_holding_days=0,
    )
    result = run_event_backtest(
        panel, signals, strategy, costs, cost_profile="gross",
        initial_capital_inr=1_000_000.0, t1_settlement=False,
    )

    exits = [t for t in result.trades if t.isin == "AAA"]
    assert exits, "the locked position must eventually be sold"
    exit_trade = exits[-1]
    assert exit_trade.exit_date == dates[7]
    assert exit_trade.exit_price == pytest.approx(85.0)
    # The deferral cost is real: exiting on the lock day would have printed 95.
    assert exit_trade.exit_price < 95.0
    assert exit_trade.net_pnl < 0.0


@pytest.mark.parametrize("freq", ["D", "W", "2W", "M"])
def test_rebalance_frequencies_run_and_rank(costs, freq: str) -> None:
    dates = _business_days(60)
    panel = _panel_from_paths(_random_paths(4, 60, seed=9), dates)
    signals = _panel_signals(dates, [f"INE{k:03d}" for k in range(4)], lambda i, k: 1.0)
    strategy = _buy_hold_strategy(rebalance_freq=freq, top_n=3, max_weight=0.4)

    result = run_vectorized_backtest(
        panel, signals, strategy, costs, cost_profile="gross", initial_capital_inr=1e7
    )
    assert result.metadata["num_rebalances"] > 0
    assert result.metrics.num_trades == 0
    counts = {}
    for other in ("D", "W", "2W", "M"):
        proxy = run_vectorized_backtest(
            panel, signals, strategy.model_copy(update={"rebalance_freq": other}),
            costs, cost_profile="gross", initial_capital_inr=1e7,
        )
        counts[other] = proxy.metadata["num_rebalances"]
    assert counts["D"] >= counts["W"] >= counts["2W"] >= counts["M"]


def test_fill_modes_change_the_return_path(costs) -> None:
    dates = _business_days(60)
    panel = _panel_from_paths(_random_paths(3, 60, seed=5), dates)
    signals = _panel_signals(dates, ["INE000", "INE001", "INE002"], lambda i, k: 1.0 - k * 0.1)
    strategy = _buy_hold_strategy(top_n=3, rebalance_freq="W")

    paths = {}
    for mode in ("next_open", "next_close", "t2_open"):
        result = run_vectorized_backtest(
            panel, signals, strategy, costs, cost_profile="gross", fill_mode=mode,
            initial_capital_inr=1e7,
        )
        assert result.fill_mode == mode
        assert result.tier == "tier1_vectorized"
        paths[mode] = result.metrics.total_return

    assert len({round(value, 9) for value in paths.values()}) == 3


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------


def _experiment_config() -> ExperimentConfig:
    return ExperimentConfig(
        experiment_id="exp_test_wave2b",
        train_start=date(2021, 1, 1),
        train_end=date(2021, 12, 31),
        holdout_start=date(2022, 1, 1),
        holdout_end=date(2022, 12, 31),
        universe=UniverseRules(
            series="EQ", min_median_turnover_lacs=100.0, top_k_liquid=300,
            rebalance_universe_freq="M",
        ),
        initial_capital_inr=1_000_000.0,
        mining_cost_profile="mining_light",
        verify_cost_profiles=["gross", "statutory", "base", "stress"],
        verify_gates=VerifyGates(
            min_dsr=0.95,
            max_pbo=0.30,
            trim_top_pct=0.05,
            min_trimmed_sharpe=0.5,
            require_causality_pass=True,
            min_trades=30,
        ),
    )


def _trial_results(costs, n_trials: int = 5) -> list[BacktestResult]:
    dates = _business_days(60)
    isins = ["INE000", "INE001", "INE002"]
    panel = _panel_from_paths(_random_paths(3, 60, seed=21), dates)
    results = []
    for idx in range(n_trials):
        signals = _panel_signals(
            dates, isins, lambda i, k, idx=idx: float(np.sin(i / (idx + 2)) - k * 0.1)
        )
        strategy = StrategySpec(
            name=f"trial_{idx}",
            family="momentum",
            rebalance_freq="W",
            top_n=2,
            weighting="equal",
            max_weight=0.6,
            min_holding_days=3,
        )
        results.append(
            run_vectorized_backtest(
                panel,
                signals,
                strategy,
                costs,
                cost_profile="mining_light",
                initial_capital_inr=1e6,
                trial_id=f"trial-{idx:03d}",
            )
        )
    return results


def test_registry_append_only_lifecycle(costs, tmp_path: Path) -> None:
    registry = TrialRegistry(tmp_path / "registry")
    config = _experiment_config()
    experiment_id = registry.register_experiment(config)
    assert experiment_id == config.experiment_id
    # Idempotent for an identical config.
    assert registry.register_experiment(config) == experiment_id

    results = _trial_results(costs, n_trials=5)
    for result in results:
        assert registry.log_trial(experiment_id, result) == result.trial_id

    trial_ids, aligned_dates, matrix = registry.load_return_matrix(
        experiment_id, tier="tier1_vectorized"
    )
    assert len(trial_ids) == 5
    assert matrix.shape == (len(aligned_dates), 5)
    assert matrix.shape[0] == 60
    assert np.isfinite(matrix).all()
    listed = registry.list_trials(experiment_id)
    assert len(listed) == 5
    assert listed[0]["tier"] == "tier1_vectorized"
    assert listed[0]["metrics"]["num_trades"] == 0

    # Holdout is sealed before the freeze.
    with pytest.raises(HoldoutAccessError):
        registry.record_holdout_run(experiment_id, results[0])

    frozen_at = registry.freeze_experiment(experiment_id)
    assert frozen_at
    # Freezing is idempotent.
    assert registry.freeze_experiment(experiment_id) == frozen_at

    # No new trials after freeze.
    with pytest.raises(RegistryFrozenError):
        registry.log_trial(experiment_id, results[0])

    # Holdout reads exactly once per trial.
    run_id = registry.record_holdout_run(experiment_id, results[0])
    assert run_id
    with pytest.raises(HoldoutAccessError):
        registry.record_holdout_run(experiment_id, results[0])
    assert registry.record_holdout_run(experiment_id, results[0], allow_repeat=True)
    assert len(registry.list_holdout_runs(experiment_id)) == 2

    # The return matrix survives the freeze unchanged.
    trial_ids_after, dates_after, matrix_after = registry.load_return_matrix(experiment_id)
    assert trial_ids_after == trial_ids
    assert matrix_after.shape == matrix.shape
    assert np.allclose(matrix_after, matrix)

    registry.close()


def test_registry_logs_verification_reports(costs, tmp_path: Path) -> None:
    registry = TrialRegistry(tmp_path / "registry")
    experiment_id = registry.register_experiment(_experiment_config())
    result = _trial_results(costs, n_trials=1)[0]
    registry.log_trial(experiment_id, result)

    report = VerificationReport(
        trial_id=result.trial_id,
        strategy=result.strategy,
        overall_passed=True,
        dsr=0.97,
        n_eff=12.5,
        pbo=0.21,
        causality_passed=True,
        cost_regime_metrics={"base": result.metrics},
    )
    verification_id = registry.log_verification(experiment_id, report)
    assert verification_id

    stored = registry.list_verifications(experiment_id)
    assert len(stored) == 1
    assert stored[0]["trial_id"] == result.trial_id
    assert stored[0]["overall_passed"] is True
    assert stored[0]["dsr"] == pytest.approx(0.97)
    assert stored[0]["report"]["pbo"] == pytest.approx(0.21)

    assert registry.list_trials(experiment_id, tier="tier2_event") == []
    registry.close()


def test_registry_freezes_and_rejects_config_drift(tmp_path: Path) -> None:
    registry = TrialRegistry(tmp_path / "registry")
    config = _experiment_config()
    registry.register_experiment(config)

    drifted = config.model_copy(update={"initial_capital_inr": 2_000_000.0})
    with pytest.raises(ValueError, match="different configuration"):
        registry.register_experiment(drifted)

    assert registry.list_trials("unknown_experiment") == []
    registry.close()


def test_registry_duplicate_trial_id_rejected(costs, tmp_path: Path) -> None:
    registry = TrialRegistry(tmp_path / "registry")
    experiment_id = registry.register_experiment(_experiment_config())
    result = _trial_results(costs, n_trials=1)[0]
    registry.log_trial(experiment_id, result)
    with pytest.raises(ValueError, match="already registered"):
        registry.log_trial(experiment_id, result)
    registry.close()


# ---------------------------------------------------------------------------
# Panel matrix caching
# ---------------------------------------------------------------------------


def test_prepare_panel_matrices_shape_and_defaults() -> None:
    dates = _business_days(4)
    panel = pl.DataFrame(
        {
            "trade_date": dates * 2,
            "isin": ["A"] * 4 + ["B"] * 4,
            "adj_close": [10.0, 11.0, 12.0, 13.0, 20.0, 21.0, 22.0, 23.0],
        }
    )
    matrices = prepare_panel_matrices(panel)
    assert matrices.shape == (4, 2)
    assert matrices.date_list == dates
    assert matrices.isins == ["A", "B"]
    assert matrices.adj_open.shape == (4, 2)
    assert matrices.tradable_mask.all()
    assert not matrices.limit_lock_mask.any()
    assert matrices.vol_20d.min() == pytest.approx(0.02)
    assert matrices.adv_20d_inr.min() == pytest.approx(1e8)
    assert matrices.ret_1d.shape == (4, 2)
