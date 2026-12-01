"""Wave 3B tests: medium-term NSE strategy library and candidate grids.

The important guarantee is *causality*: every built-in family is run through
``causality_perturbation_test``, which corrupts all post-cutoff market data and
asserts that pre-cutoff signals are bit-for-bit unchanged. A family that peeks
at the future fails here instead of poisoning the trial registry.
"""

from __future__ import annotations

import itertools
import math
from datetime import date, timedelta
from typing import Any

import numpy as np
import polars as pl
import pytest

from stratminer.backtest import validate_signals_df
from stratminer.strategies import (
    STRATEGY_REGISTRY,
    StrategyDefinition,
    generate_candidate_grid,
    get_param_neighbors,
    get_signal_fn,
    get_strategy_definition,
    list_families,
)
from stratminer.types import EQUITY_PANEL_COLUMNS, StrategySpec
from stratminer.verify import causality_perturbation_test

FAMILIES: list[str] = list(STRATEGY_REGISTRY)
TRADING_DAYS = 252


# ---------------------------------------------------------------------------
# Synthetic NSE cash-equity panel
# ---------------------------------------------------------------------------


def _business_days(n_days: int, start: date = date(2024, 1, 1)) -> list[date]:
    days: list[date] = []
    cursor = start
    while len(days) < n_days:
        if cursor.weekday() < 5:
            days.append(cursor)
        cursor += timedelta(days=1)
    return days


def build_equity_panel(
    n_days: int = 300, n_stocks: int = 15, seed: int = 11
) -> pl.DataFrame:
    """300 business days x 15 names with trends, delivery % and tradability masks."""

    rng = np.random.default_rng(seed)
    dates = _business_days(n_days)
    day_index = np.arange(n_days, dtype=float)

    columns: dict[str, list[Any]] = {name: [] for name in EQUITY_PANEL_COLUMNS}

    for stock in range(n_stocks):
        isin = f"INE{stock:07d}A01"
        symbol = f"STK{stock:02d}"
        start_price = float(rng.uniform(80.0, 420.0))
        drift = float(rng.uniform(0.0001, 0.0009))
        vol = float(rng.uniform(0.010, 0.022))
        cycle_amp = float(rng.uniform(0.0005, 0.0025))
        phase = float(rng.uniform(0.0, 2.0 * math.pi))

        cycle = cycle_amp * np.sin(day_index / 28.0 + phase)
        shocks = rng.normal(0.0, vol, n_days)
        returns = np.clip(drift + cycle + shocks, -0.09, 0.12)
        returns[0] = 0.0
        adj_close = start_price * np.exp(np.cumsum(returns))

        high_u = rng.uniform(0.002, 0.020, n_days)
        low_u = rng.uniform(0.002, 0.020, n_days)
        adj_high = adj_close * (1.0 + high_u)
        adj_low = adj_close * (1.0 - low_u)
        adj_open = adj_close * (1.0 + rng.normal(0.0, 0.004, n_days))
        volume = np.round(np.exp(rng.normal(12.0, 0.6, n_days))).astype(np.int64) + 1_000
        turnover_lacs = adj_close * volume / 1.0e5

        deliv_base = 55.0 + 8.0 * np.sin(day_index / 40.0 + phase)
        deliv_per = np.clip(rng.normal(deliv_base, 12.0), 0.0, 100.0)
        deliv_missing = rng.random(n_days) < 0.05
        spread = 4.0 + np.abs(rng.normal(0.0, 2.0, n_days))

        for offset, day in enumerate(dates):
            locked = (offset + stock * 3) % 61 == 0
            deliv_value = None if deliv_missing[offset] else round(float(deliv_per[offset]), 4)
            columns["trade_date"].append(day)
            columns["isin"].append(isin)
            columns["symbol"].append(symbol)
            columns["series"].append("EQ")
            columns["open"].append(round(float(adj_open[offset]), 4))
            columns["high"].append(round(float(adj_high[offset]), 4))
            columns["low"].append(round(float(adj_low[offset]), 4))
            columns["close"].append(round(float(adj_close[offset]), 4))
            columns["prev_close"].append(None)  # filled per-ISIN below
            columns["volume"].append(int(volume[offset]))
            columns["turnover_lacs"].append(round(float(turnover_lacs[offset]), 4))
            columns["deliv_qty"].append(
                None if deliv_value is None else int(volume[offset] * deliv_value / 100.0)
            )
            columns["deliv_per"].append(deliv_value)
            columns["price_adj_factor"].append(1.0)
            columns["tr_adj_factor"].append(1.0)
            columns["adj_open"].append(round(float(adj_open[offset]), 4))
            columns["adj_high"].append(round(float(adj_high[offset]), 4))
            columns["adj_low"].append(round(float(adj_low[offset]), 4))
            columns["adj_close"].append(round(float(adj_close[offset]), 4))
            columns["ret_1d"].append(None)  # filled per-ISIN below
            columns["eq_mask"].append(True)
            liquid = float(turnover_lacs[offset]) > 2.0
            columns["liq_mask"].append(liquid)
            columns["limit_lock_mask"].append(bool(locked))
            columns["tradable_mask"].append(bool(liquid and not locked))
            columns["adv_20d_inr"].append(None)  # filled per-ISIN below
            columns["vol_20d"].append(None)  # filled per-ISIN below
            columns["spread_proxy_bps"].append(round(float(spread[offset]), 4))

    panel = pl.DataFrame(columns).with_columns(
        pl.col("trade_date").cast(pl.Date),
        pl.col("isin").cast(pl.Utf8),
        pl.col("symbol").cast(pl.Utf8),
        pl.col("series").cast(pl.Utf8),
    )
    panel = panel.with_columns(
        pl.col("adj_close").shift(1).over("isin").alias("prev_close"),
        (pl.col("adj_close") / pl.col("adj_close").shift(1).over("isin") - 1.0).alias("ret_1d"),
        pl.col("turnover_lacs").fill_null(0.0).mul(1.0e5).alias("_turnover_inr"),
    )
    panel = panel.with_columns(
        pl.col("_turnover_inr")
        .rolling_mean(window_size=20, min_samples=1)
        .over("isin")
        .alias("adv_20d_inr"),
        (
            pl.col("ret_1d").rolling_std(window_size=20, min_samples=5).over("isin")
            * math.sqrt(TRADING_DAYS)
        ).alias("vol_20d"),
    )
    return panel.drop("_turnover_inr").select(list(EQUITY_PANEL_COLUMNS))


