"""Step 3: buy support inside a confirmed uptrend ("harvest the pullback").

Economic rationale
------------------
The trim-top-trades gate is really a per-trade information-ratio test: it asks
whether the *typical* trade makes money, not whether a handful do.  Classic
momentum fails it because its expectancy lives in a few multi-baggers.  Buying
a stock that is in a confirmed long-term uptrend (price above its 200-day mean,
positive 120-day return) only when it has pulled back to or slightly below its
50-day mean harvests the mean-reverting part of an uptrending path: entries are
at support rather than at extension, so the distribution of forward holding
returns is tighter and its mean is positive for the median trade.  Positions
are naturally sold as price stretches away from the 50-day mean again, which
mechanically banks gains instead of waiting for a single repricing event.

Low realised vol and a tight spread proxy complete the screen so each trade is
cheap to execute at NSE delivery costs.

Causality: trailing rolling windows over ("isin"); same-day cross-sectional
ranks over ("trade_date").  No future data.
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
    fast_ma = _int(params, "fast_ma", 50)
    slow_ma = _int(params, "slow_ma", 200)
    mom_window = _int(params, "mom_window", 120)
    vol_window = _int(params, "vol_window", 60)
    min_history = _int(params, "min_history", 260)

    max_dist_fast = _float(params, "max_dist_fast", 0.02)
    min_dist_slow = _float(params, "min_dist_slow", 0.0)

    w_trend = _float(params, "w_trend", 0.35)
    w_dip = _float(params, "w_dip", 0.35)
    w_lowvol = _float(params, "w_lowvol", 0.15)
    w_lowspread = _float(params, "w_lowspread", 0.15)

    frame = panel
    float_cols = [name for name, dt in frame.schema.items() if dt.is_float()]
    if float_cols:
        frame = frame.with_columns([pl.col(c).fill_nan(None) for c in float_cols])
    frame = frame.sort(["isin", "trade_date"])

    close = pl.col("adj_close")
    ma_fast = close.rolling_mean(window_size=fast_ma, min_samples=fast_ma).over("isin")
    ma_slow = close.rolling_mean(window_size=slow_ma, min_samples=slow_ma).over("isin")

    dist_fast = close / ma_fast - 1.0
    dist_slow = close / ma_slow - 1.0
    mom = close / close.shift(mom_window).over("isin") - 1.0
    ret_5 = close / close.shift(5).over("isin") - 1.0
    rvol = (
        pl.col("ret_1d")
        .rolling_std(window_size=vol_window, min_samples=vol_window)
        .over("isin")
    )

    history = pl.col("trade_date").rank("dense").over("isin")
    tradable = pl.col("tradable_mask").cast(pl.Boolean, strict=False).fill_null(False)

    df_c = _clean(dist_fast)
    ds_c = _clean(dist_slow)
    mom_c = _clean(mom)
    r5_c = _clean(ret_5)
    vol_c = _clean(rvol)
    spread_c = _clean(pl.col("spread_proxy_bps"))

    eligible = (
        tradable
        & (history > min_history)
        & (mom_c > 0.0)
        & (ds_c > min_dist_slow)
        & (df_c <= max_dist_fast)
        & (df_c > -0.15)
        & r5_c.is_not_null()
        & vol_c.is_not_null()
        & (vol_c > _VOL_FLOOR)
        & spread_c.is_not_null()
        & (pl.col("adv_20d_inr") > 0.0).fill_null(False)
    )

    frame = frame.with_columns(
        pl.when(eligible).then(mom_c).otherwise(None).alias("_t"),
        pl.when(eligible).then(-r5_c).otherwise(None).alias("_d"),
        pl.when(eligible).then(-vol_c).otherwise(None).alias("_v"),
        pl.when(eligible).then(-spread_c).otherwise(None).alias("_s"),
    )

    score = (
        w_trend * _xrank(pl.col("_t"))
        + w_dip * _xrank(pl.col("_d"))
        + w_lowvol * _xrank(pl.col("_v"))
        + w_lowspread * _xrank(pl.col("_s"))
    )

    gate = score.is_finite() & (score > 0.0) & tradable

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        pl.when(gate).then(score).otherwise(None).cast(pl.Float64).alias("signal"),
    )
