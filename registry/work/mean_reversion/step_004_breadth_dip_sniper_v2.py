"""Step 4: breadth-gated market dip sniper, materialised-column implementation.

Same economic hypothesis as step 3 (aggregate NSE dislocation reverts; size total
exposure from broad-universe breadth and hold cash when the market is
extended), but the signal pipeline is rebuilt as a sequence of materialised
`with_columns` steps so the cross-sectional breadth window is computed on a
plain column rather than on a nested window expression.

Steps 1-2 lesson: the 1-3 week *cross-sectional* reversal inside NSE 2020-2023
uptrends had negative alpha versus simply holding the basket (Tier 1 Sharpe
0.40 / 0.69 vs passive 1.25) and burnt 19x turnover, so the reversal edge must
be harvested at the aggregate/market level instead.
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
    b_lo = _f(params, "breadth_lo", 0.30)
    b_hi = _f(params, "breadth_hi", 0.60)
    e_min = _f(params, "e_min", 0.15)
    e_max = _f(params, "e_max", 1.0)
    top_n = _i(params, "top_n", 15)
    z_win = _i(params, "z_win", 20)
    trend_win = _i(params, "trend_win", 200)
    conv_scale = _f(params, "conv_scale", 1.5)
    min_adv = _f(params, "min_adv_inr", 1.0e8)
    max_spread = _f(params, "max_spread_bps", 60.0)
    max_vol = _f(params, "max_vol_20d", 0.055)
    sma_win = _i(params, "breadth_sma", 50)

    if not (b_lo < b_hi):
        raise ValueError("breadth_lo must be < breadth_hi")

    frame = panel
    float_cols = [n for n, dt in frame.schema.items() if dt.is_float()]
    if float_cols:
        frame = frame.with_columns([pl.col(c).fill_nan(None) for c in float_cols])
    frame = frame.sort(["isin", "trade_date"]).with_row_index("_row")

    close = pl.col("adj_close").cast(pl.Float64)
    frame = frame.with_columns(
        close.rolling_mean(window_size=sma_win, min_samples=sma_win).over("isin").alias("_sma_mkt"),
        close.rolling_mean(window_size=z_win, min_samples=z_win).over("isin").alias("_m20"),
        close.rolling_std(window_size=z_win, min_samples=z_win).over("isin").alias("_s20"),
        close.rolling_mean(window_size=trend_win, min_samples=trend_win).over("isin").alias("_sma200"),
    )
    frame = frame.with_columns(
        ((close - pl.col("_m20")) / (pl.col("_s20") + _EPS)).alias("_z"),
        (close > pl.col("_sma_mkt")).cast(pl.Float64).alias("_above"),
        (
            pl.col("tradable_mask").fill_null(False)
            & pl.col("limit_lock_mask").fill_null(False).not_()
            & (pl.col("adv_20d_inr") >= min_adv)
            & (pl.col("spread_proxy_bps") <= max_spread)
        ).alias("_usable"),
    )
    frame = frame.with_columns(
        pl.when(pl.col("_usable") & pl.col("_above").is_not_null())
        .then(pl.col("_above"))
        .otherwise(pl.lit(None, dtype=pl.Float64))
        .mean()
        .over("trade_date")
        .alias("_breadth")
    )
    frame = frame.with_columns(
        (
            (b_hi - pl.col("_breadth")) / (b_hi - b_lo)
        ).clip(lower_bound=0.0, upper_bound=1.0).alias("_frac")
    )
    frame = frame.with_columns(
        (e_min + (e_max - e_min) * pl.col("_frac")).alias("_exposure")
    )

    eligible = (
        pl.col("_usable")
        & (pl.col("vol_20d") <= max_vol)
        & (close > pl.col("_sma200"))
        & pl.col("_z").is_not_null()
        & pl.col("_exposure").is_not_null()
    )
    conv = ((-pl.col("_z")) / conv_scale).clip(lower_bound=0.25, upper_bound=1.4)
    signal = pl.when(eligible).then((pl.col("_exposure") / float(top_n)) * conv).otherwise(
        pl.lit(None, dtype=pl.Float64)
    )

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        signal.cast(pl.Float64).alias("signal"),
    )
