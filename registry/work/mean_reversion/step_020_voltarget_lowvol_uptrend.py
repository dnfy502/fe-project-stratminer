"""Step 20: volatility-contraction exposure targeting on the broad low-vol
uptrend basket.

Step 19 scaling tests were decisive: the 32%-exposure version showed a
per-unit-of-exposure Sharpe of 2.10, but every attempt to force that book toward
full investment pushed the ratio back to ~1.2 (passive).  In other words the
apparent alpha was exposure *timing*, not stock selection.

So make the timing explicit and volatility-based -- which is exactly the
"volatility-contraction reversal" mechanism in this island's charter: scale the
book by target_vol / realised 20d volatility of the equal-weighted market index,
clipped to [0.2, 1.0].  When the tape is calm the book is fully invested (that is
where the NSE drift is earned); when volatility expands the book shrinks
automatically, before the drawdown rather than after it.  Selection stays the
low-volatility uptrend cohort with a mild contrarian weight tilt so the trade
tape remains capped and symmetric.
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
    z_win = _i(params, "z_win", 20)
    vol_win = _i(params, "vol_win", 20)
    target_vol = _f(params, "target_vol", 0.010)
    e_min = _f(params, "e_min", 0.20)
    e_max = _f(params, "e_max", 1.0)
    vol_rank_max = _f(params, "vol_rank_max", 200.0)
    vol_lo = _f(params, "vol_lo", 0.008)
    vol_hi = _f(params, "vol_hi", 0.050)
    top_n = _i(params, "top_n", 40)
    base_w = _f(params, "base_w", 0.030)
    w_ext = _f(params, "w_ext", 0.50)
    w_dip = _f(params, "w_dip", 1.40)
    z_cap = _f(params, "z_cap", 1.5)
    z_lo = _f(params, "z_lo", -1.5)
    min_adv = _f(params, "min_adv_inr", 1.0e8)
    max_spread = _f(params, "max_spread_bps", 50.0)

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

    agg = frame.group_by("trade_date").agg(
        pl.when(pl.col("_usable") & pl.col("ret_1d").is_not_null())
        .then(pl.col("ret_1d").clip(-0.20, 0.20))
        .otherwise(pl.lit(None, dtype=pl.Float64))
        .mean()
        .clip(-0.06, 0.06)
        .alias("_mkt_ret")
    ).sort("trade_date")
    agg = agg.with_columns(
        pl.col("_mkt_ret")
        .rolling_std(window_size=vol_win, min_samples=vol_win)
        .alias("_mkt_vol")
    )
    agg = agg.with_columns(
        (target_vol / (pl.col("_mkt_vol") + _EPS))
        .clip(lower_bound=e_min, upper_bound=e_max)
        .alias("_exposure")
    )
    frame = frame.join(agg.select("trade_date", "_exposure"), on="trade_date", how="left")

    tilt = (
        ((z_cap - pl.col("_z")) / (z_cap - z_lo) * (w_dip - w_ext) + w_ext)
        .clip(lower_bound=w_ext, upper_bound=w_dip)
    )
    hold = (
        pl.col("_usable")
        & (pl.col("_vol_rank") <= vol_rank_max)
        & (close > pl.col("_sma100"))
        & pl.col("_z").is_not_null()
        & pl.col("_exposure").is_not_null()
    )
    signal = pl.when(hold).then(base_w * tilt * pl.col("_exposure")).otherwise(
        pl.lit(None, dtype=pl.Float64)
    )

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        signal.cast(pl.Float64).alias("signal"),
    )
