"""Step 14: regime-gated low-volatility carry (the proven cohort) + near-binary
weights to minimise partial-trim turnover.

Step 13 test of the regime idea used "most oversold" selection, which every
earlier step showed is the wrong cohort in this sample, so its 0.50 Tier 1
Sharpe reflects the selection, not the regime overlay.

Here the selection is the one cohort that genuinely earns in NSE 2020-2023 --
the lowest-volatility liquid names (trend island: 1.35-1.45 base Sharpe) -- but
the *exposure* is regime gated: near-fully invested while the equal-weighted
index sits above its 200d mean, and largely in cash below it, with a small
deep-dislocation allowance.  Weights are near-binary (tiny rank-based tilt) so
the book is not constantly partially trimmed, which keeps turnover and the
Indian cost bleed down.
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
    vol_rank_max = _f(params, "vol_rank_max", 60.0)
    top_n = _i(params, "top_n", 15)
    e_bull = _f(params, "e_bull", 1.0)
    e_bear = _f(params, "e_bear", 0.15)
    z_bear = _f(params, "z_bear", -1.5)
    tilt = _f(params, "tilt", 0.002)
    z_win = _i(params, "z_win", 20)
    max_vol = _f(params, "max_vol_20d", 0.04)
    min_adv = _f(params, "min_adv_inr", 1.0e8)
    max_spread = _f(params, "max_spread_bps", 40.0)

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
    in_book = pl.col("_usable") & (pl.col("_vol_rank") <= vol_rank_max)
    # bear tape: only the deepest dislocations are allowed in the small sleeve
    in_book = in_book & (pl.when(bull).then(pl.lit(True)).otherwise(pl.col("_z") <= z_bear))

    rel = (vol_rank_max - pl.col("_vol_rank")).clip(lower_bound=0.0) / vol_rank_max
    score = (exposure / float(top_n)) * (1.0 + tilt * rel)
    signal = pl.when(in_book).then(score).otherwise(pl.lit(None, dtype=pl.Float64))

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        signal.cast(pl.Float64).alias("signal"),
    )
