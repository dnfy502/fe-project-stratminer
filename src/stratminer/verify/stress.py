"""Tier 2 adversarial verification suite.

Wave 2B can produce a strategy that looks excellent. This module tries hard to
destroy that result before it reaches the registry:

* causality perturbation -- corrupt the future, past signals must not move;
* top-trade trimming -- the edge must survive deleting its luckiest trades;
* execution delay -- edge must survive a slower fill assumption;
* cost sensitivity -- edge must survive realistic and stress costs;
* parameter stability -- neighbouring parameters must not collapse;
* regime breakdown -- performance across years and bull/sideways markets.

The suite is decoupled from the backtest package: callers inject a
``run_backtest_fn`` with the signature
``(panel, strategy, cost_profile, fill_mode) -> BacktestResult``.
"""

from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Sequence
from datetime import date
from typing import Any

import numpy as np
import polars as pl

from ..stats import (
    cscv_pbo,
    deduplicate_trial_matrix,
    deflated_sharpe_ratio,
    onc_effective_trials,
)
from ..types import (
    BacktestResult,
    CostProfileName,
    ExperimentConfig,
    FillMode,
    GateCheckResult,
    PerformanceMetrics,
    StrategySpec,
    TradeRecord,
    VerificationReport,
)

# Market columns that may legitimately drive a signal. When probing causality
# only these are corrupted; identity/calendar/mask columns are left untouched.
MARKET_COLUMNS: tuple[str, ...] = (
    "open",
    "high",
    "low",
    "close",
    "prev_close",
    "adj_open",
    "adj_high",
    "adj_low",
    "adj_close",
    "volume",
    "turnover_lacs",
    "deliv_qty",
    "deliv_per",
    "ret_1d",
    "adv_20d_inr",
    "vol_20d",
    "spread_proxy_bps",
)

TRADING_DAYS = 252


# ---------------------------------------------------------------------------
# Small numeric helpers
# ---------------------------------------------------------------------------


def _finite_array(values: Sequence[float] | np.ndarray) -> np.ndarray:
    arr = np.asarray(list(values), dtype=float).ravel()
    return arr[np.isfinite(arr)]


def _max_drawdown(equity: np.ndarray) -> float:
    if equity.size == 0:
        return 0.0
    peak = np.maximum.accumulate(equity)
    safe_peak = np.where(peak <= 0.0, np.nan, peak)
    drawdown = (equity - peak) / safe_peak
    drawdown = drawdown[np.isfinite(drawdown)]
    if drawdown.size == 0:
        return 0.0
    return float(min(drawdown.min(), 0.0))


def _period_stats(returns: Sequence[float] | np.ndarray) -> dict[str, float]:
    """CAGR / Sharpe / max-drawdown summary for a block of daily returns."""
    arr = _finite_array(returns)
    n_days = int(arr.size)
    if n_days == 0:
        return {
            "cagr": 0.0,
            "sharpe": 0.0,
            "max_drawdown": 0.0,
            "total_return": 0.0,
            "n_days": 0.0,
        }
    growth = float(np.prod(1.0 + arr))
    total_return = growth - 1.0
    if growth > 0.0:
        cagr = float(growth ** (TRADING_DAYS / n_days) - 1.0)
    else:
        cagr = -1.0
    std = float(np.std(arr, ddof=1)) if n_days > 1 else 0.0
    sharpe = float(np.mean(arr) / std * math.sqrt(TRADING_DAYS)) if std > 1e-12 else 0.0
    equity = np.cumprod(1.0 + arr)
    return {
        "cagr": cagr,
        "sharpe": sharpe,
        "max_drawdown": _max_drawdown(equity),
        "total_return": total_return,
        "n_days": float(n_days),
    }


