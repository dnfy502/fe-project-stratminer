"""Step 5: multi-horizon trend agreement with an anti-extension sweet spot.

Economic rationale
------------------
Cross-sectionally, the *most* extended NSE winners are exactly the names whose
returns are driven by episodic repricing: they generate the fat right tail and
a weak median, which is what makes momentum fail the trim-top-trades gate.
Names where 60d, 120d and 200d momentum all agree - but which are not in the
top decile of 12-month extension - are in a durable, broadly-owned advance with
less crowded positioning.  Requiring the *weakest* of the three horizons to be
strong (a min-agreement score) filters one-off spikes, and the same-day
consistency of 21-day returns adds a further "earned trend" tilt.  The result
is a tighter forward return distribution whose median is positive, which is
what a per-trade information ratio needs.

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
    short_leg = _int(params, "short_leg", 60)
    mid_leg = _int(params, "mid_leg", 120)
    long_leg = _int(params, "long_leg", 200)
    up_leg = _int(params, "up_leg", 21)
    up_window = _int(params, "up_window", 252)
    vol_window = _int(params, "vol_window", 60)
    min_history = _int(params, "min_history", 260)

    ext_cap = _float(params, "ext_cap", 0.90)
    ext_floor = _float(params, "ext_floor", 0.25)

    w_agree = _float(params, "w_agree", 0.35)
    w_up = _float(params, "w_up", 0.25)
    w_lowvol = _float(params, "w_lowvol", 0.20)
    w_lowspread = _float(params, "w_lowspread", 0.20)

    frame = panel
    float_cols = [name for name, dt in frame.schema.items() if dt.is_float()]
    if float_cols:
        frame = frame.with_columns([pl.col(c).fill_nan(None) for c in float_cols])
    frame = frame.sort(["isin", "trade_date"])

    close = pl.col("adj_close")
    m_s = close / close.shift(short_leg).over("isin") - 1.0
    m_m = close / close.shift(mid_leg).over("isin") - 1.0
    m_l = close / close.shift(long_leg).over("isin") - 1.0
    leg = close / close.shift(up_leg).over("isin") - 1.0
    rvol = (
        pl.col("ret_1d")
        .rolling_std(window_size=vol_window, min_samples=vol_window)
        .over("isin")
    )

    ms_c, mm_c, ml_c, leg_c = _clean(m_s), _clean(m_m), _clean(m_l), _clean(leg)
    agree = pl.min_horizontal([ms_c, mm_c, ml_c])
    up_ind = (
        pl.when(leg_c.is_not_null())
        .then((leg_c > 0.0).cast(pl.Float64))
        .otherwise(None)
    )
    up_ratio = up_ind.rolling_mean(
        window_size=up_window, min_samples=up_window
    ).over("isin")

    ma_slow = close.rolling_mean(window_size=long_leg, min_samples=long_leg).over("isin")
    above_slow = _clean(close / ma_slow - 1.0)

    history = pl.col("trade_date").rank("dense").over("isin")
    tradable = pl.col("tradable_mask").cast(pl.Boolean, strict=False).fill_null(False)

    frame = frame.with_columns(
        _clean(rvol).alias("_rvol"),
        agree.alias("_agree"),
        mm_c.alias("_mm"),
        _clean(up_ratio).alias("_up"),
        _clean(pl.col("spread_proxy_bps")).alias("_spread"),
        above_slow.alias("_above"),
        (history > min_history).alias("_hist"),
    )

    ext_rank = (
        pl.col("_mm").rank(method="average").over("trade_date")
        / pl.col("_mm").count().over("trade_date")
    )

    frame = frame.with_columns(ext_rank.alias("_extr"))
    frame = frame.with_columns(
        (
            pl.col("tradable_mask").cast(pl.Boolean, strict=False).fill_null(False)
            & (pl.col("_hist"))
            & (pl.col("_above") > 0.0)
            & (pl.col("_agree") > 0.0)
            & (pl.col("_extr") <= ext_cap)
            & (pl.col("_extr") >= ext_floor)
            & pl.col("_up").is_not_null()
            & pl.col("_rvol").is_not_null()
            & (pl.col("_rvol") > _VOL_FLOOR)
            & pl.col("_spread").is_not_null()
            & (pl.col("turnover_lacs") > 0.0).fill_null(False)
        ).alias("_ok"),
    )

    ok = pl.col("_ok")
    score = (
        w_agree * _xrank(pl.when(ok).then(pl.col("_agree")))
        + w_up * _xrank(pl.when(ok).then(pl.col("_up")))
        + w_lowvol * _xrank(pl.when(ok).then(-pl.col("_rvol")))
        + w_lowspread * _xrank(pl.when(ok).then(-pl.col("_spread")))
    )

    gate = score.is_finite() & (score > 0.0) & ok

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        pl.when(gate).then(score).otherwise(None).cast(pl.Float64).alias("signal"),
    )
