"""Step 4: low-volatility compounders in a slow uptrend.

Economic rationale
------------------
Per-trade information ratio is approximately the selected stock's own forward
Sharpe over the holding period.  A high-beta momentum flyer has huge forward
dispersion, so even when the portfolio Sharpe looks fine the *typical* trade is
noise.  Low-realised-volatility names with a slow, persistent uptrend (price
above both the 50d and 200d means, positive 200d return) are the opposite: a
standalone Sharpe near 1 means a median 60-day trade earns several percent
against ~7% dispersion, which is what the trim-top-trades gate rewards.  This
is the classic low-volatility / quality anomaly on NSE cash equities, and the
stable membership keeps annual turnover and delivery costs low.

Causality: trailing rolling windows over ("isin"); same-day cross-sectional
ranks over ("trade_date").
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
    ma_fast = _int(params, "ma_fast", 50)
    ma_slow = _int(params, "ma_slow", 200)
    mom_window = _int(params, "mom_window", 200)
    vol_window = _int(params, "vol_window", 60)
    min_history = _int(params, "min_history", 260)
    vol_pct_cap = _float(params, "vol_pct_cap", 0.50)

    w_lowvol = _float(params, "w_lowvol", 0.50)
    w_mom = _float(params, "w_mom", 0.20)
    w_slope = _float(params, "w_slope", 0.15)
    w_lowspread = _float(params, "w_lowspread", 0.15)

    frame = panel
    float_cols = [name for name, dt in frame.schema.items() if dt.is_float()]
    if float_cols:
        frame = frame.with_columns([pl.col(c).fill_nan(None) for c in float_cols])
    frame = frame.sort(["isin", "trade_date"])

    close = pl.col("adj_close")
    ma_f = close.rolling_mean(window_size=ma_fast, min_samples=ma_fast).over("isin")
    ma_s = close.rolling_mean(window_size=ma_slow, min_samples=ma_slow).over("isin")
    mom = close / close.shift(mom_window).over("isin") - 1.0
    rvol = (
        pl.col("ret_1d")
        .rolling_std(window_size=vol_window, min_samples=vol_window)
        .over("isin")
    )
    # slow trend slope: 100d change normalised by 100d realised vol
    slope = (close / close.shift(100).over("isin") - 1.0) / (
        rvol * (100.0 ** 0.5) + _EPS
    )

    history = pl.col("trade_date").rank("dense").over("isin")
    tradable = pl.col("tradable_mask").cast(pl.Boolean, strict=False).fill_null(False)

    mom_c = _clean(mom)
    slope_c = _clean(slope)
    spread_c = _clean(pl.col("spread_proxy_bps"))
    above_fast = _clean(close / ma_f - 1.0)
    above_slow = _clean(close / ma_s - 1.0)

    # materialise realised vol before any cross-sectional window op
    frame = frame.with_columns(_clean(rvol).alias("_rvol"))
    rvol_c = pl.col("_rvol")

    vol_pct = (
        rvol_c.rank(method="average").over("trade_date")
        / rvol_c.count().over("trade_date")
    )

    eligible = (
        tradable
        & (history > min_history)
        & (mom_c > 0.0)
        & (above_fast > 0.0)
        & (above_slow > 0.0)
        & rvol_c.is_not_null()
        & (rvol_c > _VOL_FLOOR)
        & (vol_pct <= vol_pct_cap)
        & slope_c.is_not_null()
        & spread_c.is_not_null()
        & (pl.col("turnover_lacs") > 0.0).fill_null(False)
    )

    frame = frame.with_columns(
        pl.when(eligible).then(-rvol_c).otherwise(None).alias("_v"),
        pl.when(eligible).then(mom_c).otherwise(None).alias("_m"),
        pl.when(eligible).then(slope_c).otherwise(None).alias("_sl"),
        pl.when(eligible).then(-spread_c).otherwise(None).alias("_s"),
    )

    score = (
        w_lowvol * _xrank(pl.col("_v"))
        + w_mom * _xrank(pl.col("_m"))
        + w_slope * _xrank(pl.col("_sl"))
        + w_lowspread * _xrank(pl.col("_s"))
    )

    gate = score.is_finite() & (score > 0.0) & tradable

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        pl.when(gate).then(score).otherwise(None).cast(pl.Float64).alias("signal"),
    )