def _metrics_from_returns(
    returns: Sequence[float] | np.ndarray,
    *,
    start_date: date,
    end_date: date,
    num_trades: int = 0,
    benchmark_cagr: float | None = None,
) -> PerformanceMetrics:
    """Build a full ``PerformanceMetrics`` from a daily return series."""
    arr = _finite_array(returns)
    stats = _period_stats(arr)
    n_days = int(arr.size)
    if n_days > 1:
        ann_vol = float(np.std(arr, ddof=1) * math.sqrt(TRADING_DAYS))
    else:
        ann_vol = 0.0
    downside = arr[arr < 0.0]
    if downside.size > 1 and float(np.std(downside, ddof=1)) > 1e-12:
        sortino = float(
            np.mean(arr) / np.std(downside, ddof=1) * math.sqrt(TRADING_DAYS)
        )
    else:
        sortino = 99.0 if float(np.mean(arr)) > 0.0 else 0.0
    max_dd = stats["max_drawdown"]
    calmar = (
        stats["cagr"] / abs(max_dd)
        if max_dd < -1e-12
        else (99.0 if stats["cagr"] > 0 else 0.0)
    )
    wins = int(np.sum(arr > 0))
    losses = arr[arr < 0]
    gains = float(np.sum(arr[arr > 0]))
    gross_loss = float(-np.sum(losses))
    profit_factor = gains / gross_loss if gross_loss > 1e-12 else (99.0 if gains > 0 else 0.0)
    avg_win = float(np.mean(arr[arr > 0])) if wins else 0.0
    avg_loss = abs(float(np.mean(losses))) if losses.size else 0.0
    payoff = avg_win / avg_loss if avg_loss > 1e-12 else (99.0 if avg_win > 0 else 0.0)
    win_rate = wins / n_days if n_days else 0.0
    years = max((end_date - start_date).days / 365.25, 1.0 / TRADING_DAYS)
    annual_turnover = 0.0
    benchmark = benchmark_cagr
    excess = stats["cagr"] - benchmark if benchmark is not None else None

    return PerformanceMetrics(
        cagr=float(stats["cagr"]),
        ann_vol=float(ann_vol),
        sharpe=float(stats["sharpe"]),
        sortino=float(sortino),
        calmar=float(calmar),
        max_drawdown=float(max_dd),
        max_dd_duration_days=0,
        annual_turnover=float(annual_turnover),
        avg_holding_days=float(1.0 if num_trades else 0.0),
        win_rate=float(win_rate),
        profit_factor=float(profit_factor),
        payoff_ratio=float(payoff),
        exposure=float(min(1.0, n_days / max(years * TRADING_DAYS, 1.0))),
        num_trades=int(num_trades),
        total_return=float(stats["total_return"]),
        benchmark_cagr=benchmark,
        excess_cagr=excess,
        beta=None,
        alpha=None,
    )


def _metrics_from_trades(
    trades: Sequence[TradeRecord],
    initial_capital_inr: float,
    start_date: date,
    end_date: date,
) -> PerformanceMetrics:
    """Trade-level equity progression -> annualized metrics.

    Each trade's net PnL is expressed as a return on the equity available just
    before it exited; the resulting series is annualized using the average
    holding period so a 2-day trade strategy and a 60-day trade strategy are
    not compared on the same clock.
    """
    ordered = sorted(trades, key=lambda t: (t.exit_date, t.entry_date))
    if not ordered:
        return _metrics_from_returns(
            [], start_date=start_date, end_date=end_date, num_trades=0
        )

    equity = float(initial_capital_inr)
    trade_returns: list[float] = []
    equity_curve: list[float] = [equity]
    exit_dates: list[date] = []
    for trade in ordered:
        base = equity if equity > 0.0 else max(float(initial_capital_inr), 1e-9)
        trade_returns.append(float(trade.net_pnl) / base)
        equity += float(trade.net_pnl)
        equity_curve.append(equity)
        exit_dates.append(trade.exit_date)

    rets = np.asarray(trade_returns, dtype=float)
    avg_holding = float(np.mean([t.holding_days for t in ordered]))
    periods_per_year = TRADING_DAYS / avg_holding if avg_holding > 0 else TRADING_DAYS
    std = float(np.std(rets, ddof=1)) if rets.size > 1 else 0.0
    mean_ret = float(np.mean(rets))
    if std > 1e-12:
        sharpe = mean_ret / std * math.sqrt(periods_per_year)
    elif mean_ret > 0.0:
        sharpe = 99.0
    elif mean_ret < 0.0:
        sharpe = -99.0
    else:
        sharpe = 0.0
    ann_vol = float(std * math.sqrt(periods_per_year))

    total_return = equity / float(initial_capital_inr) - 1.0
    years = max((end_date - start_date).days / 365.25, 1.0 / TRADING_DAYS)
    cagr = (equity / float(initial_capital_inr)) ** (1.0 / years) - 1.0 if equity > 0 else -1.0

    curve = np.asarray(equity_curve, dtype=float)
    max_dd = _max_drawdown(curve)
    dd_duration = 0
    peak_value = curve[0]
    peak_date = start_date
    for value, when in zip(curve[1:], exit_dates, strict=False):
        if value >= peak_value:
            peak_value = value
            peak_date = when
        else:
            dd_duration = max(dd_duration, (when - peak_date).days)

    wins = rets[rets > 0]
    losses = rets[rets < 0]
    gains = float(wins.sum())
    gross_loss = float(-losses.sum())
    profit_factor = gains / gross_loss if gross_loss > 1e-12 else (99.0 if gains > 0 else 0.0)
    avg_win = float(wins.mean()) if wins.size else 0.0
    avg_loss = float(-losses.mean()) if losses.size else 0.0
    payoff = avg_win / avg_loss if avg_loss > 1e-12 else (99.0 if avg_win > 0 else 0.0)
    downside = rets[rets < 0]
    if downside.size > 1 and float(np.std(downside, ddof=1)) > 1e-12:
        sortino = float(np.mean(rets) / np.std(downside, ddof=1) * math.sqrt(periods_per_year))
    else:
        sortino = 99.0 if float(np.mean(rets)) > 0 else 0.0
    calmar = cagr / abs(max_dd) if max_dd < -1e-12 else (99.0 if cagr > 0 else 0.0)
    holding_total = float(sum(t.holding_days for t in ordered))
    period_days = max(float((end_date - start_date).days + 1), 1.0)
    exposure = min(1.0, holding_total / period_days)

    return PerformanceMetrics(
        cagr=float(cagr),
        ann_vol=float(ann_vol),
        sharpe=float(sharpe),
        sortino=float(sortino),
        calmar=float(calmar),
        max_drawdown=float(max_dd),
        max_dd_duration_days=int(max(dd_duration, 0)),
        annual_turnover=0.0,
        avg_holding_days=float(avg_holding),
        win_rate=float(wins.size / rets.size),
        profit_factor=float(profit_factor),
        payoff_ratio=float(payoff),
        exposure=float(exposure),
        num_trades=int(rets.size),
        total_return=float(total_return),
    )


