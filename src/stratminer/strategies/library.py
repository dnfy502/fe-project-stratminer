"""Wave 3B: medium-term NSE cash-equity strategy library.

Six strictly causal signal families, each expressed in pure Polars:

``momentum_skip``
    Cross-sectional medium-term momentum with a skip window that avoids the
    short-term reversal zone (Jegadeesh & Titman). Optionally scaled by
    trailing realised volatility so high-beta names do not dominate.
``high_52w_proximity``
    George & Hwang (2004) 52-week-high proximity, gated on a long moving
    average so the ratio only matters inside an established uptrend.
``delivery_accumulation``
    India-specific: NSE delivery-percentage accumulation (trailing z-score vs a
    long baseline) combined with a medium-term return, both cross-sectionally
    ranked. Delivery is the closest free proxy for genuine cash buying.
``vol_breakout_trend``
    Volatility-normalised distance above a rolling mean (a t-stat style
    breakout), gated to positive values only.
``uptrend_pullback``
    Long-term uptrend plus a short-term oversold pullback: buy strength on
    weakness rather than chasing it.
``low_vol_momentum``
    Defensive risk-adjusted momentum: percentile ranks of medium-term return
    and inverse trailing volatility, only for names with positive momentum.

Causality contract
------------------
Every function:

* sorts the panel by ``(isin, trade_date)`` before any window operation;
* applies all time-series windows with ``.over("isin")`` and non-negative
  shifts/rolling windows only (the panel is chronological, so a rolling window
  only ever looks backwards);
* applies all cross-sectional operations with ``.over("trade_date")``;
* treats ``NaN`` exactly like ``null`` (the Tier 2 causality harness corrupts
  future market columns with NumPy, which turns past nulls into ``NaN``);
* returns ``DataFrame[trade_date, isin, signal]`` with finite ``Float64``
  values, ``null`` meaning "no opinion" (untradable, flat or non-positive).

The result is that perturbing any data after a cutoff can never change a signal
on or before that cutoff, which ``causality_perturbation_test`` asserts.
"""

from __future__ import annotations

import itertools
import random
from dataclasses import dataclass
from typing import Any

import polars as pl

from ..backtest.contract import SignalFn
from ..types import RebalanceFreq, StrategySpec

__all__ = [
    "StrategyDefinition",
    "STRATEGY_REGISTRY",
    "list_families",
    "get_strategy_definition",
    "get_signal_fn",
    "generate_candidate_grid",
    "get_param_neighbors",
]

_EPS = 1e-6
_MIN_VOL_FLOOR = 1e-4


# ---------------------------------------------------------------------------
# Signal plumbing
# ---------------------------------------------------------------------------


def _prepare(panel: pl.DataFrame) -> pl.DataFrame:
    """Normalise missing values and put rows in causal (isin, date) order.

    ``NaN`` and ``null`` are unified to ``null`` so the outcome cannot depend on
    which flavour of missingness an upstream stage produced. Sorting by
    ``isin`` then ``trade_date`` is what makes every later ``.over("isin")``
    window chronological.
    """

    if not isinstance(panel, pl.DataFrame):
        raise TypeError(f"panel must be a polars DataFrame, got {type(panel)!r}")
    missing = [name for name in ("trade_date", "isin") if name not in panel.columns]
    if missing:
        raise ValueError(f"panel is missing required columns: {missing}")

    frame = panel
    float_cols = [
        name
        for name, dtype in frame.schema.items()
        if isinstance(dtype, pl.DataType) and dtype.is_float()
    ]
    if float_cols:
        frame = frame.with_columns([pl.col(name).fill_nan(None) for name in float_cols])
    return frame.sort(["isin", "trade_date"])


