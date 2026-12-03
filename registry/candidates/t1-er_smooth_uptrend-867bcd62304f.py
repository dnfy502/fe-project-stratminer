"""Step 1: Kaufman-style trend efficiency ratio ("frog in the pan") ranking.

Economic rationale
------------------
A medium-term winner whose advance is a smooth, low-noise path is far more
likely to keep grinding higher than one that jumped on a single news event.
Kaufman's efficiency ratio (net move / total absolute path length) measures
exactly that smoothness, and low downside semi-deviation plus a tight quoted
spread proxy screen out names whose "trend" is really fat-tailed lottery
behaviour.  Smooth, cheap-to-trade trends should therefore survive both the
23.8 bps delivery cost and the removal of the top 5% best trades, because the
return is earned steadily rather than in a handful of outliers.

Causality: only trailing rolling windows over ("isin") and same-day
cross-sectional ranks over ("trade_date"); no future information.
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
    eff_window = _int(params, "eff_window", 120)
    mom_window = _int(params, "mom_window", 130)
    dsd_window = _int(params, "dsd_window", 120)
    min_history = _int(params, "min_history", 220)

    w_eff = _float(params, "w_eff", 0.50)
    w_lowdsd = _float(params, "w_lowdsd", 0.25)
    w_lowspread = _float(params, "w_lowspread", 0.15)
    w_trend = _float(params, "w_trend", 0.10)

    frame = panel
    float_cols = [name for name, dt in frame.schema.items() if dt.is_float()]
    if float_cols:
        frame = frame.with_columns([pl.col(c).fill_nan(None) for c in float_cols])
    frame = frame.sort(["isin", "trade_date"])

    logp = pl.col("adj_close").log()
    net_move = logp - logp.shift(eff_window).over("isin")
    one_day = (logp - logp.shift(1).over("isin")).abs()
    path_len = one_day.rolling_sum(
        window_size=eff_window, min_samples=eff_window
    ).over("isin")
    efficiency = net_move / (path_len + _EPS)

    mom = pl.col("adj_close") / pl.col("adj_close").shift(mom_window).over("isin") - 1.0

    downside = pl.col("ret_1d").clip(upper_bound=0.0)
    dsd = (
        downside.pow(2.0)
        .rolling_mean(window_size=dsd_window, min_samples=dsd_window)
        .over("isin")
        .sqrt()
    )

    spread = pl.col("spread_proxy_bps")

    history = pl.col("trade_date").rank("dense").over("isin")
    tradable = pl.col("tradable_mask").cast(pl.Boolean, strict=False).fill_null(False)

    eff_c = _clean(efficiency)
    mom_c = _clean(mom)
    dsd_c = _clean(dsd)
    spread_c = _clean(spread)

    eligible = (
        tradable
        & (history > min_history)
        & (mom_c > 0.0)
        & (eff_c > 0.0)
        & dsd_c.is_not_null()
        & spread_c.is_not_null()
        & (pl.col("vol_20d") > _VOL_FLOOR).fill_null(False)
    )

    frame = frame.with_columns(
        pl.when(eligible).then(eff_c).otherwise(None).alias("_eff"),
        pl.when(eligible).then(-dsd_c).otherwise(None).alias("_dsd"),
        pl.when(eligible).then(-spread_c).otherwise(None).alias("_spr"),
        pl.when(eligible).then(mom_c).otherwise(None).alias("_mom"),
    )

    score = (
        w_eff * _xrank(pl.col("_eff"))
        + w_lowdsd * _xrank(pl.col("_dsd"))
        + w_lowspread * _xrank(pl.col("_spr"))
        + w_trend * _xrank(pl.col("_mom"))
    )

    gate = score.is_finite() & (score > 0.0) & tradable

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        pl.when(gate).then(score).otherwise(None).cast(pl.Float64).alias("signal"),
    )
