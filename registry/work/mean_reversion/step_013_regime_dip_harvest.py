"""Step 13: regime-conditional dip harvesting -- long the bull tape, cash in the
bear tape.

The verification reports of the trend books are unambiguous: their regime shape
is 2020 ~2.0, 2021 ~2.0-2.3, **2022 ~0.0 to -1.8**, 2023 ~2.4-2.7.  Every
existing trial is a permanently-invested long book, so the whole matrix collapses
in the bear/sideways tape (PBO 0.66-0.73 for every one of them).

That is exactly the gap a cash-gated mean-reversion book can fill.  We measure
the market regime from an equal-weighted index built from the panel's own
cross-sectional mean return: above its 200d mean -> risk-on, deploy close to
fully into liquid names that are pulling back (z <= +0.5, still above their 200d
mean) and size up with dislocation; below its 200d mean -> risk-off, hold cash
except for genuinely deep dislocations (z <= -1.5) which are bought small.

The strategy therefore participates in the 2020/2021/2023 bull tapes but is
largely flat in 2022, the tape that destroys every always-invested book, and the
payoff per trade stays capped and symmetric because entries are dips and exits
are reverts.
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
    reg_win = _i(params, "reg_win", 200)
    z_win = _i(params, "z_win", 20)
    trend_win = _i(params, "trend_win", 200)
    top_n = _i(params, "top_n", 15)
    e_bull = _f(params, "e_bull", 1.0)
    e_bear = _f(params, "e_bear", 0.15)
    z_bull = _f(params, "z_bull", 0.5)
    z_bear = _f(params, "z_bear", -1.5)
    conv_scale = _f(params, "conv_scale", 1.5)
    conv_lo = _f(params, "conv_lo", 0.30)
    conv_hi = _f(params, "conv_hi", 1.6)
    min_adv = _f(params, "min_adv_inr", 1.0e8)
    max_spread = _f(params, "max_spread_bps", 55.0)
    max_vol = _f(params, "max_vol_20d", 0.055)

    frame = panel
    float_cols = [n for n, dt in frame.schema.items() if dt.is_float()]
    if float_cols:
        frame = frame.with_columns([pl.col(c).fill_nan(None) for c in float_cols])
    frame = frame.sort(["isin", "trade_date"])

    close = pl.col("adj_close").cast(pl.Float64)
    frame = frame.with_columns(
        close.rolling_mean(window_size=z_win, min_samples=z_win).over("isin").alias("_m20"),
        close.rolling_std(window_size=z_win, min_samples=z_win).over("isin").alias("_s20"),
        close.rolling_mean(window_size=trend_win, min_samples=trend_win).over("isin").alias("_sma200"),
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

    # --- equal-weighted market index from the panel itself ------------------
    agg = frame.group_by("trade_date").agg(
        pl.when(pl.col("_usable") & pl.col("ret_1d").is_not_null())
        .then(pl.col("ret_1d").clip(-0.20, 0.20))
        .otherwise(pl.lit(None, dtype=pl.Float64))
        .mean()
        .clip(-0.05, 0.05)
        .alias("_mkt_ret")
    ).sort("trade_date")
    agg = agg.with_columns(
        (1.0 + pl.col("_mkt_ret").fill_null(0.0)).cum_prod().alias("_lvl")
    )
    agg = agg.with_columns(
        pl.col("_lvl")
        .rolling_mean(window_size=reg_win, min_samples=reg_win)
        .alias("_lvl_ma")
    )
    agg = agg.with_columns(
        (pl.col("_lvl") > pl.col("_lvl_ma")).cast(pl.Int8).fill_null(0).alias("_bull")
    )
    frame = frame.join(agg.select("trade_date", "_bull"), on="trade_date", how="left")

    bull = pl.col("_bull") == 1
    exposure = pl.when(bull).then(e_bull).otherwise(e_bear)
    z_gate = pl.when(bull).then(z_bull).otherwise(z_bear)

    eligible = (
        pl.col("_usable")
        & (close > pl.col("_sma200"))
        & (pl.col("_z") <= z_gate)
        & pl.col("_z").is_not_null()
    )
    conv = ((-pl.col("_z")) / conv_scale).clip(lower_bound=conv_lo, upper_bound=conv_hi)
    signal = pl.when(eligible).then((exposure / float(top_n)) * conv).otherwise(
        pl.lit(None, dtype=pl.Float64)
    )

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        signal.cast(pl.Float64).alias("signal"),
    )