def _finalize(frame: pl.DataFrame) -> pl.DataFrame:
    """Project to the canonical signal schema, gating non-positive/non-tradable rows.

    Long-only strategies treat a null signal as "no opinion"; emitting ``0.0``
    would make a flat name look like a rankable candidate.
    """

    gate = pl.col("signal").is_finite() & (pl.col("signal") > 0.0)
    if "tradable_mask" in frame.columns:
        gate = gate & pl.col("tradable_mask").cast(pl.Boolean, strict=False).fill_null(False)
    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        pl.when(gate).then(pl.col("signal")).otherwise(None).cast(pl.Float64).alias("signal"),
    )


def _int_param(params: dict[str, Any], key: str, default: int, *, minimum: int = 2) -> int:
    value = int(params.get(key, default))
    if value < minimum:
        raise ValueError(f"{key} must be >= {minimum}, got {value}")
    return value


def _float_param(params: dict[str, Any], key: str, default: float) -> float:
    return float(params.get(key, default))


def _cross_sectional_rank(expr: pl.Expr) -> pl.Expr:
    """Percentile rank in (0, 1] of ``expr`` within each trading date."""

    return expr.rank(method="average").over("trade_date") / expr.count().over("trade_date")


# ---------------------------------------------------------------------------
# 1. Momentum with skip window
# ---------------------------------------------------------------------------


def momentum_skip_signal(panel: pl.DataFrame, params: dict[str, Any]) -> pl.DataFrame:
    """``adj_close[skip] / adj_close[lookback] - 1``, optionally vol-scaled."""

    lookback = _int_param(params, "lookback_days", 120)
    skip = _int_param(params, "skip_days", 10, minimum=1)
    if skip >= lookback:
        raise ValueError(f"skip_days ({skip}) must be smaller than lookback_days ({lookback})")
    vol_scale = bool(params.get("vol_scale", False))

    frame = _prepare(panel)
    close = pl.col("adj_close")
    signal = (
        close.shift(skip).over("isin") / close.shift(lookback).over("isin") - 1.0
    )
    if vol_scale:
        signal = signal / pl.col("vol_20d").clip(lower_bound=_MIN_VOL_FLOOR)
    return _finalize(frame.with_columns(signal.alias("signal")))


# ---------------------------------------------------------------------------
# 2. 52-week high proximity
# ---------------------------------------------------------------------------


def high_52w_proximity_signal(panel: pl.DataFrame, params: dict[str, Any]) -> pl.DataFrame:
    """Distance below the rolling high, gated on a long moving-average uptrend."""

    window = _int_param(params, "window_days", 252)
    trend_ma = _int_param(params, "trend_ma_days", 100)

    frame = _prepare(panel)
    close = pl.col("adj_close")
    rolling_high = pl.col("adj_high").rolling_max(
        window_size=window, min_samples=window
    ).over("isin")
    trend_mean = close.rolling_mean(window_size=trend_ma, min_samples=trend_ma).over("isin")
    signal = (
        pl.when(close > trend_mean)
        .then(close / rolling_high)
        .otherwise(None)
        .alias("signal")
    )
    return _finalize(frame.with_columns(signal))


# ---------------------------------------------------------------------------
# 3. Delivery-percentage accumulation
# ---------------------------------------------------------------------------


