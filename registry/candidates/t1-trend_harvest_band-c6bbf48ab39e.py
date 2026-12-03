"""Step 11: trend harvest band - own the trend only while it is NOT extended.

Economic rationale
------------------
Every trimmed-gate failure in this island has the same shape: a handful of
multi-month multi-baggers carry the PnL, while the median trade is noise.  The
mechanism that fixes this is profit harvesting.  If a name is only held while
price sits inside a *band* above its 50-day mean (say 0% to 8%), then a position
is systematically sold into strength once it stretches, and the trade's upside
is bounded near the band width instead of depending on one huge repricing.  The
200-day trend filter and rising 100-day mean keep us on the right side of the
tape so the harvested trades are mostly winners, and the low-vol / low-spread
ranks keep the band members cheap and defensive.  Bounded winners plus a
bounded downside is exactly a tight per-trade return distribution, which is the
quantity the trim gate scores.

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
    band_ma = _int(params, "band_ma", 50)
    trend_ma = _int(params, "trend_ma", 200)
    mom_leg = _int(params, "mom_leg", 120)
    vol_window = _int(params, "vol_window", 60)
    min_history = _int(params, "min_history", 260)

    band_lo = _float(params, "band_lo", -0.02)
    band_hi = _float(params, "band_hi", 0.08)

    w_trend = _float(params, "w_trend", 0.40)
    w_band = _float(params, "w_band", 0.25)
    w_lowvol = _float(params, "w_lowvol", 0.25)
    w_lowspread = _float(params, "w_lowspread", 0.10)

    frame = panel
    float_cols = [name for name, dt in frame.schema.items() if dt.is_float()]
    if float_cols:
        frame = frame.with_columns([pl.col(c).fill_nan(None) for c in float_cols])
    frame = frame.sort(["isin", "trade_date"])

    close = pl.col("adj_close")
    ma_band = close.rolling_mean(window_size=band_ma, min_samples=band_ma).over("isin")
    ma_trend = close.rolling_mean(window_size=trend_ma, min_samples=trend_ma).over("isin")
    dist_band = _clean(close / ma_band - 1.0)
    above_trend = _clean(close / ma_trend - 1.0)
    mom = _clean(close / close.shift(mom_leg).over("isin") - 1.0)
    trend_slope = _clean(
        ma_trend / ma_trend.shift(20).over("isin") - 1.0
    )
    rvol = _clean(
        pl.col("ret_1d")
        .rolling_std(window_size=vol_window, min_samples=vol_window)
        .over("isin")
    )
    spread = _clean(pl.col("spread_proxy_bps"))
    history = pl.col("trade_date").rank("dense").over("isin")

    frame = frame.with_columns(
        dist_band.alias("_db"),
        above_trend.alias("_at"),
        mom.alias("_mom"),
        trend_slope.alias("_ts"),
        rvol.alias("_rvol"),
        spread.alias("_spr"),
        (history > min_history).alias("_hist"),
    )

    frame = frame.with_columns(
        (
            pl.col("tradable_mask").cast(pl.Boolean, strict=False).fill_null(False)
            & pl.col("_hist")
            & (pl.col("_at") > 0.0)
            & (pl.col("_ts") > 0.0)
            & (pl.col("_mom") > 0.0)
            & (pl.col("_db") >= band_lo)
            & (pl.col("_db") <= band_hi)
            & pl.col("_rvol").is_not_null()
            & (pl.col("_rvol") > _VOL_FLOOR)
        ).alias("_ok"),
    )

    ok = pl.col("_ok")
    score = (
        w_trend * _xrank(pl.when(ok).then(pl.col("_mom")))
        + w_band * _xrank(pl.when(ok).then(-pl.col("_db").abs()))
        + w_lowvol * _xrank(pl.when(ok).then(-pl.col("_rvol")))
        + w_lowspread * _xrank(pl.when(ok).then(-pl.col("_spr").fill_null(1e6)))
    )

    gate = score.is_finite() & (score > 0.0) & ok

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        pl.when(gate).then(score).otherwise(None).cast(pl.Float64).alias("signal"),
    )
