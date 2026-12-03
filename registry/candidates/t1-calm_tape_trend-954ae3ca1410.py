"""Step 15: calm-tape trend - exclude names that just repriced.

Economic rationale
------------------
The trimmed gate's fat tail is made of positions that explode upward after
entry.  Those names are usually ones that had just gapped or limit-locked, i.e.
a repricing event had already begun when we bought.  A long-only medium-term
book cannot avoid the *upside* tail once it is in the name, but it can avoid the
population of names whose tape is already violent: require that no single day
in the last month moved more than 5%, that the name never limit-locked, and
that realised volatility is in the cheaper half of the cross-section.  The
result is a "calm tape" trend book whose forward holding returns cluster near a
modest positive mean - small winners, small losers, high hit rate - which is
the only shape that can keep a per-position Sharpe high after the best 5% of
trades are deleted.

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
    ma_leg = _int(params, "ma_leg", 100)
    mom_leg = _int(params, "mom_leg", 120)
    vol_window = _int(params, "vol_window", 60)
    calm_window = _int(params, "calm_window", 21)
    min_history = _int(params, "min_history", 130)
    max_gap = _float(params, "max_gap", 0.05)
    max_vol_pct = _float(params, "max_vol_pct", 0.55)

    w_lowvol = _float(params, "w_lowvol", 0.35)
    w_calm = _float(params, "w_calm", 0.30)
    w_mom = _float(params, "w_mom", 0.25)
    w_lowspread = _float(params, "w_lowspread", 0.10)

    frame = panel
    float_cols = [name for name, dt in frame.schema.items() if dt.is_float()]
    if float_cols:
        frame = frame.with_columns([pl.col(c).fill_nan(None) for c in float_cols])
    frame = frame.sort(["isin", "trade_date"])

    close = pl.col("adj_close")
    ma = close.rolling_mean(window_size=ma_leg, min_samples=ma_leg).over("isin")
    above = _clean(close / ma - 1.0)
    mom = _clean(close / close.shift(mom_leg).over("isin") - 1.0)
    rvol = _clean(
        pl.col("ret_1d")
        .rolling_std(window_size=vol_window, min_samples=vol_window)
        .over("isin")
    )
    abs_ret = pl.col("ret_1d").abs()
    max_abs = _clean(
        abs_ret.rolling_max(window_size=calm_window, min_samples=calm_window).over("isin")
    )
    mean_abs = _clean(
        abs_ret.rolling_mean(window_size=calm_window, min_samples=calm_window).over("isin")
    )
    locked = (
        pl.col("limit_lock_mask")
        .cast(pl.Boolean, strict=False)
        .fill_null(False)
        .cast(pl.Float64)
        .rolling_max(window_size=calm_window, min_samples=calm_window)
        .over("isin")
    )
    history = pl.col("trade_date").rank("dense").over("isin")

    frame = frame.with_columns(
        above.alias("_above"),
        mom.alias("_mom"),
        rvol.alias("_rvol"),
        max_abs.alias("_maxabs"),
        mean_abs.alias("_meanabs"),
        _clean(pl.col("spread_proxy_bps")).alias("_spr"),
        (history > min_history).alias("_hist"),
    )
    frame = frame.with_columns(
        (
            pl.col("_rvol").rank(method="average").over("trade_date")
            / pl.col("_rvol").count().over("trade_date")
        ).alias("_volpct")
    )

    frame = frame.with_columns(
        (
            pl.col("tradable_mask").cast(pl.Boolean, strict=False).fill_null(False)
            & pl.col("_hist")
            & (pl.col("_above") > 0.0)
            & (pl.col("_mom") > 0.0)
            & (pl.col("_maxabs") <= max_gap)
            & (pl.col("_volpct") <= max_vol_pct)
            & pl.col("_rvol").is_not_null()
            & (pl.col("_rvol") > _VOL_FLOOR)
            & (locked == 0.0)
        ).alias("_ok"),
    )

    ok = pl.col("_ok")
    score = (
        w_lowvol * _xrank(pl.when(ok).then(-pl.col("_rvol")))
        + w_calm * _xrank(pl.when(ok).then(-pl.col("_meanabs")))
        + w_mom * _xrank(pl.when(ok).then(pl.col("_mom")))
        + w_lowspread * _xrank(pl.when(ok).then(-pl.col("_spr").fill_null(1e6)))
    )

    gate = score.is_finite() & (score > 0.0) & ok

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        pl.when(gate).then(score).otherwise(None).cast(pl.Float64).alias("signal"),
    )