def delivery_accumulation_signal(panel: pl.DataFrame, params: dict[str, Any]) -> pl.DataFrame:
    """Trailing delivery z-score + medium-term return, both cross-sectionally ranked.

    ``deliv_per`` is forward-filled per ISIN (a stale delivery print is better
    than a hole and is causal), then compared against a long baseline. Rows
    without a usable delivery series simply produce a null signal.
    """

    deliv_window = _int_param(params, "deliv_window", 20)
    baseline_window = _int_param(params, "baseline_window", 60)
    mom_window = _int_param(params, "mom_window", 60)
    min_deliv_z = _float_param(params, "min_deliv_z", 0.0)
    if "deliv_per" not in panel.columns:
        raise ValueError("delivery_accumulation requires the 'deliv_per' column")

    frame = _prepare(panel)
    deliv = pl.col("deliv_per").forward_fill()
    fast_mean = deliv.rolling_mean(window_size=deliv_window, min_samples=deliv_window).over("isin")
    base_mean = deliv.rolling_mean(
        window_size=baseline_window, min_samples=baseline_window
    ).over("isin")
    base_std = deliv.rolling_std(
        window_size=baseline_window, min_samples=baseline_window
    ).over("isin")
    close = pl.col("adj_close")
    momentum = close / close.shift(mom_window).over("isin") - 1.0

    frame = frame.with_columns(
        fast_mean.alias("_deliv_fast"),
        base_mean.alias("_deliv_base"),
        base_std.alias("_deliv_std"),
        momentum.alias("_mom"),
    ).with_columns(
        ((pl.col("_deliv_fast") - pl.col("_deliv_base")) / (pl.col("_deliv_std") + _EPS)).alias(
            "_deliv_z"
        )
    )

    eligible = (pl.col("_deliv_z") >= min_deliv_z) & (pl.col("_mom") > 0.0)
    frame = frame.with_columns(
        pl.when(eligible).then(pl.col("_deliv_z")).otherwise(None).alias("_z_gated"),
        pl.when(eligible).then(pl.col("_mom")).otherwise(None).alias("_mom_gated"),
    ).with_columns(
        (
            0.5 * _cross_sectional_rank(pl.col("_z_gated"))
            + 0.5 * _cross_sectional_rank(pl.col("_mom_gated"))
        ).alias("signal")
    )
    return _finalize(frame)


# ---------------------------------------------------------------------------
# 4. Volatility-normalised breakout
# ---------------------------------------------------------------------------


def vol_breakout_trend_signal(panel: pl.DataFrame, params: dict[str, Any]) -> pl.DataFrame:
    """T-stat style distance above a rolling mean, negative values discarded."""

    breakout_window = _int_param(params, "breakout_window", 40)
    vol_window = _int_param(params, "vol_window", 20)

    frame = _prepare(panel)
    close = pl.col("adj_close")
    roll_mean = close.rolling_mean(
        window_size=breakout_window, min_samples=breakout_window
    ).over("isin")
    roll_std = close.rolling_std(window_size=vol_window, min_samples=vol_window).over("isin")
    signal = ((close - roll_mean) / (roll_std + _EPS)).alias("signal")
    return _finalize(frame.with_columns(signal))


# ---------------------------------------------------------------------------
# 5. Uptrend + short-term pullback
# ---------------------------------------------------------------------------


def uptrend_pullback_signal(panel: pl.DataFrame, params: dict[str, Any]) -> pl.DataFrame:
    """Inside a long uptrend, buy the names that just pulled back."""

    trend_ma = _int_param(params, "trend_ma_days", 150)
    pullback = _int_param(params, "pullback_days", 10, minimum=1)

    frame = _prepare(panel)
    close = pl.col("adj_close")
    trend_mean = close.rolling_mean(window_size=trend_ma, min_samples=trend_ma).over("isin")
    pullback_return = close / close.shift(pullback).over("isin") - 1.0
    eligible = (close > trend_mean) & (pullback_return < 0.0)
    signal = (
        pl.when(eligible)
        .then(-pullback_return)
        .otherwise(None)
        .alias("signal")
    )
    return _finalize(frame.with_columns(signal))


# ---------------------------------------------------------------------------
# 6. Low-volatility momentum
# ---------------------------------------------------------------------------


