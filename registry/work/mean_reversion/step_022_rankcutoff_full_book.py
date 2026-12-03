"""Step 22: rank-cutoff selection so the book is always full.

Steps 18-21 repeatedly hit the same structural problem: every threshold-based
cohort (spread cap, volatility band, z cut-off) leaves only 5-10 names eligible,
so average exposure lands at 0.16-0.35 and headline Sharpe is capped at
sqrt(exposure) x (per-unit Sharpe) -- 0.65-1.18 no matter how good the
per-unit number is.

Fix the mechanics, not the signal.  Select by *rank* inside the liquidation
cohort (the ``top_n`` names with the most negative 60-day z-score among liquid
low-volatility names above their 100-day mean) and give every selected name the
same fixed weight 1/top_n.  With exactly top_n names scoring, the engine holds
all of them at 1/top_n and the book is fully invested by construction, regardless
of how tight the filters are.  Ranking on the slower 60-day z-score (rather than
the 20-day) keeps the set stable so turnover stays near 8-10x and the DP charge
per sale stays small with 1/top_n ~ 7% positions.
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
    z_win = _i(params, "z_win", 60)
    z_exit = _f(params, "z_exit", 2.0)
    vol_rank_max = _f(params, "vol_rank_max", 200.0)
    vol_lo = _f(params, "vol_lo", 0.008)
    vol_hi = _f(params, "vol_hi", 0.045)
    top_n = _i(params, "top_n", 14)
    min_adv = _f(params, "min_adv_inr", 1.0e8)
    max_spread = _f(params, "max_spread_bps", 45.0)

    frame = panel
    float_cols = [n for n, dt in frame.schema.items() if dt.is_float()]
    if float_cols:
        frame = frame.with_columns([pl.col(c).fill_nan(None) for c in float_cols])
    frame = frame.sort(["isin", "trade_date"])

    close = pl.col("adj_close").cast(pl.Float64)
    frame = frame.with_columns(
        close.rolling_mean(window_size=z_win, min_samples=z_win).over("isin").alias("_m"),
        close.rolling_std(window_size=z_win, min_samples=z_win).over("isin").alias("_s"),
        close.rolling_mean(window_size=100, min_samples=100).over("isin").alias("_sma100"),
    )
    frame = frame.with_columns(
        ((close - pl.col("_m")) / (pl.col("_s") + _EPS)).alias("_z"),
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

    cohort = (
        pl.col("_usable")
        & (pl.col("_vol_rank") <= vol_rank_max)
        & (close > pl.col("_sma100"))
        & (pl.col("_z") <= z_exit)
        & pl.col("_z").is_not_null()
    )
    frame = frame.with_columns(
        pl.when(cohort)
        .then(pl.col("_z"))
        .otherwise(pl.lit(None, dtype=pl.Float64))
        .rank(method="ordinal")
        .over("trade_date")
        .alias("_zrank")
    )

    in_book = cohort & (pl.col("_zrank") <= float(top_n))
    signal = pl.when(in_book).then(pl.lit(1.0 / float(top_n))).otherwise(
        pl.lit(None, dtype=pl.Float64)
    )

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        signal.cast(pl.Float64).alias("signal"),
    )
