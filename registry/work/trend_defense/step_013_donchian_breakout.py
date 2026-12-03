"""Step 13: Donchian breakout with a slow, volatility-scaled exit.

Economic rationale
------------------
A textbook medium-term breakout: enter when price closes within a hair of its
100-day high and the 100-day mean is rising, and let a wide slow exit (fall out
of the top-N ranking only when the breakout stalls, plus a long minimum hold)
carry the position.  Breakouts are the purest expression of "trend" and they
concentrate the book in names that are actually being repriced upward.  The
low-volatility and low-spread ranks are applied as tie-breakers so the basket
does not drift into illiquid micro-cap breakouts, and long minimum holds keep
turnover (and therefore the 23.8 bps delivery cost) near 2-4x per year.

Causality: trailing rolling highs over ("isin"); same-day ranks over
("trade_date").  The rolling maximum uses only past and current bars.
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
    break_leg = _int(params, "break_leg", 100)
    ma_leg = _int(params, "ma_leg", 100)
    vol_window = _int(params, "vol_window", 60)
    min_history = _int(params, "min_history", 130)
    near_high = _float(params, "near_high", 0.97)

    w_break = _float(params, "w_break", 0.55)
    w_lowvol = _float(params, "w_lowvol", 0.30)
    w_lowspread = _float(params, "w_lowspread", 0.15)

    frame = panel
    float_cols = [name for name, dt in frame.schema.items() if dt.is_float()]
    if float_cols:
        frame = frame.with_columns([pl.col(c).fill_nan(None) for c in float_cols])
    frame = frame.sort(["isin", "trade_date"])

    close = pl.col("adj_close")
    roll_high = pl.col("adj_high").rolling_max(
        window_size=break_leg, min_samples=break_leg
    ).over("isin")
    prox = _clean(close / roll_high)
    ma = close.rolling_mean(window_size=ma_leg, min_samples=ma_leg).over("isin")
    above = _clean(close / ma - 1.0)
    slope = _clean(ma / ma.shift(20).over("isin") - 1.0)
    rvol = _clean(
        pl.col("ret_1d")
        .rolling_std(window_size=vol_window, min_samples=vol_window)
        .over("isin")
    )
    spread = _clean(pl.col("spread_proxy_bps"))
    history = pl.col("trade_date").rank("dense").over("isin")

    frame = frame.with_columns(
        prox.alias("_prox"),
        above.alias("_above"),
        slope.alias("_slope"),
        rvol.alias("_rvol"),
        spread.alias("_spr"),
        (history > min_history).alias("_hist"),
    )

    frame = frame.with_columns(
        (
            pl.col("tradable_mask").cast(pl.Boolean, strict=False).fill_null(False)
            & pl.col("_hist")
            & (pl.col("_prox") >= near_high)
            & (pl.col("_above") > 0.0)
            & (pl.col("_slope") > 0.0)
            & pl.col("_rvol").is_not_null()
            & (pl.col("_rvol") > _VOL_FLOOR)
        ).alias("_ok"),
    )

    ok = pl.col("_ok")
    score = (
        w_break * _xrank(pl.when(ok).then(pl.col("_prox")))
        + w_lowvol * _xrank(pl.when(ok).then(-pl.col("_rvol")))
        + w_lowspread * _xrank(pl.when(ok).then(-pl.col("_spr").fill_null(1e6)))
    )

    gate = score.is_finite() & (score > 0.0) & ok

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        pl.when(gate).then(score).otherwise(None).cast(pl.Float64).alias("signal"),
    )
