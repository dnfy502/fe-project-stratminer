"""Tier 1: fast vectorised backtest screener.

The panel is pivoted **once** into ``(T, N)`` NumPy matrices; a numba ``njit``
core then replays daily portfolio accounting for many strategy configurations in
milliseconds each. That is what makes mining 500 configs feasible.

Execution model (engine-owned, never the strategy's job)
--------------------------------------------------------
A signal computed from the close of day ``t`` is executed by the engine:

* ``next_open``  - at the open of ``t+1`` (overnight then intraday split),
* ``next_close`` - at the close of ``t+1``,
* ``t2_open``    - at the open of ``t+2`` (one extra day of realistic delay).

Long-only, fully-cash-accounted, long-only weights sum to at most 1.0 (the
remainder earns 0%), and costs are deducted proportionally to traded turnover
using :func:`stratminer.backtest.costs.effective_one_way_rate`.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from typing import Literal

import numba
import numpy as np
import polars as pl

from ..types import (
    BacktestResult,
    CostProfileName,
    CostsConfig,
    FillMode,
    StrategySpec,
)
from .contract import (
    apply_rebalance_deadband,
    build_target_weights,
    compute_metrics,
    rebalance_signal_indices,
    validate_signals_df,
)
from .costs import effective_one_way_rate

__all__ = [
    "PanelMatrices",
    "prepare_panel_matrices",
    "build_signal_matrix",
    "run_vectorized_backtest",
]

#: Execution delay, in trading days, between a signal day and its fill day.
_FILL_SHIFT: dict[str, int] = {"next_open": 1, "next_close": 1, "t2_open": 2}

_DEFAULT_VOL = 0.02
_DEFAULT_SPREAD_BPS = 10.0
_DEFAULT_ADV_INR = 1.0e8
_EPS = 1e-12


# ---------------------------------------------------------------------------
# Panel matrices
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class PanelMatrices:
    """``(T, N)`` NumPy view of an equity panel, ready for repeated mining."""

    dates: np.ndarray  # datetime64[D], shape (T,)
    date_list: list[date]
    isins: list[str]
    symbols: list[str]
    adj_open: np.ndarray
    adj_close: np.ndarray
    open_raw: np.ndarray
    close_raw: np.ndarray
    ret_1d: np.ndarray
    tradable_mask: np.ndarray
    limit_lock_mask: np.ndarray
    vol_20d: np.ndarray
    spread_proxy_bps: np.ndarray
    adv_20d_inr: np.ndarray

    @property
    def shape(self) -> tuple[int, int]:
        return self.adj_close.shape

    @property
    def num_dates(self) -> int:
        return int(self.adj_close.shape[0])

    @property
    def num_isins(self) -> int:
        return int(self.adj_close.shape[1])


def _ensure_columns(panel: pl.DataFrame) -> pl.DataFrame:
    frame = panel

    # Sequential because later aliases reference earlier ones (`open` derives
    # from `adj_open`, which may itself derive from `adj_close`).
    if "symbol" not in frame.columns:
        frame = frame.with_columns(pl.col("isin").alias("symbol"))
    if "adj_open" not in frame.columns:
        frame = frame.with_columns(pl.col("adj_close").alias("adj_open"))
    if "open" not in frame.columns:
        frame = frame.with_columns(pl.col("adj_open").alias("open"))
    if "close" not in frame.columns:
        frame = frame.with_columns(pl.col("adj_close").alias("close"))

    additions: list[pl.Expr] = []
    if "tradable_mask" not in frame.columns:
        additions.append(pl.lit(True).alias("tradable_mask"))
    if "limit_lock_mask" not in frame.columns:
        additions.append(pl.lit(False).alias("limit_lock_mask"))
    if "vol_20d" not in frame.columns:
        additions.append(pl.lit(_DEFAULT_VOL).alias("vol_20d"))
    if "spread_proxy_bps" not in frame.columns:
        additions.append(pl.lit(_DEFAULT_SPREAD_BPS).alias("spread_proxy_bps"))
    if "adv_20d_inr" not in frame.columns:
        additions.append(pl.lit(_DEFAULT_ADV_INR).alias("adv_20d_inr"))
    if "ret_1d" not in frame.columns:
        additions.append(pl.lit(0.0).alias("ret_1d"))

    if additions:
        frame = frame.with_columns(additions)
    return frame


def prepare_panel_matrices(panel: pl.DataFrame) -> PanelMatrices:
    """Pivot a long panel into cached ``(T, N)`` matrices.

    Missing optional columns are filled with documented defaults (tradable,
    unlocked, 2% vol, 10 bps spread, ₹10 crore ADV) so synthetic test panels and
    partially built ETL outputs work without special-casing. Prices are
    forward/back-filled per ISIN; a name with no price at all stays flat at 1.0.
    """

    if not isinstance(panel, pl.DataFrame):
        raise TypeError(f"panel must be a polars DataFrame, got {type(panel)!r}")
    if panel.is_empty():
        raise ValueError("cannot prepare matrices from an empty panel")
    for required in ("trade_date", "isin", "adj_close"):
        if required not in panel.columns:
            raise ValueError(f"panel is missing required column {required!r}")

    frame = _ensure_columns(
        panel.unique(subset=["trade_date", "isin"], keep="first").with_columns(
            pl.col("trade_date").cast(pl.Date, strict=False),
            pl.col("isin").cast(pl.Utf8, strict=False),
        )
    )
    frame = frame.drop_nulls(subset=["trade_date", "isin"])

    date_series = frame.select(pl.col("trade_date").unique().sort()).to_series()
    dates = date_series.to_list()
    isins = frame.select(pl.col("isin").unique().sort()).to_series().to_list()
    if not dates or not isins:
        raise ValueError("panel has no usable (trade_date, isin) rows")

    column_exprs = [pl.col(name) for name in isins]

    def _pivot(name: str, *, fill: Literal["price", "value", "bool"]) -> pl.DataFrame:
        piv = (
            frame.select(["trade_date", "isin", name])
            .pivot(on="isin", index="trade_date", values=name)
            .sort("trade_date")
            .select([pl.col("trade_date"), *column_exprs])
        )
        body = piv.select(column_exprs)
        if fill == "bool":
            body = body.fill_null(False).cast(pl.Boolean)
        elif fill == "price":
            body = (
                body.cast(pl.Float64)
                .fill_null(strategy="forward")
                .fill_null(strategy="backward")
                .fill_null(1.0)
            )
        else:
            body = body.cast(pl.Float64).fill_null(0.0)
        return piv.select(pl.col("trade_date")).hstack(body)

    price_src = frame.with_columns(
        pl.when(pl.col("adj_close") > 0.0)
        .then(pl.col("adj_close"))
        .otherwise(None)
        .alias("adj_close"),
        pl.when(pl.col("adj_open") > 0.0)
        .then(pl.col("adj_open"))
        .otherwise(None)
        .alias("adj_open"),
    )

    frame = price_src

    adj_close_piv = _pivot("adj_close", fill="price")
    adj_open_piv = _pivot("adj_open", fill="price")
    open_raw_piv = _pivot("open", fill="price")
    close_raw_piv = _pivot("close", fill="price")
    ret_piv = _pivot("ret_1d", fill="value")
    tradable_piv = _pivot("tradable_mask", fill="bool")
    lock_piv = _pivot("limit_lock_mask", fill="bool")
    vol_piv = _pivot("vol_20d", fill="value")
    spread_piv = _pivot("spread_proxy_bps", fill="value")
    adv_piv = _pivot("adv_20d_inr", fill="value")

    adj_close = adj_close_piv.select(column_exprs).to_numpy()
    adj_open = adj_open_piv.select(column_exprs).to_numpy()

    # Prices must be strictly positive for downstream ratios.
    adj_close = np.where(adj_close > 0.0, adj_close, 1.0)
    adj_open = np.where(adj_open > 0.0, adj_open, 1.0)

    dates_array = np.array(dates, dtype="datetime64[D]")

    symbol_map = {
        row["isin"]: row["symbol"]
        for row in frame.group_by("isin").agg(pl.col("symbol").first()).iter_rows(named=True)
    }
    symbols = [str(symbol_map.get(isin, isin)) for isin in isins]

    ret_1d = ret_piv.select(column_exprs).to_numpy().astype(np.float64, copy=False)
    if not np.isfinite(ret_1d).all():
        ret_1d = np.nan_to_num(ret_1d, nan=0.0, posinf=0.0, neginf=0.0)

    vol = vol_piv.select(column_exprs).to_numpy()
    spread = spread_piv.select(column_exprs).to_numpy()
    adv = adv_piv.select(column_exprs).to_numpy()

    return PanelMatrices(
        dates=dates_array,
        date_list=[d if isinstance(d, date) else date.fromisoformat(str(d)) for d in dates],
        isins=[str(i) for i in isins],
        symbols=symbols,
        adj_open=adj_open.astype(np.float64, copy=False),
        adj_close=adj_close.astype(np.float64, copy=False),
        open_raw=open_raw_piv.select(column_exprs).to_numpy().astype(np.float64, copy=False),
        close_raw=close_raw_piv.select(column_exprs).to_numpy().astype(np.float64, copy=False),
        ret_1d=ret_1d,
        tradable_mask=tradable_piv.select(column_exprs).to_numpy().astype(bool, copy=False),
        limit_lock_mask=lock_piv.select(column_exprs).to_numpy().astype(bool, copy=False),
        vol_20d=np.where(np.isfinite(vol) & (vol > 0.0), vol, _DEFAULT_VOL),
        spread_proxy_bps=np.where(
            np.isfinite(spread) & (spread >= 0.0), spread, _DEFAULT_SPREAD_BPS
        ),
        adv_20d_inr=np.where(np.isfinite(adv) & (adv > 0.0), adv, _DEFAULT_ADV_INR),
    )


def build_signal_matrix(
    signals: pl.DataFrame,
    date_list: list[date],
    isins: list[str],
) -> np.ndarray:
    """Align a validated signal frame onto the ``(T, N)`` panel grid.

    Unobserved ``(date, isin)`` pairs become ``NaN`` ("no opinion"), which the
    portfolio builder treats as ineligible rather than as a zero score.
    """

    frame = validate_signals_df(signals)
    n_dates = len(date_list)
    n_isins = len(isins)
    matrix = np.full((n_dates, n_isins), np.nan, dtype=np.float64)
    if n_dates == 0 or n_isins == 0 or frame.is_empty():
        return matrix

    date_grid = pl.DataFrame({"trade_date": date_list}).with_row_index("_di")
    isin_grid = pl.DataFrame({"isin": isins}).with_row_index("_ni")

    joined = (
        frame.join(isin_grid, on="isin", how="inner")
        .join(date_grid, on="trade_date", how="inner")
        .select(["_di", "_ni", "signal"])
    )
    if joined.is_empty():
        return matrix

    rows = joined["_di"].to_numpy().astype(np.int64, copy=False)
    cols = joined["_ni"].to_numpy().astype(np.int64, copy=False)
    vals = joined["signal"].to_numpy().astype(np.float64, copy=False)
    matrix[rows, cols] = vals
    return matrix


# ---------------------------------------------------------------------------
# Numba core: daily accounting
# ---------------------------------------------------------------------------


@numba.njit(cache=False)
def _simulate_open(
    adj_open: np.ndarray,
    adj_close: np.ndarray,
    exec_days: np.ndarray,
    targets: np.ndarray,
    buy_rate: float,
    sell_rate: float,
    start_day: int,
) -> tuple[np.ndarray, float, float, float, int]:
    """Daily accounting when fills happen at the open of the execution day."""

    n_days, n_isins = adj_close.shape
    n_exec = exec_days.shape[0]

    returns = np.zeros(n_days)
    weights = np.zeros(n_isins)
    drifted = np.zeros(n_isins)
    overnight = np.zeros(n_isins)

    turnover_total = 0.0
    exposure_total = 0.0
    names_total = 0.0
    exposure_obs = 0
    ptr = 0
    first_day = start_day if start_day > 1 else 1
    while ptr < n_exec and exec_days[ptr] < first_day:
        ptr += 1

    for day in range(first_day, n_days):
        # Overnight leg: close[day-1] -> open[day] on yesterday's weights.
        for i in range(n_isins):
            overnight[i] = 0.0
            weight = weights[i]
            if weight != 0.0:
                prev_close = adj_close[day - 1, i]
                if prev_close > 0.0:
                    overnight[i] = adj_open[day, i] / prev_close - 1.0

        r_overnight = 0.0
        for i in range(n_isins):
            r_overnight += weights[i] * overnight[i]

        has_exec = False
        if ptr < n_exec:
            if exec_days[ptr] == day:
                has_exec = True

        if has_exec:
            denom = 1.0 + r_overnight
            if denom < _EPS:
                denom = _EPS
            for i in range(n_isins):
                drifted[i] = weights[i] * (1.0 + overnight[i]) / denom

            turnover_buy = 0.0
            turnover_sell = 0.0
            for i in range(n_isins):
                delta = targets[ptr, i] - drifted[i]
                if delta > 0.0:
                    turnover_buy += delta
                else:
                    turnover_sell -= delta
            cost_fraction = turnover_buy * buy_rate + turnover_sell * sell_rate

            # Intraday leg: open[day] -> close[day] on the new target weights.
            r_intraday = 0.0
            for i in range(n_isins):
                target = targets[ptr, i]
                if target != 0.0:
                    fill = adj_open[day, i]
                    if fill > 0.0:
                        r_intraday += target * (adj_close[day, i] / fill - 1.0)

            gross = (1.0 + r_overnight) * (1.0 - cost_fraction)
            returns[day] = gross * (1.0 + r_intraday) - 1.0

            denom_intraday = 1.0 + r_intraday
            if denom_intraday < _EPS:
                denom_intraday = _EPS

            exposure = 0.0
            for i in range(n_isins):
                intraday_growth = 1.0
                fill = adj_open[day, i]
                if fill > 0.0:
                    intraday_growth = adj_close[day, i] / fill
                weights[i] = targets[ptr, i] * intraday_growth / denom_intraday
                exposure += targets[ptr, i]

            turnover_total += 0.5 * (turnover_buy + turnover_sell)
            exposure_total += exposure
            for i in range(n_isins):
                if weights[i] > 1e-6:
                    names_total += 1.0
            exposure_obs += 1
            ptr += 1
        else:
            r_day = 0.0
            for i in range(n_isins):
                weight = weights[i]
                if weight != 0.0:
                    prev_close = adj_close[day - 1, i]
                    if prev_close > 0.0:
                        r_day += weight * (adj_close[day, i] / prev_close - 1.0)
            returns[day] = r_day

            denom = 1.0 + r_day
            if denom < _EPS:
                denom = _EPS
            exposure = 0.0
            for i in range(n_isins):
                growth = 1.0
                prev_close = adj_close[day - 1, i]
                if prev_close > 0.0:
                    growth = adj_close[day, i] / prev_close
                weights[i] = weights[i] * growth / denom
                exposure += weights[i]
                if weights[i] > 1e-6:
                    names_total += 1.0
            exposure_total += exposure
            exposure_obs += 1

    return returns, turnover_total, exposure_total, names_total, exposure_obs


@numba.njit(cache=False)
def _simulate_close(
    adj_close: np.ndarray,
    exec_days: np.ndarray,
    targets: np.ndarray,
    buy_rate: float,
    sell_rate: float,
    start_day: int,
) -> tuple[np.ndarray, float, float, float, int]:
    """Daily accounting when fills happen at the close of the execution day."""

    n_days, n_isins = adj_close.shape
    n_exec = exec_days.shape[0]

    returns = np.zeros(n_days)
    weights = np.zeros(n_isins)
    drifted = np.zeros(n_isins)

    turnover_total = 0.0
    exposure_total = 0.0
    names_total = 0.0
    exposure_obs = 0
    ptr = 0
    first_day = start_day if start_day > 1 else 1
    while ptr < n_exec and exec_days[ptr] < first_day:
        ptr += 1

    for day in range(first_day, n_days):
        r_day = 0.0
        for i in range(n_isins):
            weight = weights[i]
            if weight != 0.0:
                prev_close = adj_close[day - 1, i]
                if prev_close > 0.0:
                    r_day += weight * (adj_close[day, i] / prev_close - 1.0)

        denom = 1.0 + r_day
        if denom < _EPS:
            denom = _EPS
        for i in range(n_isins):
            growth = 1.0
            prev_close = adj_close[day - 1, i]
            if prev_close > 0.0:
                growth = adj_close[day, i] / prev_close
            drifted[i] = weights[i] * growth / denom

        has_exec = False
        if ptr < n_exec:
            if exec_days[ptr] == day:
                has_exec = True

        if has_exec:
            turnover_buy = 0.0
            turnover_sell = 0.0
            for i in range(n_isins):
                delta = targets[ptr, i] - drifted[i]
                if delta > 0.0:
                    turnover_buy += delta
                else:
                    turnover_sell -= delta
            cost_fraction = turnover_buy * buy_rate + turnover_sell * sell_rate
            returns[day] = (1.0 + r_day) * (1.0 - cost_fraction) - 1.0

            exposure = 0.0
            for i in range(n_isins):
                weights[i] = targets[ptr, i]
                exposure += weights[i]
                if weights[i] > 1e-6:
                    names_total += 1.0
            turnover_total += 0.5 * (turnover_buy + turnover_sell)
            exposure_total += exposure
            exposure_obs += 1
            ptr += 1
        else:
            returns[day] = r_day
            exposure = 0.0
            for i in range(n_isins):
                weights[i] = drifted[i]
                exposure += weights[i]
                if weights[i] > 1e-6:
                    names_total += 1.0
            exposure_total += exposure
            exposure_obs += 1

    return returns, turnover_total, exposure_total, names_total, exposure_obs


# ---------------------------------------------------------------------------
# Target planning
# ---------------------------------------------------------------------------


def _plan_targets(
    matrices: PanelMatrices,
    scores: np.ndarray,
    strategy: StrategySpec,
    shift: int,
    start_signal_index: int = 0,
) -> tuple[np.ndarray, np.ndarray]:
    """Pre-compute the target weight vector for every execution day.

    The plan tracks each name's entry index purely from *selection* (not from
    prices), which is exactly what Tier 2's ledger does, so both tiers apply the
    ``min_holding_days`` stickiness to the same holdings.

    ``start_signal_index`` discards every rebalance signal before the evaluation
    start. That lets a warmup panel generate signals while the portfolio itself
    starts from cash on ``eval_start_date``.
    """

    n_dates, n_isins = scores.shape
    current = np.zeros(n_isins)
    entry_index = np.full(n_isins, -1, dtype=np.int64)

    exec_days: list[int] = []
    targets: list[np.ndarray] = []

    for signal_idx in rebalance_signal_indices(matrices.date_list, strategy.rebalance_freq):
        if signal_idx < start_signal_index:
            continue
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

        exec_days.append(exec_idx)
        targets.append(target)

        for i in range(n_isins):
            if target[i] > 0.0 and current[i] <= 0.0:
                entry_index[i] = exec_idx
            elif target[i] <= 0.0:
                entry_index[i] = -1
        current = target

    if not exec_days:
        return (
            np.zeros(0, dtype=np.int64),
            np.zeros((0, n_isins), dtype=np.float64),
        )

    return (
        np.asarray(exec_days, dtype=np.int64),
        np.vstack(targets).astype(np.float64, copy=False),
    )


# ---------------------------------------------------------------------------
# Public entrypoint
# ---------------------------------------------------------------------------


def _resolve_trial_id(trial_id: str | None, strategy: StrategySpec) -> str:
    if trial_id:
        return str(trial_id)
    return f"t1-{strategy.name}-{uuid.uuid4().hex[:12]}"


def run_vectorized_backtest(
    panel_or_matrices: pl.DataFrame | PanelMatrices,
    signals: pl.DataFrame,
    strategy: StrategySpec,
    costs_config: CostsConfig,
    *,
    cost_profile: CostProfileName = "mining_light",
    fill_mode: FillMode = "next_open",
    initial_capital_inr: float = 1_000_000.0,
    trial_id: str | None = None,
    benchmark_returns: np.ndarray | None = None,
    eval_start_date: date | None = None,
) -> BacktestResult:
    """Run one Tier 1 vectorised backtest and return a full result contract.

    ``eval_start_date`` keeps the warmup panel available for signal history while
    forcing the portfolio to begin in cash on that date. If it is ``None`` or the
    first panel date already satisfies it, behaviour is unchanged.
    """

    if initial_capital_inr <= 0.0:
        raise ValueError("initial_capital_inr must be positive")
    if fill_mode not in _FILL_SHIFT:
        raise ValueError(f"unsupported fill_mode: {fill_mode!r}")

    matrices = (
        panel_or_matrices
        if isinstance(panel_or_matrices, PanelMatrices)
        else prepare_panel_matrices(panel_or_matrices)
    )
    n_dates = matrices.num_dates
    n_isins = matrices.num_isins
    if n_dates == 0 or n_isins == 0:
        raise ValueError("panel matrices are empty")

    eval_idx = 0
    if eval_start_date is not None:
        eval_idx = n_dates
        for index, when in enumerate(matrices.date_list):
            if when >= eval_start_date:
                eval_idx = index
                break
        if eval_idx >= n_dates:
            raise ValueError(
                f"eval_start_date {eval_start_date} is after the last panel date"
            )

    scores = build_signal_matrix(signals, matrices.date_list, matrices.isins)

    profile = costs_config.get_profile(cost_profile)
    schedule = costs_config.get_schedule(cost_profile)
    avg_ticket = max(initial_capital_inr / float(max(strategy.top_n, 1)), 1.0)
    buy_rate = effective_one_way_rate(
        "buy", profile, schedule, avg_ticket_inr=avg_ticket
    )
    sell_rate = effective_one_way_rate(
        "sell", profile, schedule, avg_ticket_inr=avg_ticket
    )

    exec_days, targets = _plan_targets(
        matrices,
        scores,
        strategy,
        _FILL_SHIFT[fill_mode],
        start_signal_index=eval_idx,
    )

    if fill_mode == "next_close":
        (
            full_returns,
            turnover_total,
            exposure_total,
            names_total,
            exposure_obs,
        ) = _simulate_close(
            matrices.adj_close,
            exec_days,
            targets,
            buy_rate,
            sell_rate,
            eval_idx,
        )
    else:
        (
            full_returns,
            turnover_total,
            exposure_total,
            names_total,
            exposure_obs,
        ) = _simulate_open(
            matrices.adj_open,
            matrices.adj_close,
            exec_days,
            targets,
            buy_rate,
            sell_rate,
            eval_idx,
        )

    dates = matrices.date_list[eval_idx:] if eval_idx > 0 else matrices.date_list
    returns = full_returns[eval_idx:] if eval_idx > 0 else full_returns
    n_eval_dates = len(dates)
    years = n_eval_dates / 252.0
    annual_turnover = (turnover_total / years) if years > 0.0 else 0.0
    if eval_idx > 0:
        n_periods = max(exposure_obs, 1)
    else:
        n_periods = max(n_dates - 1, 1)
    exposure = min(max(exposure_total / float(n_periods), 0.0), 1.0)
    avg_names_held = (
        float(names_total / float(exposure_obs)) if exposure_obs > 0 else 0.0
    )

    aligned_benchmark = benchmark_returns
    if eval_idx > 0 and benchmark_returns is not None:
        candidate_bench = np.asarray(benchmark_returns, dtype=np.float64).reshape(-1)
        if candidate_bench.size == n_dates:
            aligned_benchmark = candidate_bench[eval_idx:]

    metrics = compute_metrics(
        dates,
        returns.tolist(),
        trades=None,
        annual_turnover=annual_turnover,
        exposure=exposure,
        benchmark_returns=aligned_benchmark,
    )

    metadata: dict[str, object] = {
        "engine": "tier1_vectorized",
        "num_rebalances": int(exec_days.size),
        "num_dates": int(n_eval_dates),
        "num_isins": n_isins,
        "initial_capital_inr": float(initial_capital_inr),
        "buy_rate_bps": float(buy_rate * 10_000.0),
        "sell_rate_bps": float(sell_rate * 10_000.0),
        "total_turnover": float(turnover_total),
        "rebalance_freq": strategy.rebalance_freq,
        "top_n": strategy.top_n,
        "weighting": strategy.weighting,
        "rebalance_deadband": float(strategy.rebalance_deadband),
        "exposure": float(exposure),
        "avg_names_held": float(avg_names_held),
    }
    if eval_start_date is not None:
        metadata["eval_start_date"] = eval_start_date.isoformat()

    return BacktestResult(
        trial_id=_resolve_trial_id(trial_id, strategy),
        strategy=strategy,
        tier="tier1_vectorized",
        cost_profile=cost_profile,
        fill_mode=fill_mode,
        start_date=dates[0],
        end_date=dates[-1],
        metrics=metrics,
        daily_dates=list(dates),
        daily_returns=[float(value) for value in returns],
        trades=[],
        metadata=metadata,
    )
