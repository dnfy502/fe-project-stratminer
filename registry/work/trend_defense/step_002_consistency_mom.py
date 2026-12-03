"""Step 2: consistency momentum - sustained positive 21d windows + low vol.

Economic rationale
------------------
The trim-top-trades gate is a per-trade consistency test: if a strategy's PnL
sits in a handful of multi-baggers, removing them destroys the edge.  A name
that has posted a positive 21-day return in most of the last 252 trading days
has an *earned* uptrend - many small repeated gains rather than one repricing
event.  Such names also tend to be low-realised-volatility compounders, so the
dispersion of their forward holding-period returns is small relative to the
mean, which is exactly the per-trade information ratio the trimmed gate
rewards.  Requires long-term uptrend confirmation (price above the 200d mean of
adjusted close) and cheap execution (spread proxy).

Causality: trailing rolling windows over ("isin") only; same-day
cross-sectional ranks over ("trade_date").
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
    up_leg = _int(params, "up_leg", 21)
    up_window = _int(params, "up_window", 252)
    mom_window = _int(params, "mom_window", 120)
    ma_window = _int(params, "ma_window", 200)
    vol_window = _int(params, "vol_window", 60)
    min_history = _int(params, "min_history", 260)

    w_up = _float(params, "w_up", 0.40)
    w_lowvol = _float(params, "w_lowvol", 0.25)
    w_mom = _float(params, "w_mom", 0.20)
    w_lowspread = _float(params, "w_lowspread", 0.15)

    frame = panel
    float_cols = [name for name, dt in frame.schema.items() if dt.is_float()]
    if float_cols:
        frame = frame.with_columns([pl.col(c).fill_nan(None) for c in float_cols])
    frame = frame.sort(["isin", "trade_date"])

    close = pl.col("adj_close")

    leg = close / close.shift(up_leg).over("isin") - 1.0
    leg_c = _clean(leg)
    up_ind = (
        pl.when(leg_c.is_not_null())
        .then((leg_c > 0.0).cast(pl.Float64))
        .otherwise(None)
    )
    up_ratio = up_ind.rolling_mean(
        window_size=up_window, min_samples=up_window
    ).over("isin")

    mom = close / close.shift(mom_window).over("isin") - 1.0
    ma = close.rolling_mean(window_size=ma_window, min_samples=ma_window).over("isin")
    dist_ma = close / ma - 1.0
    rvol = (
        pl.col("ret_1d")
        .rolling_std(window_size=vol_window, min_samples=vol_window)
        .over("isin")
    )

    history = pl.col("trade_date").rank("dense").over("isin")
    tradable = pl.col("tradable_mask").cast(pl.Boolean, strict=False).fill_null(False)

    up_c = _clean(up_ratio)
    mom_c = _clean(mom)
    dma_c = _clean(dist_ma)
    vol_c = _clean(rvol)
    spread_c = _clean(pl.col("spread_proxy_bps"))

    eligible = (
        tradable
        & (history > min_history)
        & (mom_c > 0.0)
        & (dma_c > 0.0)
        & (up_c > 0.5)
        & vol_c.is_not_null()
        & (vol_c > _VOL_FLOOR)
        & spread_c.is_not_null()
    )

    frame = frame.with_columns(
        pl.when(eligible).then(up_c).otherwise(None).alias("_up"),
        pl.when(eligible).then(-vol_c).otherwise(None).alias("_lv"),
        pl.when(eligible).then(mom_c).otherwise(None).alias("_m"),
        pl.when(eligible).then(-spread_c).otherwise(None).alias("_s"),
    )

    score = (
        w_up * _xrank(pl.col("_up"))
        + w_lowvol * _xrank(pl.col("_lv"))
        + w_mom * _xrank(pl.col("_m"))
        + w_lowspread * _xrank(pl.col("_s"))
    )

    gate = score.is_finite() & (score > 0.0) & tradable

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        pl.when(gate).then(score).otherwise(None).cast(pl.Float64).alias("signal"),
    )