# ---------------------------------------------------------------------------
# Causality perturbation
# ---------------------------------------------------------------------------


def _pick_cutoff_dates(panel: pl.DataFrame, fractions: Sequence[float]) -> list[date]:
    dates = sorted(panel["trade_date"].unique().to_list())
    if not dates:
        return []
    cutoffs: list[date] = []
    for fraction in fractions:
        idx = int(round((len(dates) - 1) * float(fraction)))
        idx = min(max(idx, 0), len(dates) - 1)
        cutoffs.append(dates[idx])
    return cutoffs


def _corrupt_future(
    panel: pl.DataFrame, cutoff: date, rng: np.random.Generator
) -> pl.DataFrame:
    corrupted = panel.clone()
    if "trade_date" not in corrupted.columns:
        raise ValueError("panel must contain a 'trade_date' column")
    future = (panel["trade_date"] > cutoff).to_numpy()
    numeric_market = [
        col
        for col in MARKET_COLUMNS
        if col in panel.columns and panel.schema[col].is_numeric()
    ]
    for col in numeric_market:
        values = panel[col].to_numpy().astype(float)
        if future.any():
            n_future = int(future.sum())
            factors = rng.uniform(0.1, 10.0, size=n_future)
            scale = np.maximum(np.abs(values[future]), 1.0)
            noise = rng.normal(0.0, 0.05, size=n_future) * scale
            mutated = values.copy()
            mutated[future] = values[future] * factors + noise
            values = mutated
        corrupted = corrupted.with_columns(pl.Series(name=col, values=values))
    return corrupted


def _compare_prefix(
    original: pl.DataFrame,
    corrupted: pl.DataFrame,
    cutoff: date,
    atol: float,
) -> tuple[bool, float, date | None, str]:
    left = original.filter(pl.col("trade_date") <= cutoff)
    right = corrupted.filter(pl.col("trade_date") <= cutoff)

    if left.columns != right.columns:
        return False, float("inf"), None, "output columns changed under future perturbation"
    if left.height != right.height:
        return False, float("inf"), None, "output row count changed under future perturbation"

    sort_cols = [c for c in ("trade_date", "isin", "symbol") if c in left.columns]
    if sort_cols:
        left = left.sort(sort_cols)
        right = right.sort(sort_cols)

    key_cols = [c for c in ("trade_date", "isin") if c in left.columns]
    if len(key_cols) == 2 and not left[key_cols].equals(right[key_cols]):
        return False, float("inf"), None, "row keys differ under future perturbation"

    numeric_cols = [
        col
        for col in left.columns
        if col != "trade_date" and left.schema[col].is_numeric()
    ]
    for col in left.columns:
        if not left[col].is_null().equals(right[col].is_null()):
            failing = left.filter(
                left[col].is_null() != right[col].is_null()
            )["trade_date"]
            first = failing[0] if failing.len() else None
            return False, float("inf"), first, f"null mask changed for {col!r}"

    if not numeric_cols:
        return True, 0.0, None, "no numeric signal columns to compare"

    bad_expr = pl.lit(False)
    max_diff = 0.0
    for col in numeric_cols:
        diff = (
            (left[col].cast(pl.Float64) - right[col].cast(pl.Float64))
            .abs()
            .fill_null(0.0)
            .fill_nan(0.0)
        )
        col_max = diff.max()
        if col_max is not None:
            max_diff = max(max_diff, float(col_max))
        bad_expr = bad_expr | (diff > atol)

    flags = left.select(bad_expr.alias("__causality_bad"))["__causality_bad"].to_numpy()
    if bool(np.asarray(flags, dtype=bool).any()):
        failing_dates = left.filter(
            pl.Series("__causality_bad", np.asarray(flags, dtype=bool))
        )["trade_date"]
        first_failing = failing_dates[0] if failing_dates.len() else None
        return (
            False,
            max_diff,
            first_failing,
            f"future data leaked into the past: max |diff| = {max_diff:.3e}",
        )
    return True, max_diff, None, "past signals invariant to future corruption"