def low_vol_momentum_signal(panel: pl.DataFrame, params: dict[str, Any]) -> pl.DataFrame:
    """Rank of momentum plus rank of inverse volatility, positive momentum only."""

    mom_window = _int_param(params, "mom_window", 120)
    vol_window = _int_param(params, "vol_window", 60)

    frame = _prepare(panel)
    close = pl.col("adj_close")
    momentum = close / close.shift(mom_window).over("isin") - 1.0
    if "ret_1d" in frame.columns:
        daily_ret = pl.col("ret_1d")
    else:
        daily_ret = close / close.shift(1).over("isin") - 1.0
    trailing_vol = daily_ret.rolling_std(
        window_size=vol_window, min_samples=vol_window
    ).over("isin")

    eligible = (momentum > 0.0) & trailing_vol.is_not_null()
    frame = frame.with_columns(
        pl.when(eligible).then(momentum).otherwise(None).alias("_mom_gated"),
        pl.when(eligible).then(-trailing_vol).otherwise(None).alias("_inv_vol_gated"),
    ).with_columns(
        (
            0.5 * _cross_sectional_rank(pl.col("_mom_gated"))
            + 0.5 * _cross_sectional_rank(pl.col("_inv_vol_gated"))
        ).alias("signal")
    )
    return _finalize(frame)


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class StrategyDefinition:
    """Everything the miner and verifier need to know about one family."""

    family: str
    description: str
    signal_fn: SignalFn
    default_params: dict[str, Any]
    param_grid: dict[str, list[Any]]
    default_rebalance: RebalanceFreq
    default_top_n: int
    default_min_holding_days: int


STRATEGY_REGISTRY: dict[str, StrategyDefinition] = {
    "momentum_skip": StrategyDefinition(
        family="momentum_skip",
        description=(
            "Medium-term cross-sectional momentum with a skip window to sidestep "
            "short-term reversal; optional volatility scaling."
        ),
        signal_fn=momentum_skip_signal,
        default_params={"lookback_days": 120, "skip_days": 10, "vol_scale": False},
        param_grid={
            "lookback_days": [60, 120, 180],
            "skip_days": [5, 10, 20],
            "vol_scale": [False, True],
        },
        default_rebalance="2W",
        default_top_n=15,
        default_min_holding_days=10,
    ),
    "high_52w_proximity": StrategyDefinition(
        family="high_52w_proximity",
        description=(
            "George & Hwang 52-week-high proximity, gated on price trading above a "
            "long moving average."
        ),
        signal_fn=high_52w_proximity_signal,
        default_params={"window_days": 252, "trend_ma_days": 100},
        param_grid={"window_days": [126, 200, 252], "trend_ma_days": [50, 100]},
        default_rebalance="2W",
        default_top_n=15,
        default_min_holding_days=10,
    ),
    "delivery_accumulation": StrategyDefinition(
        family="delivery_accumulation",
        description=(
            "NSE delivery-percentage accumulation z-score combined with medium-term "
            "return, both cross-sectionally ranked."
        ),
        signal_fn=delivery_accumulation_signal,
        default_params={
            "deliv_window": 20,
            "baseline_window": 60,
            "mom_window": 60,
            "min_deliv_z": 0.0,
        },
        param_grid={
            "deliv_window": [10, 20],
            "baseline_window": [60],
            "mom_window": [20, 60],
            "min_deliv_z": [0.0, 0.5, 1.0],
        },
        default_rebalance="W",
        default_top_n=15,
        default_min_holding_days=5,
    ),
    "vol_breakout_trend": StrategyDefinition(
        family="vol_breakout_trend",
        description=(
            "Volatility-normalised breakout: distance above a rolling mean divided "
            "by trailing realised volatility."
        ),
        signal_fn=vol_breakout_trend_signal,
        default_params={"breakout_window": 40, "vol_window": 20},
        param_grid={"breakout_window": [20, 40, 60], "vol_window": [20, 40]},
        default_rebalance="W",
        default_top_n=10,
        default_min_holding_days=5,
    ),
    "uptrend_pullback": StrategyDefinition(
        family="uptrend_pullback",
        description=(
            "Long-term uptrend filter plus a short-term oversold pullback; buys "
            "strength on weakness instead of chasing breakouts."
        ),
        signal_fn=uptrend_pullback_signal,
        default_params={"trend_ma_days": 150, "pullback_days": 10},
        param_grid={"trend_ma_days": [100, 150, 200], "pullback_days": [5, 10, 15]},
        default_rebalance="W",
        default_top_n=15,
        default_min_holding_days=10,
    ),
    "low_vol_momentum": StrategyDefinition(
        family="low_vol_momentum",
        description=(
            "Defensive risk-adjusted momentum: percentile ranks of medium-term "
            "return and inverse trailing volatility for positive-momentum names."
        ),
        signal_fn=low_vol_momentum_signal,
        default_params={"mom_window": 120, "vol_window": 60},
        param_grid={"mom_window": [60, 120], "vol_window": [40, 60]},
        default_rebalance="M",
        default_top_n=20,
        default_min_holding_days=20,
    ),
}


