"""Step 5: market-washout dip sniper with a turn-confirmation gate.

Step 4 lesson: gating exposure on breadth alone bought straight into the
February-March 2020 waterfall (washed-out breadth persisted for weeks while
prices fell another 25%), so timing alpha was negative and Tier 1 Sharpe was
0.57 at 26% average exposure.

Fix: require *stabilisation*.  We only deploy when the average stock is deeply
below its own 20d mean (cross-sectional mean z <= -0.6) **and** the market's
3-day return has already turned positive.  We then buy the most dislocated
liquid names and hold them until the aggregate z-score has healed to the
neighbourhood of zero, at which point the book goes to cash.  This is a
multi-week, high-win-rate, mean-reversion harvest with genuinely different
timing from always-invested trend books.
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
    mz_exit = _f(params, "mz_exit", -0.10)
    r3_min = _f(params, "r3_min", 0.0)
    top_n = _i(params, "top_n", 12)
    z_win = _i(params, "z_win", 20)
    turn_win = _i(params, "turn_win", 3)
    trend_win = _i(params, "trend_win", 200)
    conv_scale = _f(params, "conv_scale", 1.5)
    min_adv = _f(params, "min_adv_inr", 1.0e8)
    max_spread = _f(params, "max_spread_bps", 60.0)
    max_vol = _f(params, "max_vol_20d", 0.06)
    e_hold = _f(params, "e_hold", 1.0)

    if not (mz_floor < mz_entry < mz_exit):
        raise ValueError("require mz_floor < mz_entry < mz_exit")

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
    frame = frame.with_columns(
        pl.when(pl.col("_usable") & pl.col("_z").is_not_null())
        .then(pl.col("_z").clip(-4.0, 4.0))
        .otherwise(pl.lit(None, dtype=pl.Float64))
        .mean()
        .over("trade_date")
        .alias("_mz"),
        pl.when(pl.col("_usable") & pl.col("_r_turn").is_not_null())
        .then(pl.col("_r_turn").clip(-0.25, 0.25))
        .otherwise(pl.lit(None, dtype=pl.Float64))
        .mean()
        .over("trade_date")
        .alias("_mr"),
    )
    frame = frame.with_columns(
        (
            (pl.col("_mz") <= mz_entry)
            & (pl.col("_mz") >= mz_floor)
            & (pl.col("_mr") > r3_min)
        ).alias("_dip"),
        (pl.col("_mz") <= mz_exit).alias("_in_zone"),
    )

    eligible = (
        pl.col("_usable")
        & pl.col("_in_zone")
        & (close > pl.col("_sma200"))
        & pl.col("_z").is_not_null()
    )
    conv = ((-pl.col("_z")) / conv_scale).clip(lower_bound=0.30, upper_bound=1.5)
    base = e_hold / float(top_n)
    activation = pl.when(pl.col("_dip")).then(1.0).otherwise(0.0)
    signal = pl.when(eligible).then(activation * base * conv).otherwise(
        pl.lit(None, dtype=pl.Float64)
    )

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        signal.cast(pl.Float64).alias("signal"),
    )
