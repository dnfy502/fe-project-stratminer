"""Step 8: short-term dips inside the low-volatility defensive cohort.

Steps 1-7 established two facts on this sample:
  * 1-3 week reversal among *broad* liquid names is alpha-neutral to negative
    (steps 2/6/7: Tier 1 Sharpe 0.48-0.69 vs passive 1.25, with 0.75-0.87
    correlation to the trend books);
  * the only place cash-rich mean-reversion earned a clean per-unit-of-risk
    Sharpe was deep-washout timing, but at 8-26% exposure the cash drag caps
    the headline Sharpe at 0.57-0.67.

Conclusion: the dip-timing edge must be applied to a cohort that already has
positive carry -- the lowest-volatility liquid names (the trend island's 1.5-1.6
Sharpe segment).  Dips in low-vol defensive names are liquidity/flow events,
not information events, so they revert cleanly.  We hold a name only while it
is at or below its 20d mean (weight fading as it heals, dropped once it is
overbought), always inside the tightest-volatility liquid cohort.  Capped,
symmetric, high-win-rate gains are the natural output.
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
    vol_rank_max = _f(params, "vol_rank_max", 40.0)
    z_hold = _f(params, "z_hold", 0.20)
    z_floor = _f(params, "z_floor", -4.0)
    z_win = _i(params, "z_win", 20)
    top_n = _i(params, "top_n", 12)
    conv_scale = _f(params, "conv_scale", 1.5)
    conv_lo = _f(params, "conv_lo", 0.40)
    conv_hi = _f(params, "conv_hi", 1.5)
    min_adv = _f(params, "min_adv_inr", 1.0e8)
    max_spread = _f(params, "max_spread_bps", 40.0)
    max_vol = _f(params, "max_vol_20d", 0.035)
    e_hold = _f(params, "e_hold", 1.0)

    frame = panel
    float_cols = [n for n, dt in frame.schema.items() if dt.is_float()]
    if float_cols:
        frame = frame.with_columns([pl.col(c).fill_nan(None) for c in float_cols])
    frame = frame.sort(["isin", "trade_date"])

    close = pl.col("adj_close").cast(pl.Float64)
    frame = frame.with_columns(
        close.rolling_mean(window_size=z_win, min_samples=z_win).over("isin").alias("_m20"),
        close.rolling_std(window_size=z_win, min_samples=z_win).over("isin").alias("_s20"),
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
        pl.when(pl.col("_usable") & pl.col("vol_20d").is_not_null())
        .then(pl.col("vol_20d"))
        .otherwise(pl.lit(None, dtype=pl.Float64))
        .rank(method="ordinal")
        .over("trade_date")
        .alias("_vol_rank")
    )

    low_vol = pl.col("_vol_rank") <= vol_rank_max
    hold_zone = (pl.col("_z") <= z_hold) & (pl.col("_z") >= z_floor)
    eligible = pl.col("_usable") & low_vol & hold_zone

    conv = ((-pl.col("_z")) / conv_scale).clip(lower_bound=conv_lo, upper_bound=conv_hi)
    base = e_hold / float(top_n)
    signal = pl.when(eligible).then(base * conv).otherwise(pl.lit(None, dtype=pl.Float64))

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        signal.cast(pl.Float64).alias("signal"),
    )