@pytest.fixture(scope="module")
def panel() -> pl.DataFrame:
    return build_equity_panel()


def _default_spec(family: str) -> StrategySpec:
    definition = get_strategy_definition(family)
    return StrategySpec(
        name=f"default_{family}",
        family=family,
        params=dict(definition.default_params),
        rebalance_freq=definition.default_rebalance,
        top_n=definition.default_top_n,
        min_holding_days=definition.default_min_holding_days,
    )


def _non_null_signals(signals: pl.DataFrame) -> pl.Series:
    return signals["signal"].drop_nulls()


# ---------------------------------------------------------------------------
# Panel fixture sanity
# ---------------------------------------------------------------------------


def test_synthetic_panel_matches_canonical_schema(panel: pl.DataFrame) -> None:
    assert tuple(panel.columns) == EQUITY_PANEL_COLUMNS
    assert panel.height == 300 * 15
    assert panel["trade_date"].n_unique() == 300
    assert panel["isin"].n_unique() == 15
    assert panel["deliv_per"].null_count() > 0
    assert panel["vol_20d"].null_count() > 0
    assert (~panel["tradable_mask"]).sum() > 0
    assert panel.select(pl.struct("trade_date", "isin").n_unique()).item() == panel.height


# ---------------------------------------------------------------------------
# Signal validity and non-triviality for every family
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("family", FAMILIES)
def test_default_signals_are_valid_positive_and_rich(panel: pl.DataFrame, family: str) -> None:
    definition = get_strategy_definition(family)
    assert isinstance(definition, StrategyDefinition)

    raw = definition.signal_fn(panel, dict(definition.default_params))
    signals = validate_signals_df(raw)

    assert signals.columns == ["trade_date", "isin", "signal"]
    assert signals.schema["signal"] == pl.Float64
    assert signals.height == panel.height

    non_null = _non_null_signals(signals)
    assert non_null.len() >= 25, f"{family} produces too few positive signals"
    values = non_null.to_numpy()
    assert np.isfinite(values).all()
    assert (values > 0.0).all()

    active_dates = signals.filter(pl.col("signal").is_not_null())["trade_date"].n_unique()
    assert active_dates >= 10, f"{family} only fires on {active_dates} dates"


