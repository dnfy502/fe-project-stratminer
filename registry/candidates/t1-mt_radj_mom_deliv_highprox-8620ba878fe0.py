"""Step 1 candidate: risk-adjusted medium-term momentum confirmed by 52w-high
proximity and NSE delivery-percentage accumulation, penalised by realised vol.

Economic rationale (NSE cash equity, ~24 bps round-trip delivery cost):
Medium-term (≈6 month) winners that are also trading near their 52-week high and
attracting genuine cash accumulation (high delivery %) tend to persist, while
high-realised-volatility names drag risk-adjusted returns.  Blending cross-
sectional percentile ranks of these four weakly-correlated signals should lift
net Sharpe and cut turnover-driven cost bleed versus raw momentum.

Causality contract
------------------
* panel sorted by (isin, trade_date); NaN unified to null on every float column;
* all time-series ops are non-negative shifts or trailing rolling windows
  applied with .over("isin");
* all cross-sectional ranking is .over("trade_date") (same-day only);
* ineligible / untradable / non-positive rows return null ("no opinion").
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
    """Cross-sectional percentile rank in (0, 1] within each trade_date."""
    return expr.rank(method="average").over("trade_date") / expr.count().over("trade_date")


def generate_signals(panel, params):
    lookback = _int(params, "lookback", 120)
    skip = _int(params, "skip", 10, minimum=1)
    high_window = _int(params, "high_window", 252)
    deliv_fast = _int(params, "deliv_fast", 20)
    deliv_base = _int(params, "deliv_base", 60)
    min_history = _int(params, "min_history", 260)

    w_mom = _float(params, "w_mom", 0.45)
    w_high = _float(params, "w_high", 0.25)
    w_deliv = _float(params, "w_deliv", 0.20)
    w_lowvol = _float(params, "w_lowvol", 0.10)

    if skip >= lookback:
        raise ValueError("skip must be smaller than lookback")

    # --- normalise missingness exactly as the library does -----------------
    frame = panel
    float_cols = [name for name, dt in frame.schema.items() if dt.is_float()]
    if float_cols:
        frame = frame.with_columns([pl.col(c).fill_nan(None) for c in float_cols])
    frame = frame.sort(["isin", "trade_date"])

    close = pl.col("adj_close")

    # --- causal raw signals -------------------------------------------------
    mom = close.shift(skip).over("isin") / close.shift(lookback).over("isin") - 1.0
    rolling_high = pl.col("adj_high").rolling_max(
        window_size=high_window, min_samples=high_window
    ).over("isin")
    high_prox = close / rolling_high

    deliv = pl.col("deliv_per").forward_fill().over("isin")
    fast_mean = deliv.rolling_mean(window_size=deliv_fast, min_samples=deliv_fast).over("isin")
    base_mean = deliv.rolling_mean(window_size=deliv_base, min_samples=deliv_base).over("isin")
    base_std = deliv.rolling_std(window_size=deliv_base, min_samples=deliv_base).over("isin")
    deliv_z = (fast_mean - base_mean) / (base_std + _EPS)

    inv_vol = 1.0 / pl.col("vol_20d").clip(lower_bound=_VOL_FLOOR)

    # backfill-safe bar count: dense rank of date within each ISIN
    history = pl.col("trade_date").rank("dense").over("isin")
    tradable = pl.col("tradable_mask").cast(pl.Boolean, strict=False).fill_null(False)

    def _clean(expr):
        return pl.when(expr.is_finite()).then(expr).otherwise(None)

    mom_c = _clean(mom)
    high_c = _clean(high_prox)
    deliv_c = _clean(deliv_z)
    invvol_c = _clean(inv_vol)

    eligible = (
        tradable
        & (history > min_history)
        & (mom_c > 0.0)
        & high_c.is_not_null()
        & deliv_c.is_not_null()
        & invvol_c.is_not_null()
    )

    # rank only among eligible names so ranks are not diluted by untradable rows
    frame = frame.with_columns(
        pl.when(eligible).then(mom_c).otherwise(None).alias("_m"),
        pl.when(eligible).then(high_c).otherwise(None).alias("_h"),
        pl.when(eligible).then(deliv_c).otherwise(None).alias("_d"),
        pl.when(eligible).then(invvol_c).otherwise(None).alias("_v"),
    )

    score = (
        w_mom * _xrank(pl.col("_m"))
        + w_high * _xrank(pl.col("_h"))
        + w_deliv * _xrank(pl.col("_d"))
        + w_lowvol * _xrank(pl.col("_v"))
    )
    gate = score.is_finite() & (score > 0.0) & tradable

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        pl.when(gate).then(score).otherwise(None).cast(pl.Float64).alias("signal"),
    )
