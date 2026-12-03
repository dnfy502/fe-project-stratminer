"""Step 16: calibration -- value of the market-regime cash gate on a plain,
most-liquid book.

Every existing trial earns ~2.0-2.7 in the 2020/2021/2023 bull tapes and 0.0 to
-1.8 in the bear/sideways tape, so the whole matrix's weak spot is regime
exposure.  Before adding any mean-reversion selection we measure the gate
itself: hold an equal-weighted book of the most liquid names while the
equal-weighted index sits above its 200d mean, and step down to a small sleeve
below it.  This is the calibration point for how much Sharpe a cash gate can add
on its own, and what it costs in correlation with the always-invested books.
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
    top_n = _i(params, "top_n", 25)
    e_bull = _f(params, "e_bull", 1.0)
    e_bear = _f(params, "e_bear", 0.20)
    adv_rank_max = _f(params, "adv_rank_max", 120.0)
    min_adv = _f(params, "min_adv_inr", 1.0e8)
    max_spread = _f(params, "max_spread_bps", 40.0)
    max_vol = _f(params, "max_vol_20d", 0.05)
    tilt = _f(params, "tilt", 0.002)

    frame = panel
    float_cols = [n for n, dt in frame.schema.items() if dt.is_float()]
    if float_cols:
        frame = frame.with_columns([pl.col(c).fill_nan(None) for c in float_cols])
    frame = frame.sort(["isin", "trade_date"])

    frame = frame.with_columns(
        (
            pl.col("tradable_mask").fill_null(False)
            & pl.col("limit_lock_mask").fill_null(False).not_()
            & (pl.col("adv_20d_inr") >= min_adv)
            & (pl.col("spread_proxy_bps") <= max_spread)
            & (pl.col("vol_20d") <= max_vol)
            & (pl.col("vol_20d") >= 0.006)
        ).alias("_usable")
    )
    frame = frame.with_columns(
        pl.when(pl.col("_usable") & pl.col("adv_20d_inr").is_not_null())
        .then(-pl.col("adv_20d_inr"))
        .otherwise(pl.lit(None, dtype=pl.Float64))
        .rank(method="ordinal")
        .over("trade_date")
        .alias("_adv_rank")
    )

    agg = frame.group_by("trade_date").agg(
        pl.when(pl.col("_usable") & pl.col("ret_1d").is_not_null())
        .then(pl.col("ret_1d").clip(-0.20, 0.20))
        .otherwise(pl.lit(None, dtype=pl.Float64))
        .mean()
        .clip(-0.05, 0.05)
        .alias("_mkt_ret")
    ).sort("trade_date")
    agg = agg.with_columns((1.0 + pl.col("_mkt_ret").fill_null(0.0)).cum_prod().alias("_lvl"))
    agg = agg.with_columns(
        pl.col("_lvl").rolling_mean(window_size=reg_win, min_samples=reg_win).alias("_lvl_ma")
    )
    agg = agg.with_columns(
        (pl.col("_lvl") > pl.col("_lvl_ma")).cast(pl.Int8).fill_null(0).alias("_bull")
    )
    frame = frame.join(agg.select("trade_date", "_bull"), on="trade_date", how="left")

    bull = pl.col("_bull") == 1
    exposure = pl.when(bull).then(e_bull).otherwise(e_bear)
    in_book = pl.col("_usable") & (pl.col("_adv_rank") <= adv_rank_max)
    rel = (adv_rank_max - pl.col("_adv_rank")).clip(lower_bound=0.0) / adv_rank_max
    score = (exposure / float(top_n)) * (1.0 + tilt * rel)
    signal = pl.when(in_book).then(score).otherwise(pl.lit(None, dtype=pl.Float64))

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        signal.cast(pl.Float64).alias("signal"),
    )
