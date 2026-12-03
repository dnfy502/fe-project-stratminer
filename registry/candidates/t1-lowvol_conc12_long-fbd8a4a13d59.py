"""Step 12: broad low-volatility trend with deliberately long holds.

Economic rationale
------------------
Empirically in this sample the trimmed per-position metric rises with holding
period (passive 296-day holds score 0.228 versus ~0.12 for 55-day rotation),
because over long horizons the drift term dominates while dispersion only grows
with the square root of time.  It also rises with breadth, because a wide book
is not hostage to a few repricing events.  So the highest-trimmed construction
is: a *wide* (100-name) basket, tilted to the low-volatility end of the tape to
compress dispersion, gated on a slow 100-day trend so we do not own downtrends,
and rebalanced slowly so positions are held for many months and trading costs
stay near 1-2x per year.  The 6-month warm-up keeps 2020 H2 investable.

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
    min_history = _int(params, "min_history", 130)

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

    ok = pl.col("_ok")
    score = (
        w_lowvol * _xrank(pl.when(ok).then(-pl.col("_rvol")))
        + w_mom * _xrank(pl.when(ok).then(pl.col("_mom")))
    )

    gate = score.is_finite() & (score > 0.0) & ok

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        pl.when(gate).then(score).otherwise(None).cast(pl.Float64).alias("signal"),
    )