def causality_perturbation_test(
    signal_fn: Callable[[pl.DataFrame, dict[str, Any]], pl.DataFrame],
    panel: pl.DataFrame,
    params: dict[str, Any],
    *,
    cutoff_fractions: tuple[float, ...] = (0.4, 0.7),
    atol: float = 1e-12,
    seed: int = 42,
) -> GateCheckResult:
    """Assert that corrupting post-cutoff data cannot change pre-cutoff signals."""
    original = signal_fn(panel, params)
    if "trade_date" not in original.columns:
        return GateCheckResult(
            name="causality_perturbation",
            passed=False,
            status="FAIL",
            summary="signal output has no trade_date column",
            details={},
        )

    rng = np.random.default_rng(seed)
    cutoffs = _pick_cutoff_dates(panel, cutoff_fractions)
    details: dict[str, Any] = {"cutoffs": [str(c) for c in cutoffs], "max_abs_diff": 0.0}

    for cutoff in cutoffs:
        corrupted_panel = _corrupt_future(panel, cutoff, rng)
        perturbed = signal_fn(corrupted_panel, params)
        passed, max_diff, first_failing, message = _compare_prefix(
            original, perturbed, cutoff, atol
        )
        details[f"max_abs_diff@{cutoff.isoformat()}"] = float(max_diff)
        details["max_abs_diff"] = max(float(details["max_abs_diff"]), float(max_diff))
        if not passed:
            details["first_failing_date"] = (
                str(first_failing) if first_failing is not None else None
            )
            details["failing_cutoff"] = str(cutoff)
            return GateCheckResult(
                name="causality_perturbation",
                passed=False,
                status="FAIL",
                summary=f"causality violated at cutoff {cutoff}: {message}",
                details=details,
            )

    return GateCheckResult(
        name="causality_perturbation",
        passed=True,
        status="PASS",
        summary="pre-cutoff signals are invariant to future data corruption",
        details=details,
    )


# ---------------------------------------------------------------------------
# Top-trade trimming
# ---------------------------------------------------------------------------


def trim_top_trades_test(
    trades: list[TradeRecord],
    initial_capital_inr: float,
    start_date: date,
    end_date: date,
    *,
    trim_pct: float = 0.05,
    min_trimmed_sharpe: float = 0.5,
    daily_dates: Sequence[date] | None = None,
    daily_returns: Sequence[float] | None = None,
) -> tuple[PerformanceMetrics, GateCheckResult]:
    """Remove the luckiest ``trim_pct`` of trades and re-evaluate the edge.

    When a portfolio daily return series is supplied, the gate removes each
    trimmed trade's *portfolio contribution* from the days it was open. That
    preserves diversification: a 40-name book is no longer penalised as if it
    held one position at a time. Without a daily series we fall back to the
    legacy trade-list equity progression.
    """
    n_trades = len(trades)
    daily_ok = (
        daily_dates is not None
        and daily_returns is not None
        and len(daily_dates) > 0
        and len(daily_dates) == len(daily_returns)
    )

    if n_trades == 0:
        if daily_ok:
            metrics = _metrics_from_returns(
                list(daily_returns) if daily_returns is not None else (),
                start_date=start_date,
                end_date=end_date,
                num_trades=0,
            )
            metrics = metrics.model_copy(update={"avg_holding_days": 0.0})
            method = "portfolio_daily_pnl"
        else:
            metrics = _metrics_from_trades(
                [], initial_capital_inr, start_date, end_date
            )
            method = "trade_list_fallback"
        return metrics, GateCheckResult(
            name="trim_top_trades",
            passed=False,
            status="FAIL",
            summary="no trades to verify",
            details={
                "method": method,
                "trim_pct": float(trim_pct),
                "n_trades": 0,
                "n_trimmed": 0,
                "removed_trades": 0,
                "removed_pnl_inr": 0.0,
                "trimmed_sharpe": float(metrics.sharpe),
                "trimmed_cagr": float(metrics.cagr),
                "min_trimmed_sharpe": float(min_trimmed_sharpe),
            },
        )

    k = max(1, int(math.ceil(n_trades * float(trim_pct))))
    ranked = sorted(trades, key=lambda t: t.net_pnl, reverse=True)
    trimmed = ranked[k:]
    removed = ranked[:k]
    removed_pnl = float(sum(t.net_pnl for t in removed))
    total_pnl = float(sum(t.net_pnl for t in trades))

    if daily_ok:
        date_grid = sorted(daily_dates if daily_dates is not None else ())
        base_rets = np.asarray(
            list(daily_returns) if daily_returns is not None else (),
            dtype=float,
        )
        n_days = len(date_grid)
        equity_prev = np.empty(n_days, dtype=float)
        equity_prev[0] = float(initial_capital_inr)
        for index in range(1, n_days):
            equity_prev[index] = max(
                equity_prev[index - 1] * (1.0 + float(base_rets[index - 1])),
                1e-9,
            )

        removed_daily_pnl = np.zeros(n_days, dtype=float)
        for trade in removed:
            # Removing a losing trade must never inflate returns: only positive
            # PnL is subtracted from the portfolio's daily returns.
            pnl = max(float(trade.net_pnl), 0.0)
            if pnl == 0.0:
                continue
            lo = bisect_left(date_grid, trade.entry_date)
            hi = bisect_right(date_grid, trade.exit_date)
            if hi <= lo:
                idx = min(
                    max(bisect_left(date_grid, trade.exit_date), 0),
                    n_days - 1,
                )
                lo, hi = idx, idx + 1
            removed_daily_pnl[lo:hi] += pnl / float(hi - lo)

        trimmed_daily_returns = np.clip(
            base_rets - removed_daily_pnl / np.maximum(equity_prev, 1e-9),
            -0.999,
            None,
        )
        metrics = _metrics_from_returns(
            trimmed_daily_returns,
            start_date=start_date,
            end_date=end_date,
            num_trades=len(trimmed),
        )
        avg_holding = (
            float(np.mean([t.holding_days for t in trimmed])) if trimmed else 0.0
        )
        metrics = metrics.model_copy(update={"avg_holding_days": avg_holding})
        method = "portfolio_daily_pnl"
    else:
        metrics = _metrics_from_trades(trimmed, initial_capital_inr, start_date, end_date)
        method = "trade_list_fallback"

    passed = (
        metrics.num_trades > 0
        and metrics.sharpe >= float(min_trimmed_sharpe)
        and metrics.total_return > 0.0
    )
    details = {
        "method": method,
        "trim_pct": float(trim_pct),
        "n_trades": int(n_trades),
        "n_trimmed": int(k),
        "removed_trades": int(k),
        "removed_pnl_inr": removed_pnl,
        "removed_net_pnl": removed_pnl,
        "removed_pnl_share": (removed_pnl / total_pnl) if total_pnl > 0.0 else None,
        "trimmed_sharpe": float(metrics.sharpe),
        "trimmed_cagr": float(metrics.cagr),
        "trimmed_total_return": float(metrics.total_return),
        "min_trimmed_sharpe": float(min_trimmed_sharpe),
    }
    summary = (
        f"edge survives removing top {k}/{n_trades} trades "
        f"(sharpe {metrics.sharpe:.2f})"
        if passed
        else f"edge collapses without top {k}/{n_trades} trades "
        f"(sharpe {metrics.sharpe:.2f})"
    )
    return metrics, GateCheckResult(
        name="trim_top_trades",
        passed=passed,
        status="PASS" if passed else "FAIL",
        summary=summary,
        details=details,
    )


