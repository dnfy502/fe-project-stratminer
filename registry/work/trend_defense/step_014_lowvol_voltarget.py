"""Step 14: the step-12 low-vol trend basket plus volatility-targeted cash.

Economic rationale
------------------
Step 12 (100-name low-vol trend basket, long holds) is the best all-weather
construction found so far: base cost Sharpe 1.43, flat 2022, 3.2x turnover.  Its
remaining weakness is that it is fully invested even when the tape is turbulent,
which inflates drawdown and drags the risk-adjusted return.  Scaling total
exposure by target_vol / current_universe_vol (computed from the same-day
cross-section of 60-day realised volatilities) trims exposure exactly when
position-level dispersion is highest - the same dispersion that inflates the
per-trade standard deviation the trim gate uses - and leaves the book fully
invested in calm, trending regimes.  `direct` weighting is required so that the
unused fraction stays in cash rather than being levered back into the basket.

Causality: trailing windows over ("isin"); same-day cross-sectional statistics
over ("trade_date"); no future data.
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
    min_history = _int(params, "min_history", 130)
    n_slots = _float(params, "n_slots", 100.0)
    target_vol = _float(params, "target_vol", 0.012)
    min_scale = _float(params, "min_scale", 0.45)

    w_lowvol = _float(params, "w_lowvol", 0.65)
    w_mom = _float(params, "w_mom", 0.35)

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
    history = pl.col("trade_date").rank("dense").over("isin")

    frame = frame.with_columns(
        above.alias("_above"),
        mom.alias("_mom"),
        rvol.alias("_rvol"),
        (history > min_history).alias("_hist"),
    )

    frame = frame.with_columns(
        (
            pl.col("tradable_mask").cast(pl.Boolean, strict=False).fill_null(False)
            & pl.col("_hist")
            & (pl.col("_above") > 0.0)
            & (pl.col("_mom") > 0.0)
            & pl.col("_rvol").is_not_null()
            & (pl.col("_rvol") > _VOL_FLOOR)
        ).alias("_ok"),
    )

    # same-day universe volatility regime -> exposure scale
    frame = frame.with_columns(
        pl.when(pl.col("_ok")).then(pl.col("_rvol")).otherwise(None).alias("_rvol_ok")
    )
    frame = frame.with_columns(
        pl.col("_rvol_ok").median().over("trade_date").alias("_vol_regime")
    )
    frame = frame.with_columns(
        (target_vol / pl.col("_vol_regime").fill_null(target_vol))
        .clip(lower_bound=min_scale, upper_bound=1.0)
        .alias("_scale")
    )

    ok = pl.col("_ok")
    score = (
        w_lowvol * _xrank(pl.when(ok).then(-pl.col("_rvol")))
        + w_mom * _xrank(pl.when(ok).then(pl.col("_mom")))
    )

    weight = (1.0 / n_slots) * pl.col("_scale") * (0.5 + 0.5 * score)
    gate = ok & weight.is_finite() & (weight > 0.0)

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        pl.when(gate).then(weight).otherwise(None).cast(pl.Float64).alias("signal"),
    )
