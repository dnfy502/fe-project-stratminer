"""Step 10: persistent post-washout deployment window (the real timing edge).

Step 5/9 diagnostics: a market washout *with a turn confirmation* (average stock
0.6 sigma below its 20d mean AND the 3-day market return already positive) has
genuine timing alpha -- Tier 1 Sharpe 0.67 on only 3% average exposure, i.e. an
annualised Sharpe of roughly 4 *while invested*, which is far better per unit of
risk than any always-invested book.  The only reason step 5 scored 0.67 is cash
drag: the position was closed the instant the aggregate z-score rose above the
entry band.

Fix: once a washout + turn trigger fires, stay deployed for a fixed multi-week
window (a trailing ``hold_days`` window of triggers keeps the book live) instead
of exiting on the first tick.  That raises the invested fraction from ~3% to a
third of the sample without adding new information, and mean reversion does the
rest: buys are concentrated at maximum dislocation and are unwound as the tape
heals.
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
    mz_entry = _f(params, "mz_entry", -0.6)
    mz_floor = _f(params, "mz_floor", -3.5)
    r3_min = _f(params, "r3_min", 0.0)
    hold_days = _i(params, "hold_days", 20, minimum=2)
    z_win = _i(params, "z_win", 20)
    turn_win = _i(params, "turn_win", 3)
    top_n = _i(params, "top_n", 12)
    z_hold = _f(params, "z_hold", 0.5)
    conv_scale = _f(params, "conv_scale", 1.5)
    e_hold = _f(params, "e_hold", 1.0)
    e_min = _f(params, "e_min", 0.0)
    min_adv = _f(params, "min_adv_inr", 1.0e8)
    max_spread = _f(params, "max_spread_bps", 55.0)
    max_vol = _f(params, "max_vol_20d", 0.06)
    use_trend = bool(int(_f(params, "use_trend", 0)))
    need_turn = bool(int(_f(params, "need_turn", 1)))

    if not (mz_floor < mz_entry):
        raise ValueError("mz_floor must be below mz_entry")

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
        (close / close.shift(turn_win).over("isin") - 1.0).alias("_r_turn"),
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

    # --- date-level market state -------------------------------------------
    agg = frame.group_by("trade_date").agg(
        pl.when(pl.col("_usable") & pl.col("_z").is_not_null())
        .then(pl.col("_z").clip(-4.0, 4.0))
        .otherwise(pl.lit(None, dtype=pl.Float64))
        .mean()
        .alias("_mz"),
        pl.when(pl.col("_usable") & pl.col("_r_turn").is_not_null())
        .then(pl.col("_r_turn").clip(-0.25, 0.25))
        .otherwise(pl.lit(None, dtype=pl.Float64))
        .mean()
        .alias("_mr"),
    ).sort("trade_date")

    trigger = (pl.col("_mz") <= mz_entry) & (pl.col("_mz") >= mz_floor)
    if need_turn:
        trigger = trigger & (pl.col("_mr") > r3_min)
    agg = agg.with_columns(trigger.cast(pl.Int8).fill_null(0).alias("_trig"))
    agg = agg.with_columns(
        pl.col("_trig")
        .rolling_max(window_size=hold_days, min_samples=1)
        .cast(pl.Int8)
        .alias("_active")
    )
    frame = frame.join(agg.select("trade_date", "_active"), on="trade_date", how="left")

    eligible = (
        pl.col("_usable")
        & (pl.col("_z") <= z_hold)
        & pl.col("_z").is_not_null()
        & (pl.col("_active") == 1)
    )
    if use_trend:
        eligible = eligible & (close > pl.col("_sma200"))

    conv = ((-pl.col("_z")) / conv_scale).clip(lower_bound=0.30, upper_bound=1.5)
    exposure = pl.when(pl.col("_active") == 1).then(e_hold).otherwise(e_min)
    signal = pl.when(eligible).then((exposure / float(top_n)) * conv).otherwise(
        pl.lit(None, dtype=pl.Float64)
    )

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        signal.cast(pl.Float64).alias("signal"),
    )