# ---------------------------------------------------------------------------
# Execution delay / cost sensitivity / parameter stability
# ---------------------------------------------------------------------------


def _coerce_metrics(result: Any) -> PerformanceMetrics:
    if isinstance(result, PerformanceMetrics):
        return result
    if isinstance(result, BacktestResult):
        return result.metrics
    if isinstance(result, dict):
        return PerformanceMetrics.model_validate(result)
    metrics = getattr(result, "metrics", None)
    if isinstance(metrics, PerformanceMetrics):
        return metrics
    raise TypeError(f"cannot extract PerformanceMetrics from {type(result)!r}")


def execution_delay_test(
    run_backtest_fn: Callable[..., Any],
    panel: pl.DataFrame,
    strategy: StrategySpec,
    *,
    cost_profile: CostProfileName = "base",
) -> tuple[dict[str, PerformanceMetrics], GateCheckResult]:
    """Compare next-open, next-close and T+2-open execution timings."""
    delays: tuple[FillMode, ...] = ("next_open", "next_close", "t2_open")
    metrics = {
        fill_mode: _coerce_metrics(run_backtest_fn(panel, strategy, cost_profile, fill_mode))
        for fill_mode in delays
    }

    baseline = metrics["next_open"].sharpe
    delayed = metrics["t2_open"].sharpe
    if baseline > 0.0:
        ratio = delayed / baseline
    else:
        ratio = 1.0 if delayed >= 0.0 else 0.0

    if baseline <= 0.0:
        passed, status = False, "FAIL"
        summary = f"baseline next_open sharpe is non-positive ({baseline:.2f})"
    elif delayed <= 0.0:
        passed, status = False, "FAIL"
        summary = f"T+2 execution wipes out the edge (sharpe {delayed:.2f})"
    elif ratio < 0.3:
        passed, status = False, "FAIL"
        summary = f"T+2 execution destroys {1.0 - ratio:.0%} of the edge"
    elif ratio < 0.7:
        passed, status = True, "WARN"
        summary = f"T+2 execution keeps only {ratio:.0%} of next_open sharpe"
    else:
        passed, status = True, "PASS"
        summary = f"edge survives T+2 execution ({ratio:.0%} of next_open sharpe)"

    details = {
        name: {"sharpe": float(m.sharpe), "cagr": float(m.cagr)}
        for name, m in metrics.items()
    }
    details["t2_vs_next_open_ratio"] = float(ratio)
    return metrics, GateCheckResult(
        name="execution_delay",
        passed=passed,
        status=status,
        summary=summary,
        details=details,
    )


def cost_sensitivity_table(
    run_backtest_fn: Callable[..., Any],
    panel: pl.DataFrame,
    strategy: StrategySpec,
    *,
    profiles: Sequence[CostProfileName] = ("gross", "statutory", "base", "stress"),
    fill_mode: FillMode = "next_open",
) -> dict[str, PerformanceMetrics]:
    """Evaluate the strategy under several cost regimes."""
    table: dict[str, PerformanceMetrics] = {}
    for profile in profiles:
        table[str(profile)] = _coerce_metrics(
            run_backtest_fn(panel, strategy, profile, fill_mode)
        )
    return table


