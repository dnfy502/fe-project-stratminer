"""Step 12: illiquidity / small-cap premium at the bottom of the liquid
universe, with a dip tilt.

Steps 1-11 showed the short-horizon reversal premium is weak in this sample, so
the mean-reversion island needs a cohort with positive carry of its own.  The
trend books occupy the liquid, low-volatility, large-cap end.  The opposite end
of the top-300 liquid universe -- the least-traded names that still clear a
1-crore turnover floor and a 60bp spread cap -- carries the Indian small/mid-cap
size and illiquidity premium, which in 2020-2023 was large.

The mean-reversion content: within that illiquid cohort, price pressure from
buying/selling is temporary, so size the position up when the name is below its
20d mean and shrink as it reverts (we still want the capped, symmetric trade
distribution that survives the top-5% trim).  Turnover is kept low with 2W
rebalancing and 10-day minimum holds.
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
    adv_rank_max = _f(params, "adv_rank_max", 75.0)
    z_hold = _f(params, "z_hold", 1.5)
    z_win = _i(params, "z_win", 20)
    top_n = _i(params, "top_n", 15)
    conv_scale = _f(params, "conv_scale", 1.5)
    conv_lo = _f(params, "conv_lo", 0.30)
    conv_hi = _f(params, "conv_hi", 1.6)
    min_adv = _f(params, "min_adv_inr", 1.0e7)
    max_spread = _f(params, "max_spread_bps", 60.0)
    max_vol = _f(params, "max_vol_20d", 0.07)
    e_hold = _f(params, "e_hold", 1.0)
    use_trend = bool(int(_f(params, "use_trend", 0)))

    frame = panel
    float_cols = [n for n, dt in frame.schema.items() if dt.is_float()]
    if float_cols:
        frame = frame.with_columns([pl.col(c).fill_nan(None) for c in float_cols])
    frame = frame.sort(["isin", "trade_date"])

    close = pl.col("adj_close").cast(pl.Float64)
    frame = frame.with_columns(
        close.rolling_mean(window_size=z_win, min_samples=z_win).over("isin").alias("_m20"),
        close.rolling_std(window_size=z_win, min_samples=z_win).over("isin").alias("_s20"),
        close.rolling_mean(window_size=200, min_samples=200).over("isin").alias("_sma200"),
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
        pl.when(pl.col("_usable") & pl.col("adv_20d_inr").is_not_null())
        .then(pl.col("adv_20d_inr"))
        .otherwise(pl.lit(None, dtype=pl.Float64))
        .rank(method="ordinal")
        .over("trade_date")
        .alias("_adv_rank")
    )

    eligible = (
        pl.col("_usable")
        & (pl.col("_adv_rank") <= adv_rank_max)
        & (pl.col("_z") <= z_hold)
        & pl.col("_z").is_not_null()
    )
    if use_trend:
        eligible = eligible & (close > pl.col("_sma200"))

    conv = ((-pl.col("_z")) / conv_scale).clip(lower_bound=conv_lo, upper_bound=conv_hi)
    base = e_hold / float(top_n)
    signal = pl.when(eligible).then(base * conv).otherwise(pl.lit(None, dtype=pl.Float64))

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        signal.cast(pl.Float64).alias("signal"),
    )
