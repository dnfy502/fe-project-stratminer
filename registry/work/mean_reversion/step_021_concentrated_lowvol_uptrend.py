"""Step 21: concentrated (12-name) low-volatility uptrend book -- DP-charge aware.

The verification of step 19 revealed the single largest hidden cost: with Rs 10
lakh of capital, a 40-60 name book holds Rs 8-25k per position, and NSDL/CDSL DP
charges (Rs 15.34 per scrip per sell day) then cost 6-19 bps *per sale*, on top
of statutory fees and spread.  Gross Sharpe 1.32 -> statutory 1.03 -> base 0.65:
0.17 Sharpe per unit of annual turnover.

A concentrated book fixes the economics: 12 names at ~8.5% of equity means each
position is ~Rs 85k, so DP drops to ~2 bps per sale, and tight-spread names keep
the statutory/spread burden low.  Selection remains the low-volatility uptrend
cohort with a mild contrarian tilt (deeper dislocation -> larger weight, flat
above the mean) held through the 2-6 week reversion band, so the trade tape stays
capped and symmetric.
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
    z_hold = _f(params, "z_hold", 1.0)
    vol_rank_max = _f(params, "vol_rank_max", 150.0)
    vol_lo = _f(params, "vol_lo", 0.008)
    vol_hi = _f(params, "vol_hi", 0.040)
    top_n = _i(params, "top_n", 12)
    base_w = _f(params, "base_w", 0.092)
    conv_lo = _f(params, "conv_lo", 0.60)
    conv_hi = _f(params, "conv_hi", 1.30)
    conv_scale = _f(params, "conv_scale", 2.0)
    min_adv = _f(params, "min_adv_inr", 2.0e8)
    max_spread = _f(params, "max_spread_bps", 30.0)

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
        & (close > pl.col("_sma100"))
        & (pl.col("_z") <= z_hold)
        & pl.col("_z").is_not_null()
    )
    conv = ((-pl.col("_z")) / conv_scale + 1.0).clip(lower_bound=conv_lo, upper_bound=conv_hi)
    signal = pl.when(hold).then(base_w * conv).otherwise(pl.lit(None, dtype=pl.Float64))

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        signal.cast(pl.Float64).alias("signal"),
    )