def parameter_stability_test(
    run_backtest_fn: Callable[..., Any],
    panel: pl.DataFrame,
    strategy: StrategySpec,
    param_neighbors: list[dict[str, Any]],
    *,
    cost_profile: CostProfileName = "base",
    fill_mode: FillMode = "next_open",
) -> GateCheckResult:
    """Require at least 60% of neighbouring parameter sets to keep a positive Sharpe."""
    if not param_neighbors:
        return GateCheckResult(
            name="parameter_stability",
            passed=False,
            status="WARN",
            summary="no neighbouring parameter sets supplied",
            details={"n_neighbors": 0},
        )

    sharpes: dict[str, float] = {}
    for index, neighbor in enumerate(param_neighbors):
        candidate = strategy.model_copy(update={"params": dict(neighbor)})
        metrics = _coerce_metrics(
            run_backtest_fn(panel, candidate, cost_profile, fill_mode)
        )
        sharpes[f"neighbor_{index}"] = float(metrics.sharpe)

    values = np.asarray(list(sharpes.values()), dtype=float)
    positive_fraction = float(np.mean(values > 0.0)) if values.size else 0.0
    passed = positive_fraction >= 0.6
    details = {
        "n_neighbors": int(values.size),
        "positive_fraction": positive_fraction,
        "neighbor_sharpes": sharpes,
        "median_sharpe": float(np.median(values)) if values.size else 0.0,
    }
    summary = (
        f"{positive_fraction:.0%} of neighbours keep a positive Sharpe"
        if passed
        else f"only {positive_fraction:.0%} of neighbours keep a positive Sharpe"
    )
    return GateCheckResult(
        name="parameter_stability",
        passed=passed,
        status="PASS" if passed else "FAIL",
        summary=summary,
        details=details,
    )


# ---------------------------------------------------------------------------
# Regime breakdown
# ---------------------------------------------------------------------------


def _benchmark_regimes(
    benchmark_dates: Sequence[date], benchmark_closes: Sequence[float]
) -> dict[date, str]:
    if len(benchmark_dates) != len(benchmark_closes) or not benchmark_dates:
        return {}
    pairs = sorted(zip(benchmark_dates, benchmark_closes, strict=True))
    closes = np.asarray([c for _, c in pairs], dtype=float)
    regimes: dict[date, str] = {}
    running_sum = 0.0
    for index, (when, close) in enumerate(pairs):
        running_sum += float(close)
        if index >= 200:
            running_sum -= float(closes[index - 200])
        window = min(index + 1, 200)
        sma = running_sum / float(window)
        regimes[when] = "bull" if float(close) > sma else "bear_sideways"
    return regimes


def regime_breakdown(
    daily_dates: list[date],
    daily_returns: list[float],
    *,
    benchmark_dates: list[date] | None = None,
    benchmark_closes: list[float] | None = None,
) -> dict[str, Any]:
    """Year-by-year statistics plus bull / bear-sideways splits."""
    if len(daily_dates) != len(daily_returns):
        raise ValueError("daily_dates and daily_returns must have equal length")

    by_year: dict[str, dict[str, float]] = {}
    year_buckets: dict[int, list[float]] = {}
    for when, ret in zip(daily_dates, daily_returns, strict=True):
        year_buckets.setdefault(when.year, []).append(float(ret))
    for year in sorted(year_buckets):
        by_year[str(year)] = _period_stats(year_buckets[year])

    result: dict[str, Any] = dict(by_year)
    result["years"] = by_year
    result["regimes"] = {}
    if benchmark_dates is not None and benchmark_closes is not None:
        regimes = _benchmark_regimes(benchmark_dates, benchmark_closes)
        if regimes:
            buckets: dict[str, list[float]] = {"bull": [], "bear_sideways": []}
            for when, ret in zip(daily_dates, daily_returns, strict=True):
                label = regimes.get(when)
                if label is not None:
                    buckets[label].append(float(ret))
            breakdown = {
                label: (_period_stats(values) if values else {"n_days": 0.0})
                for label, values in buckets.items()
            }
            result["regimes"] = breakdown
            result["bull"] = breakdown["bull"]
            result["bear_sideways"] = breakdown["bear_sideways"]
            result["benchmark_available"] = True
    result["benchmark_available"] = bool(result.get("benchmark_available", False))
    return result


# ---------------------------------------------------------------------------
# Full suite
# ---------------------------------------------------------------------------


def _base_metrics_gate(
    name: str, metrics: PerformanceMetrics, threshold: float
) -> GateCheckResult:
    passed = metrics.sharpe > threshold
    return GateCheckResult(
        name=name,
        passed=passed,
        status="PASS" if passed else "FAIL",
        summary=(
            f"base cost sharpe {metrics.sharpe:.2f} vs threshold {threshold:.2f}"
        ),
        details={"sharpe": float(metrics.sharpe), "threshold": float(threshold)},
    )