# ---------------------------------------------------------------------------
# Registry helpers
# ---------------------------------------------------------------------------


def list_families() -> list[str]:
    """Registered family names, in deterministic registry order."""

    return list(STRATEGY_REGISTRY)


def get_strategy_definition(family: str) -> StrategyDefinition:
    try:
        return STRATEGY_REGISTRY[family]
    except KeyError as exc:
        raise ValueError(
            f"unknown strategy family {family!r}; known families: {list_families()}"
        ) from exc


def get_signal_fn(family: str) -> SignalFn:
    return get_strategy_definition(family).signal_fn


def _param_combinations(definition: StrategyDefinition) -> list[dict[str, Any]]:
    """Cartesian product of a family's parameter grid, in declaration order."""

    keys = list(definition.param_grid)
    values = [definition.param_grid[key] for key in keys]
    return [dict(zip(keys, combo, strict=True)) for combo in itertools.product(*values)]


def _spec_name(
    family: str, params: dict[str, Any], rebalance: RebalanceFreq, top_n: int
) -> str:
    encoded = "_".join(f"{key}{params[key]}" for key in sorted(params))
    return f"{family}__{encoded}__{rebalance}__top{top_n}"


def _build_catalog(
    families: list[str],
    rebalance_freqs: tuple[RebalanceFreq, ...],
    top_n_values: tuple[int, ...],
) -> dict[str, list[StrategySpec]]:
    catalog: dict[str, list[StrategySpec]] = {}
    for family in families:
        definition = get_strategy_definition(family)
        specs: list[StrategySpec] = []
        for params in _param_combinations(definition):
            for rebalance in rebalance_freqs:
                for top_n in top_n_values:
                    specs.append(
                        StrategySpec(
                            name=_spec_name(family, params, rebalance, top_n),
                            family=family,
                            params=dict(params),
                            rebalance_freq=rebalance,
                            top_n=int(top_n),
                            weighting="equal",
                            max_weight=0.15,
                            min_holding_days=definition.default_min_holding_days,
                            long_only=True,
                        )
                    )
        catalog[family] = specs
    return catalog


def generate_candidate_grid(
    families: list[str] | None = None,
    *,
    rebalance_freqs: tuple[RebalanceFreq, ...] = ("W", "2W", "M"),
    top_n_values: tuple[int, ...] = (10, 15, 20),
    max_trials: int | None = None,
    seed: int = 42,
) -> list[StrategySpec]:
    """Deterministic catalogue of medium-term candidates.

    Without ``max_trials`` this is the full grid (several hundred specs). With a
    budget, sampling is *stratified*: each family's catalogue is shuffled with a
    seeded RNG and names are drawn round-robin, so even ten trials touch every
    selected family.
    """

    selected = list_families() if families is None else list(families)
    if not selected:
        return []
    unknown = [family for family in selected if family not in STRATEGY_REGISTRY]
    if unknown:
        raise ValueError(f"unknown strategy families: {unknown}; known: {list_families()}")
    # De-duplicate while preserving the caller's order.
    selected = list(dict.fromkeys(selected))
    if not rebalance_freqs:
        raise ValueError("rebalance_freqs must not be empty")
    if not top_n_values:
        raise ValueError("top_n_values must not be empty")
    if any(int(top_n) <= 0 for top_n in top_n_values):
        raise ValueError("top_n_values must be positive")

    catalog = _build_catalog(selected, tuple(rebalance_freqs), tuple(top_n_values))
    full: list[StrategySpec] = [spec for family in selected for spec in catalog[family]]

    if max_trials is None:
        return full
    if int(max_trials) < 0:
        raise ValueError("max_trials must be non-negative")
    budget = int(max_trials)
    if budget >= len(full):
        return full
    if budget == 0:
        return []

    rng = random.Random(seed)
    pools: dict[str, list[StrategySpec]] = {}
    for family in selected:
        pool = list(catalog[family])
        rng.shuffle(pool)
        pools[family] = pool

    cursors = {family: 0 for family in selected}
    chosen: list[StrategySpec] = []
    while len(chosen) < budget:
        progressed = False
        for family in selected:
            if len(chosen) >= budget:
                break
            pool = pools[family]
            cursor = cursors[family]
            if cursor < len(pool):
                chosen.append(pool[cursor])
                cursors[family] = cursor + 1
                progressed = True
        if not progressed:
            break
    return chosen


