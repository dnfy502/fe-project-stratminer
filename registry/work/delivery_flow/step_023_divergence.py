"""Step 23: silent-accumulation divergence book (delivery money up while price is flat or down).

Economic rationale
------------------
The delivery-surge book buys the *day* the institutional block prints, which is
why it works but also why it concentrates in mega-caps and correlates with
broad baskets.  A structurally different way to use the same data is to buy
*after* the fact, on the divergence: over the last 20 sessions delivered value
rose while the price did not.  That combination is the clearest public evidence
of a large buyer absorbing supply at a fixed price, and because the price has
not moved yet the trade is not a momentum trade - it is positioned *before* the
re-rating rather than during it.

The score ranks:

* ``dv_div`` - 20-day change in log delivered value minus 20-day price return
  (accumulation that has not been paid for in price),
* ``dp_persist`` - 20-day mean of the delivery-share z-score (the absorption is
  persistent, not a one-day artefact),
* ``tight`` - low Corwin-Schultz spread percentile, because a 20-day divergence
  trade needs cheap execution and a long hold.

A mild floor requires the name not to be in freefall (60-day return above a
threshold) so the divergence is absorption, not a value trap, and the exit
releases the position once the 10-day return z-score is stretched (the
divergence has resolved upward).

Cost discipline: monthly rebalance, 60-day minimum hold, turnover near 3x.

Causality: trailing windows over ("isin"); same-day cross-sectional ranks over
("trade_date").  No future information.
"""

import polars as pl

_EPS = 1e-9


def _first_present(columns, names):
    for name in names:
        if name in columns:
            return name
    return None


def _xrank(expr):
    return expr.rank(method="average").over("trade_date") / expr.count().over(
        "trade_date"
    )


def _clean(expr):
    return pl.when(expr.is_finite()).then(expr).otherwise(None)


def _zs(expr, window=60, min_samples=30):
    mean = expr.rolling_mean(window_size=window, min_samples=min_samples).over("isin")
    std = expr.rolling_std(window_size=window, min_samples=min_samples).over("isin")
    return _clean((expr - mean) / (std + 1e-6)).clip(-4.0, 4.0)


def generate_signals(panel, params):
    dp_col = _first_present(panel.columns, ("delivered_pct", "deliv_per"))
    dq_col = _first_present(panel.columns, ("delivered_qty", "deliv_qty"))
    spread_col = _first_present(panel.columns, ("cs_spread_bps", "spread_proxy_bps"))
    adv_col = _first_present(panel.columns, ("adv_20d_lacs", "adv_20d_inr"))
    tradable_col = _first_present(panel.columns, ("tradable", "tradable_mask"))
    lock_col = _first_present(panel.columns, ("is_limit_locked", "limit_lock_mask"))

    z_win = int(params.get("z_win", 60))
    div_win = int(params.get("div_win", 20))
    min_history = int(params.get("min_history", 250))
    min_adv_pct = float(params.get("min_adv_pct", 0.45))
    max_adv_pct = float(params.get("max_adv_pct", 1.0))
    max_spread_pct = float(params.get("max_spread_pct", 0.45))

    min_div = float(params.get("min_div", 0.0))
    min_acc = float(params.get("min_acc", 0.0))
    min_r60 = float(params.get("min_r60", -0.20))
    max_r20 = float(params.get("max_r20", 0.10))

    harvest_r10_z = float(params.get("harvest_r10_z", 1.8))
    harvest_dist = float(params.get("harvest_dist", 0.08))

    w_div = float(params.get("w_div", 0.50))
    w_acc = float(params.get("w_acc", 0.30))
    w_tight = float(params.get("w_tight", 0.20))

    frame = panel
    float_cols = [name for name, dt in frame.schema.items() if dt.is_float()]
    if float_cols:
        frame = frame.with_columns([pl.col(c).fill_nan(None) for c in float_cols])
    frame = frame.sort(["isin", "trade_date"])

    dp_raw = pl.col(dp_col).cast(pl.Float64)
    median_dp = frame.select(dp_raw.median()).item()
    scale = 100.0 if (median_dp is not None and median_dp > 1.5) else 1.0
    dp = (dp_raw / scale).clip(0.0, 1.0)
    dp = pl.when((pl.col("volume") > 0.0) & (pl.col(dq_col) > 0.0)).then(dp).otherwise(
        None
    )

    dp_z = _zs(dp, z_win, z_win // 2)
    dp_persist = dp_z.rolling_mean(window_size=20, min_samples=10).over("isin")

    dv = (pl.col(dq_col).cast(pl.Float64) * pl.col("adj_close").cast(pl.Float64)).clip(
        lower_bound=1.0
    )
    log_dv = dv.log()
    dv_chg = log_dv - log_dv.shift(div_win).over("isin")

    close = pl.col("adj_close").cast(pl.Float64)
    r_div = close / close.shift(div_win).over("isin") - 1.0
    dv_div = _clean(dv_chg - r_div.log1p()).clip(-2.0, 3.0)

    r60 = _clean(close / close.shift(60).over("isin") - 1.0)
    r20 = _clean(close / close.shift(20).over("isin") - 1.0)
    r10 = close / close.shift(10).over("isin") - 1.0
    r10_z = _zs(_clean(r10), z_win, z_win // 2)
    ma20 = close.rolling_mean(window_size=20, min_samples=20).over("isin")
    dist_fast = _clean(close / ma20 - 1.0)

    adv_pct = _xrank(pl.col(adv_col).cast(pl.Float64)) if adv_col else None
    spread_pct = _xrank(pl.col(spread_col).cast(pl.Float64)) if spread_col else None

    history = pl.col("trade_date").rank("dense").over("isin")
    tradable = (
        pl.col(tradable_col).cast(pl.Boolean, strict=False).fill_null(False)
        if tradable_col
        else pl.lit(True)
    )
    unlocked = (
        ~pl.col(lock_col).cast(pl.Boolean, strict=False).fill_null(False)
        if lock_col
        else pl.lit(True)
    )

    harvest = (r10_z > harvest_r10_z) & (dist_fast > harvest_dist)

    eligible = (
        tradable
        & unlocked
        & (history > min_history)
        & dv_div.is_not_null()
        & (dv_div >= min_div)
        & dp_persist.is_not_null()
        & (dp_persist >= min_acc)
        & r60.is_not_null()
        & (r60 >= min_r60)
        & r20.is_not_null()
        & (r20 <= max_r20)
        & ~harvest.fill_null(False)
    )
    if adv_pct is not None:
        eligible = (
            eligible
            & (adv_pct > min_adv_pct).fill_null(False)
            & (adv_pct < max_adv_pct).fill_null(False)
        )
    if spread_pct is not None:
        eligible = eligible & (spread_pct < max_spread_pct).fill_null(False)

    frame = frame.with_columns(
        _clean(dv_div).alias("_div"),
        _clean(dp_persist).alias("_acc"),
        (_clean(spread_pct) if spread_pct is not None else pl.lit(None)).alias("_spr"),
        eligible.alias("_elig"),
    )

    score = (
        w_div * _xrank(pl.col("_div"))
        + w_acc * _xrank(pl.col("_acc"))
        + w_tight * _xrank(-pl.col("_spr"))
    )

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        pl.when(pl.col("_elig") & score.is_finite())
        .then(score)
        .otherwise(None)
        .cast(pl.Float64)
        .alias("signal"),
    )
