"""Step 10: quiet institutional accumulation (delivery flow + low volatility).

Economic rationale
------------------
Price momentum in this 300-name liquid universe is driven by a small number of
episodic repricing events, which is precisely why the trimmed gate fails.
A different mechanism produces steady drift: genuine cash-market accumulation.
When the delivery percentage (share of volume actually taken for delivery)
rises versus its own baseline while realised volatility stays low, institutions
are absorbing supply quietly rather than chasing price.  Such names trend with
high signal-to-noise and their forward holding returns are tight around a
positive mean, which is what a per-position Sharpe needs.  The low-volatility
and low-spread ranks keep the book defensive and cheap to trade; a mild 120-day
price-trend rank only confirms the direction.

Causality: trailing rolling windows over ("isin"); same-day ranks over
("trade_date"); no future data.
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
    fast_n = _int(params, "deliv_fast", 20)
    base_n = _int(params, "deliv_base", 60)
    mom_leg = _int(params, "mom_leg", 120)
    ma_leg = _int(params, "ma_leg", 100)
    vol_window = _int(params, "vol_window", 60)
    min_history = _int(params, "min_history", 260)

    w_deliv = _float(params, "w_deliv", 0.40)
    w_lowvol = _float(params, "w_lowvol", 0.30)
    w_mom = _float(params, "w_mom", 0.20)
    w_lowspread = _float(params, "w_lowspread", 0.10)

    frame = panel
    float_cols = [name for name, dt in frame.schema.items() if dt.is_float()]
    if float_cols:
        frame = frame.with_columns([pl.col(c).fill_nan(None) for c in float_cols])
    frame = frame.sort(["isin", "trade_date"])

    deliv = pl.col("deliv_per").forward_fill().over("isin")
    fast = deliv.rolling_mean(window_size=fast_n, min_samples=fast_n).over("isin")
    base = deliv.rolling_mean(window_size=base_n, min_samples=base_n).over("isin")
    base_sd = deliv.rolling_std(window_size=base_n, min_samples=base_n).over("isin")
    deliv_z = (fast - base) / (base_sd + _EPS)

    close = pl.col("adj_close")
    mom = close / close.shift(mom_leg).over("isin") - 1.0
    ma = close.rolling_mean(window_size=ma_leg, min_samples=ma_leg).over("isin")
    above = close / ma - 1.0
    rvol = (
        pl.col("ret_1d")
        .rolling_std(window_size=vol_window, min_samples=vol_window)
        .over("isin")
    )
    history = pl.col("trade_date").rank("dense").over("isin")

    frame = frame.with_columns(
        _clean(deliv_z).alias("_dz"),
        _clean(mom).alias("_mom"),
        _clean(above).alias("_above"),
        _clean(rvol).alias("_rvol"),
        _clean(pl.col("spread_proxy_bps")).alias("_spr"),
        (history > min_history).alias("_hist"),
    )

    frame = frame.with_columns(
        (
            pl.col("tradable_mask").cast(pl.Boolean, strict=False).fill_null(False)
            & pl.col("_hist")
            & (pl.col("_mom") > 0.0)
            & (pl.col("_above") > 0.0)
            & (pl.col("_dz") > 0.0)
            & pl.col("_rvol").is_not_null()
            & (pl.col("_rvol") > _VOL_FLOOR)
        ).alias("_ok"),
    )

    ok = pl.col("_ok")
    score = (
        w_deliv * _xrank(pl.when(ok).then(pl.col("_dz")))
        + w_lowvol * _xrank(pl.when(ok).then(-pl.col("_rvol")))
        + w_mom * _xrank(pl.when(ok).then(pl.col("_mom")))
        + w_lowspread * _xrank(pl.when(ok).then(-pl.col("_spr").fill_null(1e6)))
    )

    gate = score.is_finite() & (score > 0.0) & ok

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        pl.when(gate).then(score).otherwise(None).cast(pl.Float64).alias("signal"),
    )