# ---------------------------------------------------------------------------
# Parameter neighbours (Tier 2 stability)
# ---------------------------------------------------------------------------

# Keys whose legal minimum is 1 rather than 2 (a one-day shift is meaningful).
_SHIFT_KEYS = ("skip_days", "pullback_days")


def _params_valid(family: str, params: dict[str, Any]) -> bool:
    if family == "momentum_skip":
        lookback = int(params.get("lookback_days", 120))
        skip = int(params.get("skip_days", 10))
        return 1 <= skip < lookback
    for key, value in params.items():
        if key.endswith("_days") or key.endswith("_window"):
            minimum = 1 if key in _SHIFT_KEYS else 2
            if not isinstance(value, (int, float)) or int(value) < minimum:
                return False
        if key.startswith("min_") and isinstance(value, (int, float)) and float(value) < 0.0:
            return False
    return True


def _relative_variants(value: int | float, *, is_int: bool) -> list[int | float]:
    if is_int:
        base = int(value)
        low = max(1, int(round(base * 0.8)))
        high = max(1, int(round(base * 1.2)))
        variants: list[int | float] = [low, high]
    else:
        base_f = float(value)
        variants = [base_f * 0.8, base_f * 1.2]
    return variants


def get_param_neighbors(spec: StrategySpec) -> list[dict[str, Any]]:
    """One-step perturbations of every numeric parameter in ``spec.params``.

    Parameters that live on the family grid move to the adjacent grid values;
    numeric parameters outside the grid move by +/-20% (integer types are
    preserved). Invalid combinations such as ``skip_days >= lookback_days`` are
    dropped and the result is de-duplicated.
    """

    definition = get_strategy_definition(spec.family)
    current = dict(spec.params)
    neighbors: list[dict[str, Any]] = []
    seen: set[tuple[tuple[str, Any], ...]] = {tuple(sorted(current.items(), key=lambda kv: kv[0]))}

    for key, value in current.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        is_int = isinstance(value, int) and not isinstance(value, bool)
        grid = definition.param_grid.get(key)
        variants: list[int | float] = []
        if grid is not None:
            try:
                index = grid.index(value)
            except ValueError:
                index = None
            if index is not None:
                if index > 0:
                    variants.append(grid[index - 1])
                if index < len(grid) - 1:
                    variants.append(grid[index + 1])
        if not variants:
            # Outside the grid, or a one-value grid with no adjacent step.
            variants = _relative_variants(value, is_int=is_int)

        for variant in variants:
            new_value: int | float = int(variant) if is_int else float(variant)
            if new_value == value:
                continue
            candidate = dict(current)
            candidate[key] = new_value
            if not _params_valid(spec.family, candidate):
                continue
            marker = tuple(sorted(candidate.items(), key=lambda kv: kv[0]))
            if marker in seen:
                continue
            seen.add(marker)
            neighbors.append(candidate)
    return neighbors
