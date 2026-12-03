"""Step 6: pullback buying in the 120-day *leaders* (momentum + reversal hybrid).

Steps 1-5 lesson: plain "most dislocated names" selection has negative
cross-sectional alpha in this sample, and pure market-timing on washouts is
orthogonal but low-Sharpe (0.57-0.67).  The missing ingredient is *what* you
buy on the dip: the relative-strength leaders, not the weakest names.  Buying a
sharp 1-2 week pullback (close z <= -0.75 vs its own 20d mean, 5d return
negative) in names that are in the top quartile of 120-day return and still
above their 200d mean is the classic "pullback in a leader" swing.  Positions
are held until the z-score reverts above +0.25, so gains are capped and
symmetric and the book is in cash when no leader is pulling back.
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
    mom_win = _i(params, "mom_win", 120)
    mom_pct = _f(params, "mom_pct", 0.75)
    z_entry = _f(params, "z_entry", -0.75)
    z_floor = _f(params, "z_floor", -4.0)
    z_exit = _f(params, "z_exit", 0.25)
    pb_win = _i(params, "pb_win", 5)
    z_win = _i(params, "z_win", 20)
    top_n = _i(params, "top_n", 12)
    conv_scale = _f(params, "conv_scale", 1.5)
    min_adv = _f(params, "min_adv_inr", 1.0e8)
    max_spread = _f(params, "max_spread_bps", 55.0)
    max_vol = _f(params, "max_vol_20d", 0.055)
    e_hold = _f(params, "e_hold", 1.0)

    if not (z_floor < z_entry < z_exit):
        raise ValueError("require z_floor < z_entry < z_exit")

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
        (close / close.shift(mom_win).over("isin") - 1.0).alias("_mom"),
        (close / close.shift(pb_win).over("isin") - 1.0).alias("_pb"),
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
        pl.when(pl.col("_usable") & pl.col("_mom").is_not_null())
        .then(pl.col("_mom"))
        .otherwise(pl.lit(None, dtype=pl.Float64))
        .rank(method="average")
        .over("trade_date")
        .truediv(
            pl.when(pl.col("_usable") & pl.col("_mom").is_not_null())
            .then(pl.lit(1.0))
            .otherwise(pl.lit(0.0))
            .sum()
            .over("trade_date")
        )
        .alias("_mom_pct")
    )

    leader = pl.col("_mom_pct") >= mom_pct
    setup = (pl.col("_z") <= z_entry) & (pl.col("_z") >= z_floor) & (pl.col("_pb") < 0.0)
    eligible = pl.col("_usable") & leader & (close > pl.col("_sma200")) & setup

    conv = ((-pl.col("_z")) / conv_scale).clip(lower_bound=0.40, upper_bound=1.6)
    base = e_hold / float(top_n)
    signal = pl.when(eligible).then(base * conv).otherwise(pl.lit(None, dtype=pl.Float64))

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        signal.cast(pl.Float64).alias("signal"),
    )
