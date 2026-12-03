"""Step 18: fill the book -- same low-volatility reversion rotation, but sized so
the portfolio is actually ~90% invested.

Step 17 diagnostic: its per-unit-of-exposure Sharpe (1.20) already matched the
passive basket (1.25), but the filters left only about seven names eligible at a
time, so average exposure was 0.30 and headline Sharpe 0.65.  Since a long-only
book's Sharpe scales as sqrt(exposure) when the idle capital earns zero, the fix
is not a new signal -- it is to keep enough names in the book.

Loosen the cohort to the lower half of the volatility distribution (excluding
stale, near-zero-vol lines), drop the 100d repair filter, and raise the per-name
base weight so sixteen qualifying names sum past 1.0 (the engine then scales to
fully invested).  The 20d z-score still governs rotation (out at z >= +0.4, in
below the mean) so the mean-reversion character and the 2-4 week holding band,
which is what makes the top-5% trim gate survivable at ~24 bps costs, are
preserved.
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
    z_exit = _f(params, "z_exit", 0.40)
    z_win = _i(params, "z_win", 20)
    vol_rank_max = _f(params, "vol_rank_max", 150.0)
    vol_lo = _f(params, "vol_lo", 0.008)
    vol_hi = _f(params, "vol_hi", 0.045)
    top_n = _i(params, "top_n", 16)
    conv_lo = _f(params, "conv_lo", 0.70)
    conv_hi = _f(params, "conv_hi", 1.10)
    conv_scale = _f(params, "conv_scale", 2.0)
    base_w = _f(params, "base_w", 0.075)
    min_adv = _f(params, "min_adv_inr", 1.0e8)
    max_spread = _f(params, "max_spread_bps", 60.0)
    use_repair = bool(int(_f(params, "use_repair", 0)))

    frame = panel
    float_cols = [n for n, dt in frame.schema.items() if dt.is_float()]
    if float_cols:
        frame = frame.with_columns([pl.col(c).fill_nan(None) for c in float_cols])
    frame = frame.sort(["isin", "trade_date"])

    close = pl.col("adj_close").cast(pl.Float64)
    frame = frame.with_columns(
        close.rolling_mean(window_size=z_win, min_samples=z_win).over("isin").alias("_m20"),
        close.rolling_std(window_size=z_win, min_samples=z_win).over("isin").alias("_s20"),
        close.rolling_mean(window_size=100, min_samples=100).over("isin").alias("_sma100"),
    )
    frame = frame.with_columns(
        ((close - pl.col("_m20")) / (pl.col("_s20") + _EPS)).alias("_z"),
        (
            pl.col("tradable_mask").fill_null(False)
            & pl.col("limit_lock_mask").fill_null(False).not_()
            & (pl.col("adv_20d_inr") >= min_adv)
            & (pl.col("spread_proxy_bps") <= max_spread)
            & (pl.col("vol_20d") >= vol_lo)
            & (pl.col("vol_20d") <= vol_hi)
        ).alias("_usable"),
    )
    frame = frame.with_columns(
        pl.when(pl.col("_usable") & pl.col("vol_20d").is_not_null())
        .then(pl.col("vol_20d"))
        .otherwise(pl.lit(None, dtype=pl.Float64))
        .rank(method="ordinal")
        .over("trade_date")
        .alias("_vol_rank")
    )

    hold = (
        pl.col("_usable")
        & (pl.col("_vol_rank") <= vol_rank_max)
        & (pl.col("_z") <= z_exit)
        & pl.col("_z").is_not_null()
    )
    if use_repair:
        hold = hold & (close > pl.col("_sma100"))

    conv = ((-pl.col("_z")) / conv_scale + 1.0).clip(lower_bound=conv_lo, upper_bound=conv_hi)
    signal = pl.when(hold).then(base_w * conv).otherwise(pl.lit(None, dtype=pl.Float64))

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        signal.cast(pl.Float64).alias("signal"),
    )