@pytest.mark.parametrize("family", FAMILIES)
def test_untradable_rows_never_carry_a_signal(panel: pl.DataFrame, family: str) -> None:
    definition = get_strategy_definition(family)
    signals = validate_signals_df(definition.signal_fn(panel, dict(definition.default_params)))
    untradable = panel.filter(~pl.col("tradable_mask")).select("trade_date", "isin")
    assert untradable.height > 0
    leaked = signals.join(untradable, on=["trade_date", "isin"], how="inner").filter(
        pl.col("signal").is_not_null()
    )
    assert leaked.height == 0


@pytest.mark.parametrize("family", FAMILIES)
def test_every_family_passes_causality_gate(panel: pl.DataFrame, family: str) -> None:
    definition = get_strategy_definition(family)
    gate = causality_perturbation_test(
        definition.signal_fn, panel, dict(definition.default_params)
    )
    assert gate.passed is True, f"{family}: {gate.summary}"
    assert gate.status == "PASS"


@pytest.mark.parametrize("family", FAMILIES)
def test_every_grid_param_combination_executes(panel: pl.DataFrame, family: str) -> None:
    definition = get_strategy_definition(family)
    keys = list(definition.param_grid)
    combos = list(itertools.product(*(definition.param_grid[key] for key in keys)))
    for combo in combos:
        params = dict(zip(keys, combo, strict=True))
        signals = validate_signals_df(definition.signal_fn(panel, params))
        assert signals.height == panel.height


def test_momentum_rejects_skip_beyond_lookback(panel: pl.DataFrame) -> None:
    definition = get_strategy_definition("momentum_skip")
    with pytest.raises(ValueError):
        definition.signal_fn(panel, {"lookback_days": 20, "skip_days": 20, "vol_scale": False})


# ---------------------------------------------------------------------------
# Registry helpers
# ---------------------------------------------------------------------------


def test_registry_helpers_expose_all_six_families() -> None:
    families = list_families()
    assert families == list(STRATEGY_REGISTRY)
    assert len(families) == 6
    for family in families:
        definition = get_strategy_definition(family)
        assert definition.family == family
        assert definition.description
        assert definition.default_params
        assert definition.param_grid
        assert definition.default_top_n > 0
        assert definition.default_min_holding_days >= 0
        assert definition.default_rebalance in ("D", "W", "2W", "M")
        assert get_signal_fn(family) is definition.signal_fn


def test_unknown_family_is_rejected() -> None:
    with pytest.raises(ValueError):
        get_strategy_definition("does_not_exist")
    with pytest.raises(ValueError):
        generate_candidate_grid(["does_not_exist"])


# ---------------------------------------------------------------------------
# Candidate grid
# ---------------------------------------------------------------------------


def _grid_size_per_family(family: str) -> int:
    definition = get_strategy_definition(family)
    combos = 1
    for values in definition.param_grid.values():
        combos *= len(values)
    return combos * 3 * 3  # 3 rebalance freqs x 3 top_n values


def test_full_grid_is_rich_and_consistent() -> None:
    specs = generate_candidate_grid()
    assert len(specs) >= 300
    assert len({spec.name for spec in specs}) == len(specs)
    assert {spec.family for spec in specs} == set(STRATEGY_REGISTRY)
    assert len(specs) == sum(_grid_size_per_family(family) for family in FAMILIES)

    for spec in specs:
        assert isinstance(spec, StrategySpec)
        definition = get_strategy_definition(spec.family)
        assert set(spec.params) == set(definition.param_grid)
        for key, value in spec.params.items():
            assert value in definition.param_grid[key]
        assert spec.rebalance_freq in ("W", "2W", "M")
        assert spec.top_n in (10, 15, 20)
        assert spec.weighting == "equal"
        assert spec.long_only is True
        assert spec.min_holding_days == definition.default_min_holding_days


