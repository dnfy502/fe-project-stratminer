"""Step 11: long-horizon loser reversal with trend repair (the 6-12 month
mean-reversion horizon, where the effect actually lives).

Steps 1-10 exhausted the 1-3 week horizon: every price-based short-horizon
reversal book landed at Tier 1 Sharpe 0.5-0.7 with per-unit-exposure Sharpe no
better than the passive basket, and extending the washout hold turned negative.

Pivot horizon.  The classic long-horizon reversal premium says 6-12 month
losers mean-revert over the next 1-3 months.  The trap is that pure losers keep
falling, so require *repair*: the name is in the bottom quartile of 250-day
return but has already reclaimed its 100-day mean and its 20-day return is
positive.  That isolates "the discount has started to close" rather than a
falling knife.  Payoff is symmetric (no momentum catalyst), holding is
multi-week to multi-month and therefore cheap in turnover, and the cohort is
the opposite end of the cross-section from the trend books' leaders.
"""

import polars as pl

_EPS = 1e-9


def _f(params, key, default):
    return float(params.get(key, default))


def _i(params, key, default, minimum=2):
    value = int(params.get(key, default))
    if value < minimum:
        raise ValueError(f"{key} must be >= {minimum}, got {value}")
    return value


def generate_signals(panel: pl.DataFrame, params: dict) -> pl.DataFrame:
    mom_win = _i(params, "mom_win", 250)
    loser_pct = _f(params, "loser_pct", 0.25)
    repair_win = _i(params, "repair_win", 100)
    turn_win = _i(params, "turn_win", 20)
    turn_min = _f(params, "turn_min", 0.0)
    z_hold = _f(params, "z_hold", 1.5)
    z_win = _i(params, "z_win", 20)
    top_n = _i(params, "top_n", 12)
    conv_scale = _f(params, "conv_scale", 0.35)
    min_adv = _f(params, "min_adv_inr", 1.0e8)
    max_spread = _f(params, "max_spread_bps", 60.0)
    max_vol = _f(params, "max_vol_20d", 0.07)
    e_hold = _f(params, "e_hold", 1.0)

    frame = panel
    float_cols = [n for n, dt in frame.schema.items() if dt.is_float()]
    if float_cols:
        frame = frame.with_columns([pl.col(c).fill_nan(None) for c in float_cols])
    frame = frame.sort(["isin", "trade_date"])

    close = pl.col("adj_close").cast(pl.Float64)
    frame = frame.with_columns(
        close.rolling_mean(window_size=repair_win, min_samples=repair_win).over("isin").alias("_sma_rep"),
        close.rolling_mean(window_size=z_win, min_samples=z_win).over("isin").alias("_m20"),
        close.rolling_std(window_size=z_win, min_samples=z_win).over("isin").alias("_s20"),
        (close / close.shift(mom_win).over("isin") - 1.0).alias("_mom"),
        (close / close.shift(turn_win).over("isin") - 1.0).alias("_turn"),
    )
    frame = frame.with_columns(
        ((close - pl.col("_m20")) / (pl.col("_s20") + _EPS)).alias("_z"),
        (
            pl.col("tradable_mask").fill_null(False)
            & pl.col("limit_lock_mask").fill_null(False).not_()
            & (pl.col("adv_20d_inr") >= min_adv)
            & (pl.col("spread_proxy_bps") <= max_spread)
            & (pl.col("vol_20d") <= max_vol)
        ).alias("_usable"),
    )
    frame = frame.with_columns(
        pl.when(pl.col("_usable") & pl.col("_mom").is_not_null())
        .then(pl.col("_mom"))
        .otherwise(pl.lit(None, dtype=pl.Float64))
        .rank(method="average")
        .over("trade_date")
        .truediv(
            pl.when(pl.col("_usable") & pl.col("_mom").is_not_null())
            .then(pl.lit(1.0))
            .otherwise(pl.lit(0.0))
            .sum()
            .over("trade_date")
        )
        .alias("_mom_pct")
    )

    eligible = (
        pl.col("_usable")
        & (pl.col("_mom_pct") <= loser_pct)
        & (close > pl.col("_sma_rep"))
        & (pl.col("_turn") >= turn_min)
        & (pl.col("_z") <= z_hold)
    )
    conv = ((-pl.col("_mom")) / conv_scale).clip(lower_bound=0.5, upper_bound=2.0)
    base = e_hold / float(top_n)
    signal = pl.when(eligible).then(base * conv).otherwise(pl.lit(None, dtype=pl.Float64))

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        signal.cast(pl.Float64).alias("signal"),
    )
