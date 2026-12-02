"""Backtest contracts shared by both engine tiers.

This module owns the pieces that *must* be identical between the fast Tier 1
vectorised screener and the slow Tier 2 event-driven verifier:

* the signal-panel validator,
* the portfolio-construction rules (target weights, rebalance calendar),
* the performance-metric maths (one implementation, one convention).

Keeping them here is what makes the two tiers comparable: a 5 bps difference in
buy-and-hold CAGR means a real engine bug, not two subtly different formulas.

Conventions (documented because they are easy to get wrong)
-----------------------------------------------------------
``max_drawdown``
    A **non-positive** fraction: ``-0.18`` means the equity curve fell 18% from
    its running peak. A curve that never drops reports ``0.0`` (never ``-0.0``).
``max_dd_duration_days``
    The longest *calendar-day* stretch between a peak and the day the curve
    recovers that peak (or the last day of the sample when it never recovers).
    ``0`` when the curve never goes underwater.
``annual_turnover``
    One-way turnover: ``sum(0.5 * sum_i |w_new_i - w_old_i|) / years``.
``cagr`` / ``total_return``
    Geometric. ``years = n_days / periods_per_year``.
``profit_factor`` / ``payoff_ratio``
    Capped at :data:`RATIO_CAP` instead of ``inf`` when there are no losses so
    the value stays JSON- and SQLite-safe.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from datetime import date
from typing import Any

import numpy as np
import polars as pl

from ..types import PerformanceMetrics, RebalanceFreq, TradeRecord, Weighting

#: Sentinel used instead of ``inf`` for undefined-but-positive ratios.
RATIO_CAP: float = 1.0e6

SignalFn = Callable[[pl.DataFrame, dict[str, Any]], pl.DataFrame]

_SIGNAL_COLUMNS = ("trade_date", "isin", "signal")


# ---------------------------------------------------------------------------
# Signal validation
# ---------------------------------------------------------------------------


def validate_signals_df(signals: pl.DataFrame) -> pl.DataFrame:
    """Validate and normalise a raw signal panel.

    Returns a three-column frame (``trade_date``, ``isin``, ``signal``) with
    canonical dtypes. Raises ``ValueError`` on missing columns, duplicate
    ``(trade_date, isin)`` pairs or non-finite signals: silently swallowing an
    ``inf`` here would poison every downstream metric.

    ``null`` signals are allowed and mean "no opinion" (the name is not eligible
    for selection that day).
    """

    if not isinstance(signals, pl.DataFrame):
        raise TypeError(f"signals must be a polars DataFrame, got {type(signals)!r}")

    missing = [name for name in _SIGNAL_COLUMNS if name not in signals.columns]
    if missing:
        raise ValueError(f"signals frame is missing required columns: {missing}")

    frame = signals.select(list(_SIGNAL_COLUMNS)).with_columns(
        pl.col("trade_date").cast(pl.Date, strict=False),
        pl.col("isin").cast(pl.Utf8, strict=False),
        pl.col("signal").cast(pl.Float64, strict=False),
    )

    if frame.select(pl.col("trade_date").null_count()).item() > 0:
        raise ValueError("signals frame contains null trade_date values")
    if frame.select(pl.col("isin").null_count()).item() > 0:
        raise ValueError("signals frame contains null isin values")

    n_inf = frame.select(pl.col("signal").is_infinite().sum()).item()
    if n_inf:
        raise ValueError(f"signals frame contains {n_inf} non-finite signal values (+/-inf)")

    n_rows = frame.height
    n_unique = frame.select(pl.struct(_SIGNAL_COLUMNS).n_unique()).item()
    if n_rows != n_unique:
        raise ValueError(
            "signals frame contains duplicate (trade_date, isin) rows: "
            f"{n_rows} rows vs {n_unique} unique keys"
        )

    return frame.sort(["trade_date", "isin"])


# ---------------------------------------------------------------------------
# Portfolio construction
# ---------------------------------------------------------------------------


def rebalance_signal_indices(dates: Sequence[date], freq: RebalanceFreq) -> list[int]:
    """Indices into ``dates`` on which a new signal is generated at the close.

    * ``D``  - every trading day.
    * ``W``  - first trading day of each ISO week.
    * ``2W`` - first trading day of every second ISO week.
    * ``M``  - first trading day of each calendar month.
    """

    n = len(dates)
    if n == 0:
        return []
    if freq == "D":
        return list(range(n))

    if freq == "W":
        out: list[int] = []
        last: tuple[int, int] | None = None
        for idx, day in enumerate(dates):
            iso = day.isocalendar()
            key = (iso.year, iso.week)
            if key != last:
                out.append(idx)
                last = key
        return out

    if freq == "2W":
        weekly = rebalance_signal_indices(dates, "W")
        # Anchor the fortnight cadence to the first full week in the sample.
        return weekly[::2]

    if freq == "M":
        out = []
        last_month: tuple[int, int] | None = None
        for idx, day in enumerate(dates):
            key = (day.year, day.month)
            if key != last_month:
                out.append(idx)
                last_month = key
        return out

    raise ValueError(f"unsupported rebalance frequency: {freq!r}")


def build_target_weights(
    scores: np.ndarray,
    vols: np.ndarray,
    tradable: np.ndarray,
    current_weights: np.ndarray,
    holding_days: np.ndarray,
    *,
    top_n: int,
    weighting: Weighting,
    max_weight: float,
    min_holding_days: int,
    blocked: np.ndarray | None = None,
) -> np.ndarray:
    """Translate per-ISIN scores into long-only target portfolio weights.

    Selection rules (deterministic, so Tier 1 and Tier 2 agree exactly):

    1. Eligible names are tradable, have a finite score and are not blocked
       (circuit-locked). Non-tradable names can never be *bought*.
    2. Positions held for fewer than ``min_holding_days`` trading days are
       forced into the target (they are "sticky") and consume ``top_n`` slots.
    3. Remaining slots are filled by descending score. Ties break on ascending
       column index (stable sort), never on hash order.
    4. Weights come from ``weighting``, are clipped at ``max_weight`` and are
       **not** renormalised afterwards: leftover weight stays in cash. This
       keeps the sum <= 1 at all times and makes the cap a hard cap.
       ``weighting="direct"`` is the exception: the score itself is the target
       weight, so a portfolio can deliberately hold partial cash. Only a
       clipped sum above 1.0 is scaled back down proportionally.

    ``holding_days`` is measured in trading days since first entry; it is
    ignored for names with zero current weight.
    """

    n = int(scores.shape[0])
    target = np.zeros(n, dtype=np.float64)
    if n == 0 or top_n <= 0:
        return target

    scores = np.asarray(scores, dtype=np.float64)
    vols = np.asarray(vols, dtype=np.float64)
    current_weights = np.asarray(current_weights, dtype=np.float64)
    tradable = np.asarray(tradable, dtype=bool)
    if blocked is None:
        blocked_arr = np.zeros(n, dtype=bool)
    else:
        blocked_arr = np.asarray(blocked, dtype=bool)

    finite = np.isfinite(scores)
    buyable = tradable & finite & ~blocked_arr

    held = current_weights > 0.0
    hold_age = np.where(held, np.asarray(holding_days, dtype=np.float64), 0.0)
    forced = held & (hold_age < float(min_holding_days))

    forced_idx = np.flatnonzero(forced)
    candidates = np.flatnonzero(buyable & ~forced)
    if candidates.size > 0:
        order = np.argsort(-scores[candidates], kind="stable")
        candidates = candidates[order]

    slots = max(int(top_n) - int(forced_idx.size), 0)
    selected = np.concatenate([forced_idx, candidates[:slots]])
    if selected.size == 0:
        return target

    if weighting == "direct":
        # The score *is* the desired target weight. This enables exact portfolio
        # optimisation outputs (min-variance, risk parity, HRP), volatility-
        # targeted partial-cash books and single-name dynamic sizing.
        selected_scores = scores[selected]
        raw = np.maximum(
            np.where(np.isfinite(selected_scores), selected_scores, 0.0), 0.0
        )
        if forced_idx.size:
            # Sticky positions with a non-finite or non-positive score keep
            # their current exposure (capped) so min_holding_days still holds.
            is_forced = np.isin(selected, forced_idx)
            retain = is_forced & (
                ~np.isfinite(selected_scores) | (selected_scores <= 0.0)
            )
            if retain.any():
                raw[retain] = np.clip(
                    current_weights[selected[retain]], 0.0, float(max_weight)
                )
        weights = np.clip(raw, 0.0, float(max_weight))
        total = float(weights.sum())
        if math.isfinite(total) and total > 1.0:
            # Never scale *up*: a sum below 1.0 deliberately leaves cash.
            weights = weights / total
        target[selected] = weights
        return target

    if weighting == "signal":
        raw = np.maximum(scores[selected], 0.0)
        if not np.isfinite(raw).all() or raw.sum() <= 0.0:
            raw = np.ones(selected.size, dtype=np.float64)
    elif weighting == "inv_vol":
        raw = 1.0 / np.maximum(vols[selected], 1e-4)
    elif weighting == "equal":
        raw = np.ones(selected.size, dtype=np.float64)
    else:  # pragma: no cover - Weighting literal is enforced by pydantic
        raise ValueError(f"unsupported weighting: {weighting!r}")

    raw_sum = float(raw.sum())
    if raw_sum <= 0.0 or not math.isfinite(raw_sum):
        raw = np.ones(selected.size, dtype=np.float64)
        raw_sum = float(selected.size)

    weights = np.minimum(raw / raw_sum, float(max_weight))
    target[selected] = weights
    return target


def apply_rebalance_deadband(
    target: np.ndarray,
    current_weights: np.ndarray,
    deadband: float,
) -> np.ndarray:
    """Suppress micro rebalances while always executing entries and exits.

    On a rebalance date, a held name whose target weight is still positive but
    moves by less than ``deadband`` keeps its current weight. Full exits
    (``target <= 1e-9``) and new entries (``current <= 1e-9``) are never blocked.
    The resulting book is only renormalised when its sum exceeds 1.0.
    """

    if deadband <= 0.0:
        return target

    adjusted = np.array(target, dtype=np.float64, copy=True)
    n = min(adjusted.size, current_weights.size)
    for idx in range(n):
        current = float(current_weights[idx])
        wanted = float(adjusted[idx])
        if (
            current > 1e-9
            and wanted > 1e-9
            and abs(wanted - current) < float(deadband)
        ):
            adjusted[idx] = current

    total = float(adjusted.sum())
    if total > 1.0:
        adjusted /= total
    return adjusted


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------


def _cagr(total_return: float, n_days: int, periods_per_year: int) -> float:
    if n_days <= 0 or periods_per_year <= 0:
        return 0.0
    years = n_days / float(periods_per_year)
    if years <= 0.0:
        return 0.0
    if total_return <= -1.0:
        return -1.0
    return math.expm1(math.log1p(total_return) / years)


def _max_dd_duration_days(dates: Sequence[date], equity: np.ndarray) -> int:
    n = int(equity.size)
    if n < 2:
        return 0

    best = 0
    peak_value = float(equity[0])
    peak_idx = 0
    idx = 1
    while idx < n:
        value = float(equity[idx])
        if value >= peak_value:
            peak_value = value
            peak_idx = idx
            idx += 1
            continue

        # Underwater run: find the day the curve recovers the peak.
        probe = idx
        while probe < n and float(equity[probe]) < peak_value:
            probe += 1
        end_idx = probe if probe < n else n - 1
        best = max(best, (dates[end_idx] - dates[peak_idx]).days)
        if probe >= n:
            break
        peak_value = float(equity[probe])
        peak_idx = probe
        idx = probe + 1

    return int(best)


def compute_metrics(
    daily_dates: Sequence[date],
    daily_returns: Sequence[float],
    *,
    trades: Sequence[TradeRecord] | None = None,
    annual_turnover: float = 0.0,
    exposure: float = 1.0,
    benchmark_returns: np.ndarray | Sequence[float] | None = None,
    periods_per_year: int = 252,
) -> PerformanceMetrics:
    """Compute the full :class:`PerformanceMetrics` contract.

    Every branch is numerically guarded: zero volatility, a flat equity curve,
    a total loss or an empty trade ledger all produce finite floats (never
    ``NaN``/``inf``) so the result can be persisted and compared safely.
    """

    dates = list(daily_dates)
    returns = np.asarray(list(daily_returns), dtype=np.float64).reshape(-1)
    if dates and len(dates) != returns.size:
        raise ValueError(
            f"daily_dates and daily_returns length mismatch: {len(dates)} vs {returns.size}"
        )

    # Defensive: a NaN produced by a degenerate price must not propagate.
    returns = np.where(np.isfinite(returns), returns, 0.0)
    n_days = int(returns.size)

    if n_days > 0:
        growth = np.cumprod(1.0 + returns)
        total_return = float(growth[-1] - 1.0)
    else:
        growth = np.ones(0, dtype=np.float64)
        total_return = 0.0

    cagr = _cagr(total_return, n_days, periods_per_year)

    if n_days >= 2:
        mean_ret = float(returns.mean())
        std_ret = float(returns.std(ddof=1))
    else:
        mean_ret = float(returns.mean()) if n_days == 1 else 0.0
        std_ret = 0.0

    ann_vol = std_ret * math.sqrt(periods_per_year) if std_ret > 0.0 else 0.0
    sharpe = (mean_ret * periods_per_year / ann_vol) if ann_vol > 0.0 else 0.0

    downside = np.minimum(returns, 0.0)
    downside_dev = float(np.sqrt(np.mean(downside**2))) if n_days > 0 else 0.0
    if downside_dev > 0.0:
        sortino = mean_ret * periods_per_year / (downside_dev * math.sqrt(periods_per_year))
    elif mean_ret > 0.0:
        sortino = RATIO_CAP
    else:
        sortino = 0.0

    if n_days > 0:
        running_max = np.maximum.accumulate(growth)
        drawdown = growth / running_max - 1.0
        max_drawdown = min(float(drawdown.min()), 0.0)
        max_dd_duration = _max_dd_duration_days(dates, growth)
    else:
        max_drawdown = 0.0
        max_dd_duration = 0

    if max_drawdown < 0.0:
        calmar = cagr / abs(max_drawdown)
    elif cagr > 0.0:
        calmar = RATIO_CAP
    else:
        calmar = 0.0

    trade_list = list(trades) if trades is not None else []
    num_trades = len(trade_list)

    wins = [t.net_pnl for t in trade_list if t.net_pnl > 0.0]
    losses = [t.net_pnl for t in trade_list if t.net_pnl < 0.0]
    win_rate = (len(wins) / num_trades) if num_trades else 0.0

    gross_profit = float(sum(wins))
    gross_loss = float(-sum(losses))
    if gross_loss > 0.0:
        profit_factor = gross_profit / gross_loss
        payoff_ratio = (gross_profit / len(wins)) / (gross_loss / len(losses)) if wins else 0.0
    else:
        profit_factor = RATIO_CAP if gross_profit > 0.0 else 0.0
        payoff_ratio = RATIO_CAP if wins else 0.0

    avg_holding_days = (
        float(np.mean([t.holding_days for t in trade_list])) if num_trades else 0.0
    )

    benchmark_cagr: float | None = None
    excess_cagr: float | None = None
    beta: float | None = None
    alpha: float | None = None

    if benchmark_returns is not None:
        bench = np.asarray(benchmark_returns, dtype=np.float64).reshape(-1)
        if bench.size != n_days:
            raise ValueError(
                f"benchmark_returns length {bench.size} does not match {n_days} daily returns"
            )
        bench = np.where(np.isfinite(bench), bench, 0.0)
        if n_days > 0:
            bench_growth = float(np.cumprod(1.0 + bench)[-1] - 1.0)
        else:
            bench_growth = 0.0
        benchmark_cagr = _cagr(bench_growth, n_days, periods_per_year)
        excess_cagr = cagr - benchmark_cagr

        if n_days >= 2:
            bench_mean = float(bench.mean())
            bench_var = float(bench.var(ddof=1))
            if bench_var > 0.0:
                cov = float(np.cov(returns, bench, ddof=1)[0, 1])
                beta = cov / bench_var
            else:
                beta = 0.0
            alpha = (mean_ret - beta * bench_mean) * periods_per_year
        else:
            beta = 0.0
            alpha = 0.0

    return PerformanceMetrics(
        cagr=float(cagr),
        ann_vol=float(ann_vol),
        sharpe=float(sharpe),
        sortino=float(sortino),
        calmar=float(calmar),
        max_drawdown=float(max_drawdown),
        max_dd_duration_days=int(max_dd_duration),
        annual_turnover=float(annual_turnover),
        avg_holding_days=float(avg_holding_days),
        win_rate=float(win_rate),
        profit_factor=float(profit_factor),
        payoff_ratio=float(payoff_ratio),
        exposure=float(exposure),
        num_trades=int(num_trades),
        total_return=float(total_return),
        benchmark_cagr=None if benchmark_cagr is None else float(benchmark_cagr),
        excess_cagr=None if excess_cagr is None else float(excess_cagr),
        beta=None if beta is None else float(beta),
        alpha=None if alpha is None else float(alpha),
    )


__all__ = [
    "RATIO_CAP",
    "SignalFn",
    "validate_signals_df",
    "rebalance_signal_indices",
    "build_target_weights",
    "apply_rebalance_deadband",
    "compute_metrics",
]
