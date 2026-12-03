"""Step 7: broad mid-cap trend with soft (never hard) cross-sectional tilts.

Economic rationale
------------------
The trim gate is a per-position Sharpe test, invariant to holding period and to
how many names we hold.  What matters is whether the *typical* selected stock
has forward excess return relative to its own volatility.  In 2020-2023 NSE the
broad mid-cap part of the tape carried a large persistent drift while
concentrated large-cap or extended-momentum picks did not, so a wide equal-weight
basket of the trend-confirmed mid-cap segment should have a profitable median
trade and survive trimming the best 5%.

Design note: every cross-sectional preference (cheaper execution, less crowded
liquidity, lower realised vol) enters *softly* as a rank tilt rather than as a
hard percentile cut, so that a single missing microstructure value on a given
day can never empty the candidate set.

Causality: trailing windows over ("isin"); same-day ranks over ("trade_date").
"""

import polars as pl

_EPS = 1e-9
_VOL_FLOOR = 1e-4


def _float(params, key, default):
    return float(params.get(key, default))


def _int(params, key, default, minimum=2):
    value = int(params.get(key, default))
    if value < minimum:
        raise ValueError(f"{key} must be >= {minimum}, got {value}")
    return value


def _xrank(expr):
    return (
        expr.rank(method="average").over("trade_date")
        / expr.count().over("trade_date")
    )


def _clean(expr):
    return pl.when(expr.is_finite()).then(expr).otherwise(None)


def generate_signals(panel, params):
    mom_leg = _int(params, "mom_leg", 120)
    ma_leg = _int(params, "ma_leg", 200)
    vol_window = _int(params, "vol_window", 60)
    min_history = _int(params, "min_history", 260)

    w_mom = _float(params, "w_mom", 0.45)
    w_small = _float(params, "w_small", 0.25)
    w_lowvol = _float(params, "w_lowvol", 0.20)
    w_lowspread = _float(params, "w_lowspread", 0.10)

    frame = panel
    float_cols = [name for name, dt in frame.schema.items() if dt.is_float()]
    if float_cols:
        frame = frame.with_columns([pl.col(c).fill_nan(None) for c in float_cols])
    frame = frame.sort(["isin", "trade_date"])

    close = pl.col("adj_close")
    mom = close / close.shift(mom_leg).over("isin") - 1.0
    ma = close.rolling_mean(window_size=ma_leg, min_samples=ma_leg).over("isin")
    above = close / ma - 1.0
    rvol = (
        pl.col("ret_1d")
        .rolling_std(window_size=vol_window, min_samples=vol_window)
        .over("isin")
    )
    history = pl.col("trade_date").rank("dense").over("isin")

    frame = frame.with_columns(
        _clean(mom).alias("_mom"),
        _clean(above).alias("_above"),
        _clean(rvol).alias("_rvol"),
        _clean(pl.col("spread_proxy_bps")).alias("_spr"),
        _clean(pl.col("turnover_lacs")).alias("_liq"),
        (history > min_history).alias("_hist"),
    )

    frame = frame.with_columns(
        (
            pl.col("tradable_mask").cast(pl.Boolean, strict=False).fill_null(False)
            & pl.col("_hist")
            & (pl.col("_mom") > 0.0)
            & (pl.col("_above") > 0.0)
            & pl.col("_rvol").is_not_null()
            & (pl.col("_rvol") > _VOL_FLOOR)
        ).alias("_ok"),
    )

    ok = pl.col("_ok")
    score = (
        w_mom * _xrank(pl.when(ok).then(pl.col("_mom")))
        + w_small * _xrank(pl.when(ok).then(-pl.col("_liq").fill_null(0.0)))
        + w_lowvol * _xrank(pl.when(ok).then(-pl.col("_rvol")))
        + w_lowspread * _xrank(pl.when(ok).then(-pl.col("_spr").fill_null(1e6)))
    )

    gate = score.is_finite() & (score > 0.0) & ok

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        pl.when(gate).then(score).otherwise(None).cast(pl.Float64).alias("signal"),
    )
