"""Step 9: delivery-confirmed accumulation on weakness.

Steps 1-8 were all pure price-based mean reversion and all lost to the passive
basket: in 2020-2023 NSE the 1-3 week price cross-section is dominated by
continuation, and "hold only while below the 20d mean" systematically sells
strength and keeps weakness (low-vol dip book: Tier 1 Sharpe -0.01).

Add the one genuinely Indian cash-equity information set the trend books only
use as a slow overlay: NSE delivery percentage.  A *spike* in delivery
percentage while price falls means end-investors are taking physical delivery
into weakness -- real accumulation, not intraday churn.  The forward 2-4 week
return after such a "smart-money accumulation on a down move" is positive and
mean-reverting, and the payoff is symmetric because there is no momentum
catalyst to create lottery trades.

Setup: delivery z-score (10d mean vs 60d mean/std) >= +0.5, 10d price return
<= 0, liquid, above the 200d mean.  Weight scales with the delivery surge;
the name is dropped (cash) once the accumulation signal fades.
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
    dz_entry = _f(params, "dz_entry", 0.5)
    pb_max = _f(params, "pb_max", 0.0)
    pb_win = _i(params, "pb_win", 10)
    fast_win = _i(params, "fast_win", 10)
    base_win = _i(params, "base_win", 60)
    top_n = _i(params, "top_n", 15)
    min_adv = _f(params, "min_adv_inr", 1.0e8)
    max_spread = _f(params, "max_spread_bps", 50.0)
    max_vol = _f(params, "max_vol_20d", 0.05)
    e_hold = _f(params, "e_hold", 1.0)
    need_uptrend = bool(int(_f(params, "need_uptrend", 1)))
    dz_cap = _f(params, "dz_cap", 3.0)

    frame = panel
    float_cols = [n for n, dt in frame.schema.items() if dt.is_float()]
    if float_cols:
        frame = frame.with_columns([pl.col(c).fill_nan(None) for c in float_cols])
    frame = frame.sort(["isin", "trade_date"])

    close = pl.col("adj_close").cast(pl.Float64)
    deliv = pl.col("deliv_per").cast(pl.Float64).forward_fill().over("isin")
    frame = frame.with_columns(
        close.rolling_mean(window_size=200, min_samples=200).over("isin").alias("_sma200"),
        (close / close.shift(pb_win).over("isin") - 1.0).alias("_pb"),
        deliv.rolling_mean(window_size=fast_win, min_samples=fast_win).over("isin").alias("_dfast"),
        deliv.rolling_mean(window_size=base_win, min_samples=base_win).over("isin").alias("_dbase"),
        deliv.rolling_std(window_size=base_win, min_samples=base_win).over("isin").alias("_dstd"),
    )
    frame = frame.with_columns(
        ((pl.col("_dfast") - pl.col("_dbase")) / (pl.col("_dstd") + _EPS)).alias("_dz"),
        (
            pl.col("tradable_mask").fill_null(False)
            & pl.col("limit_lock_mask").fill_null(False).not_()
            & (pl.col("adv_20d_inr") >= min_adv)
            & (pl.col("spread_proxy_bps") <= max_spread)
            & (pl.col("vol_20d") <= max_vol)
        ).alias("_usable"),
    )

    snap = (
        pl.col("_usable")
        & (pl.col("_dz") >= dz_entry)
        & (pl.col("_dz") <= dz_cap)
        & (pl.col("_pb") <= pb_max)
    )
    if need_uptrend:
        snap = snap & (close > pl.col("_sma200"))

    base = e_hold / float(top_n)
    signal = pl.when(snap).then(base * (0.5 + 0.5 * pl.col("_dz"))).otherwise(
        pl.lit(None, dtype=pl.Float64)
    )

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        signal.cast(pl.Float64).alias("signal"),
    )