@pytest.mark.parametrize("budget", [10, 50])
def test_stratified_budget_covers_every_family(budget: int) -> None:
    specs = generate_candidate_grid(max_trials=budget)
    assert len(specs) == budget
    assert {spec.family for spec in specs} == set(STRATEGY_REGISTRY)
    assert len({spec.name for spec in specs}) == budget

    repeated = generate_candidate_grid(max_trials=budget)
    assert [spec.name for spec in repeated] == [spec.name for spec in specs]

    other_seed = generate_candidate_grid(max_trials=budget, seed=7)
    assert len(other_seed) == budget
    assert {spec.family for spec in other_seed} == set(STRATEGY_REGISTRY)


def test_budget_allocation_is_balanced() -> None:
    specs = generate_candidate_grid(max_trials=50)
    counts = {family: 0 for family in FAMILIES}
    for spec in specs:
        counts[spec.family] += 1
    assert min(counts.values()) >= 8
    assert max(counts.values()) - min(counts.values()) <= 1
    assert sum(counts.values()) == 50


def test_grid_respects_subset_and_budget_edges() -> None:
    subset = ["momentum_skip", "low_vol_momentum"]
    specs = generate_candidate_grid(subset, max_trials=10)
    assert len(specs) == 10
    assert {spec.family for spec in specs} == set(subset)

    assert generate_candidate_grid(max_trials=0) == []

    full = generate_candidate_grid()
    assert generate_candidate_grid(max_trials=len(full) + 50) == full


# ---------------------------------------------------------------------------
# Parameter neighbours (Tier 2 stability)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("family", FAMILIES)
def test_param_neighbors_are_distinct_valid_and_executable(
    panel: pl.DataFrame, family: str
) -> None:
    definition = get_strategy_definition(family)
    spec = _default_spec(family)
    neighbors = get_param_neighbors(spec)

    assert len(neighbors) >= 1
    markers = {tuple(sorted(neighbor.items())) for neighbor in neighbors}
    assert len(markers) == len(neighbors)
    assert dict(definition.default_params) not in neighbors

    for neighbor in neighbors:
        assert set(neighbor) == set(definition.default_params)
        changed = [
            key
            for key in neighbor
            if neighbor[key] != definition.default_params[key]
        ]
        assert len(changed) == 1
        for key, value in neighbor.items():
            original = definition.default_params[key]
            if key != changed[0]:
                assert value == original
                continue
            if isinstance(original, int) and not isinstance(original, bool):
                assert isinstance(value, int) and not isinstance(value, bool)
            grid = definition.param_grid[key]
            if len(grid) > 1:
                assert value in grid
            else:
                # Singleton grids fall back to a +/-20% relative step.
                assert value != original
                assert value > 0

        signals = validate_signals_df(definition.signal_fn(panel, neighbor))
        assert signals.height == panel.height
        assert _non_null_signals(signals).len() > 0

    if family == "momentum_skip":
        for neighbor in neighbors:
            assert neighbor["skip_days"] < neighbor["lookback_days"]


def test_neighbor_grid_values_step_by_one() -> None:
    spec = _default_spec("high_52w_proximity")
    neighbors = get_param_neighbors(spec)
    window_values = sorted(
        neighbor["window_days"] for neighbor in neighbors if "window_days" in neighbor
    )
    assert 200 in window_values
    assert 252 in window_values

    trend_values = sorted(
        neighbor["trend_ma_days"] for neighbor in neighbors if "trend_ma_days" in neighbor
    )
    assert 50 in trend_values


def test_neighbors_outside_the_grid_move_by_twenty_percent() -> None:
    definition = get_strategy_definition("delivery_accumulation")
    params = dict(definition.default_params)
    params["baseline_window"] = 75  # not on the [60] grid
    spec = StrategySpec(name="offs", family="delivery_accumulation", params=params)
    neighbors = get_param_neighbors(spec)
    baseline_values = {
        neighbor["baseline_window"]
        for neighbor in neighbors
        if neighbor["baseline_window"] != params["baseline_window"]
    }
    assert baseline_values == {60, 90}
    assert all(isinstance(value, int) for value in baseline_values)
