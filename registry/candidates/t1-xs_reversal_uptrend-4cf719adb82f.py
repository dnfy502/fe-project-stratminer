"""Step 2: cross-sectional short-term reversal inside liquid-uptrend names.

Change vs step 1: step 1 was only ~10% invested because the "deeply oversold"
screen rarely fired.  Here the book is built from the *most dislocated* names in
a liquid uptrend with conviction-weighted sizes: weights fade smoothly as the
stock approaches its 20d mean and drop to cash once it is overbought (z > 0.75).
Exposure therefore adapts to opportunity: many dips -> fully invested, few dips
-> mostly cash.

Economic rationale: in NSE large/mid caps the 1-3 week reversal after a
transient sell-off is a robust, high-win-rate effect; with 24 bps round-trip
delivery costs it must be harvested at multi-week frequency and only on liquid,
cheap-spread names.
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
    z_exit = _f(params, "z_exit", 0.75)
    z_scale = _f(params, "z_scale", 2.0)
    base_w = _f(params, "base_w", 0.055)
    lo_mult = _f(params, "lo_mult", 0.25)
    hi_mult = _f(params, "hi_mult", 1.6)
    trend_win = _i(params, "trend_win", 100)
    z_win = _i(params, "z_win", 20)
    min_adv = _f(params, "min_adv_inr", 1.5e8)
    max_spread = _f(params, "max_spread_bps", 60.0)
    max_vol = _f(params, "max_vol_20d", 0.05)

    frame = panel
    float_cols = [n for n, dt in frame.schema.items() if dt.is_float()]
    if float_cols:
        frame = frame.with_columns([pl.col(c).fill_nan(None) for c in float_cols])
    frame = frame.sort(["isin", "trade_date"])

    close = pl.col("adj_close").cast(pl.Float64)
    sma_trend = close.rolling_mean(window_size=trend_win, min_samples=trend_win).over("isin")
    mean_short = close.rolling_mean(window_size=z_win, min_samples=z_win).over("isin")
    std_short = close.rolling_std(window_size=z_win, min_samples=z_win).over("isin")
    z = (close - mean_short) / (std_short + _EPS)

    trend_ok = close > sma_trend
    liquid = (pl.col("adv_20d_inr") >= min_adv) & (pl.col("spread_proxy_bps") <= max_spread)
    vol_ok = pl.col("vol_20d") <= max_vol
    eligible = (
        pl.col("tradable_mask").fill_null(False)
        & ~pl.col("limit_lock_mask").fill_null(False)
        & liquid
        & vol_ok
        & trend_ok
    )

    mult = (1.0 - z / z_scale).clip(lower_bound=lo_mult, upper_bound=hi_mult)
    setup = z < z_exit
    signal = pl.when(eligible & setup).then(mult * base_w).otherwise(None)

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        signal.cast(pl.Float64).alias("signal"),
    )