def run_verification_suite(
    trial_id: str,
    strategy: StrategySpec,
    signal_fn: Callable[[pl.DataFrame, dict[str, Any]], pl.DataFrame],
    panel: pl.DataFrame,
    run_backtest_fn: Callable[..., Any],
    experiment_config: ExperimentConfig,
    *,
    trial_returns_matrix: np.ndarray | None = None,
    param_neighbors: list[dict[str, Any]] | None = None,
    benchmark_dates: list[date] | None = None,
    benchmark_closes: list[float] | None = None,
) -> VerificationReport:
    """Run every Tier 2 gate and assemble a ``VerificationReport``."""
    gates_cfg = experiment_config.verify_gates

    # Base run first: the trimmed-trade and regime gates need the trade list.
    base_result = run_backtest_fn(panel, strategy, "base", "next_open")
    base_metrics = _coerce_metrics(base_result)
    if isinstance(base_result, BacktestResult):
        trades = list(base_result.trades)
        daily_dates = list(base_result.daily_dates)
        daily_returns = list(base_result.daily_returns)
        start_date = base_result.start_date
        end_date = base_result.end_date
    else:
        trades = []
        daily_dates = []
        daily_returns = []
        start_date = experiment_config.train_start
        end_date = experiment_config.holdout_end

    cost_metrics = cost_sensitivity_table(
        run_backtest_fn,
        panel,
        strategy,
        profiles=experiment_config.verify_cost_profiles,
        fill_mode="next_open",
    )

    causality_gate = causality_perturbation_test(
        signal_fn, panel, dict(strategy.params)
    )

    trimmed_metrics, trim_gate = trim_top_trades_test(
        trades,
        experiment_config.initial_capital_inr,
        start_date,
        end_date,
        trim_pct=gates_cfg.trim_top_pct,
        min_trimmed_sharpe=gates_cfg.min_trimmed_sharpe,
        daily_dates=daily_dates,
        daily_returns=daily_returns,
    )

    delay_metrics, delay_gate = execution_delay_test(
        run_backtest_fn, panel, strategy, cost_profile="base"
    )

    stability_gate: GateCheckResult | None = None
    if param_neighbors:
        stability_gate = parameter_stability_test(
            run_backtest_fn, panel, strategy, param_neighbors
        )

    regimes = regime_breakdown(
        daily_dates,
        daily_returns,
        benchmark_dates=benchmark_dates,
        benchmark_closes=benchmark_closes,
    )

    dsr_value: float | None = None
    n_eff_value: float | None = None
    pbo_value: float | None = None
    gates: list[GateCheckResult] = []

    if gates_cfg.require_causality_pass:
        gates.append(causality_gate)
    gates.append(trim_gate)
    gates.append(delay_gate)
    if stability_gate is not None:
        gates.append(stability_gate)
    gates.append(_base_metrics_gate("base_cost_sharpe", base_metrics, 0.0))

    trades_gate_passed = base_metrics.num_trades >= gates_cfg.min_trades
    gates.append(
        GateCheckResult(
            name="min_trades",
            passed=trades_gate_passed,
            status="PASS" if trades_gate_passed else "FAIL",
            summary=(
                f"{base_metrics.num_trades} trades vs minimum {gates_cfg.min_trades}"
            ),
            details={
                "num_trades": int(base_metrics.num_trades),
                "min_trades": int(gates_cfg.min_trades),
            },
        )
    )

    daily_array = (
        np.asarray(daily_returns, dtype=float) if daily_returns else np.zeros(0, dtype=float)
    )

    if gates_cfg.min_exposure > 0.0:
        active_days_frac = (
            float(np.mean(np.abs(daily_array) > 1e-9)) if daily_array.size else 0.0
        )
        exposure_ok = (
            float(base_metrics.exposure) >= gates_cfg.min_exposure
            and active_days_frac >= gates_cfg.min_exposure
        )
        gates.append(
            GateCheckResult(
                name="min_exposure",
                passed=exposure_ok,
                status="PASS" if exposure_ok else "FAIL",
                summary=(
                    f"exposure {base_metrics.exposure:.0%} / active days "
                    f"{active_days_frac:.0%} vs minimum {gates_cfg.min_exposure:.0%}"
                ),
                details={
                    "exposure": float(base_metrics.exposure),
                    "active_days_frac": float(active_days_frac),
                    "min_exposure": float(gates_cfg.min_exposure),
                },
            )
        )

    if (
        gates_cfg.max_single_year_pnl_share is not None
        or gates_cfg.min_positive_years_frac > 0.0
    ):
        year_map = regimes.get("years") or {}
        valid_years = [
            (str(year), stats)
            for year, stats in year_map.items()
            if float(stats.get("n_days", 0.0)) >= 60.0
        ]
        n_valid_years = len(valid_years)
        if n_valid_years:
            pos_years_frac = (
                sum(
                    1
                    for _year, stats in valid_years
                    if float(stats.get("total_return", 0.0)) > 0.0
                )
                / float(n_valid_years)
            )
            log_gains = [
                max(
                    math.log1p(
                        max(float(stats.get("total_return", 0.0)), -0.999)
                    ),
                    0.0,
                )
                for _year, stats in valid_years
            ]
            total_log_gain = float(sum(log_gains))
            if total_log_gain > 1e-12:
                max_year_share = max(log_gains) / total_log_gain
            else:
                max_year_share = 1.0
            dominant_index = int(np.argmax(log_gains))
            dominant_year = valid_years[dominant_index][0]
        else:
            pos_years_frac = 0.0
            max_year_share = 1.0
            dominant_year = None

        share_ok = (
            gates_cfg.max_single_year_pnl_share is None
            or max_year_share <= gates_cfg.max_single_year_pnl_share
        )
        stability_ok = (
            share_ok
            and pos_years_frac >= gates_cfg.min_positive_years_frac
            and float(base_metrics.total_return) > 0.0
        )
        gates.append(
            GateCheckResult(
                name="temporal_stability",
                passed=stability_ok,
                status="PASS" if stability_ok else "FAIL",
                summary=(
                    f"dominant year {dominant_year} carries {max_year_share:.0%} "
                    f"of gains; {pos_years_frac:.0%} of years positive"
                ),
                details={
                    "max_year_share": float(max_year_share),
                    "dominant_year": dominant_year,
                    "pos_years_frac": float(pos_years_frac),
                    "n_valid_years": int(n_valid_years),
                    "max_single_year_pnl_share": gates_cfg.max_single_year_pnl_share,
                    "min_positive_years_frac": float(
                        gates_cfg.min_positive_years_frac
                    ),
                },
            )
        )

    if trial_returns_matrix is not None:
        matrix = np.asarray(trial_returns_matrix, dtype=float)
        if matrix.ndim != 2 or matrix.shape[1] < 2:
            matrix = np.zeros((0, 0), dtype=float)
    if trial_returns_matrix is not None and matrix.shape[1] >= 2:
        onc = onc_effective_trials(matrix)
        n_eff_value = float(onc.n_eff)
        if daily_returns:
            strategy_returns = np.asarray(daily_returns, dtype=float)
        else:
            sharpes = np.array(
                [
                    _period_stats(matrix[:, col])["sharpe"]
                    for col in range(matrix.shape[1])
                ]
            )
            strategy_returns = matrix[:, int(np.argmax(sharpes))]
        dsr_result = deflated_sharpe_ratio(
            strategy_returns, n_eff_value, trial_returns_matrix=matrix
        )
        pbo_experiment = cscv_pbo(matrix)
        dedup_matrix, kept_columns = deduplicate_trial_matrix(
            matrix, gates_cfg.pbo_dedup_corr
        )
        if dedup_matrix.shape[1] >= 2:
            pbo_dedup = cscv_pbo(dedup_matrix)
        else:
            pbo_dedup = pbo_experiment
        if gates_cfg.pbo_mode == "dedup":
            pbo_result = pbo_dedup
            pbo_value = float(pbo_dedup.pbo)
        else:
            pbo_result = pbo_experiment
            pbo_value = float(pbo_experiment.pbo)
        dsr_value = float(dsr_result.dsr)

        dsr_passed = dsr_value >= gates_cfg.min_dsr
        gates.append(
            GateCheckResult(
                name="dsr",
                passed=dsr_passed,
                status="PASS" if dsr_passed else "FAIL",
                summary=f"DSR {dsr_value:.3f} vs minimum {gates_cfg.min_dsr:.2f}",
                details={
                    "dsr": dsr_value,
                    "n_eff": n_eff_value,
                    "observed_sr_ann": float(dsr_result.observed_sr_ann),
                    "expected_max_sr_ann": float(dsr_result.expected_max_sr_ann),
                },
            )
        )
        pbo_passed = pbo_value <= gates_cfg.max_pbo
        gates.append(
            GateCheckResult(
                name="pbo",
                passed=pbo_passed,
                status="PASS" if pbo_passed else "FAIL",
                summary=f"PBO {pbo_value:.3f} vs maximum {gates_cfg.max_pbo:.2f}",
                details={
                    "pbo": pbo_value,
                    "pbo_experiment": float(pbo_experiment.pbo),
                    "pbo_dedup": float(pbo_dedup.pbo),
                    "n_dedup_clusters": int(len(kept_columns)),
                    "pbo_mode": gates_cfg.pbo_mode,
                    "n_blocks": int(pbo_result.n_blocks),
                    "n_combinations": int(pbo_result.n_combinations),
                },
            )
        )

    overall_passed = bool(gates) and all(gate.passed for gate in gates)

    return VerificationReport(
        trial_id=trial_id,
        strategy=strategy,
        overall_passed=overall_passed,
        dsr=dsr_value,
        n_eff=n_eff_value,
        pbo=pbo_value,
        causality_passed=bool(causality_gate.passed),
        cost_regime_metrics=cost_metrics,
        trimmed_metrics=trimmed_metrics,
        delay_metrics=delay_metrics,
        regime_breakdown=regimes,
        gates=gates,
    )


__all__ = [
    "MARKET_COLUMNS",
    "causality_perturbation_test",
    "trim_top_trades_test",
    "execution_delay_test",
    "cost_sensitivity_table",
    "parameter_stability_test",
    "regime_breakdown",
    "run_verification_suite",
]
