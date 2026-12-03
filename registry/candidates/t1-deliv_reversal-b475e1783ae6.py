"""Step 6: delivery-supported short-horizon reversal (high win-rate trade engine).

Economic rationale
------------------
Both the island-1 trend books and my own long-hold cores fail the trim gate in
the same way: their expectancy is concentrated in a minority of trades because a
long holding period lets a few positions run while the rest merely drift.  The
trim test is a per-trade information ratio, so the fix is not a better long-run
story but a *higher win rate and smaller per-trade dispersion*.

NSE delivery data supports exactly that with a different mechanism.  In a name
where institutions are steadily accumulating (20-day mean delivery-share
z-score positive), a short-term oversold print is usually retail supply being
absorbed by that institutional bid.  Buying that print and selling the bounce a
few days later produces many small, similar, high-probability trades - the shape
the trimmed gate rewards - and it is a reversal signal, so it is structurally
unrelated to price trend books (which buy strength and hold).

Cost control is critical at this horizon: only names in the tightest third of
the Corwin-Schultz spread distribution and the upper half of ADV are eligible,
and the bounce exit fires as soon as the oversold condition is repaired, which
keeps the average holding period near two weeks.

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
    acc_win = int(params.get("acc_win", 20))
    min_history = int(params.get("min_history", 250))

    min_adv_pct = float(params.get("min_adv_pct", 0.40))
    max_spread_pct = float(params.get("max_spread_pct", 0.30))

    min_acc = float(params.get("min_acc", 0.0))
    dip_z = float(params.get("dip_z", -0.80))
    min_dist_slow = float(params.get("min_dist_slow", -0.06))

    min_r5_z = float(params.get("min_r5_z", 0.0))
    max_r10_z = float(params.get("max_r10_z", 1.0))

    w_dip = float(params.get("w_dip", 0.55))
    w_acc = float(params.get("w_acc", 0.30))
    w_tight = float(params.get("w_tight", 0.15))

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
    dp_z20 = dp_z.rolling_mean(window_size=acc_win, min_samples=acc_win // 2).over(
        "isin"
    )

    close = pl.col("adj_close").cast(pl.Float64)
    ma200 = close.rolling_mean(window_size=200, min_samples=120).over("isin")
    dist_slow = _clean(close / ma200 - 1.0)

    r5 = close / close.shift(5).over("isin") - 1.0
    r5_z = _zs(_clean(r5), z_win, z_win // 2)
    r10 = close / close.shift(10).over("isin") - 1.0
    r10_z = _zs(_clean(r10), z_win, z_win // 2)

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

    support_ok = _clean(dp_z20) > min_acc
    oversold = _clean(r5_z) < dip_z
    repaired = _clean(r5_z) > min_r5_z
    hot = _clean(r10_z) > max_r10_z
    exit_now = (repaired | hot).fill_null(False)

    eligible = (
        tradable
        & unlocked
        & (history > min_history)
        & support_ok.fill_null(False)
        & oversold.fill_null(False)
        & r5_z.is_not_null()
        & dist_slow.is_not_null()
        & (dist_slow > min_dist_slow)
        & ~exit_now
    )
    if adv_pct is not None:
        eligible = eligible & (adv_pct > min_adv_pct).fill_null(False)
    if spread_pct is not None:
        eligible = eligible & (spread_pct < max_spread_pct).fill_null(False)

    frame = frame.with_columns(
        _clean(-r5_z).alias("_dip"),
        _clean(dp_z20).alias("_acc"),
        (_clean(spread_pct) if spread_pct is not None else pl.lit(None)).alias("_spr"),
        eligible.alias("_elig"),
    )

    score = (
        w_dip * _xrank(pl.col("_dip"))
        + w_acc * _xrank(pl.col("_acc"))
        + w_tight * _xrank(-pl.col("_spr"))
    )

    keep = pl.col("_elig") & score.is_finite() & (score > 0.0)

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        pl.when(keep).then(score).otherwise(None).cast(pl.Float64).alias("signal"),
    )
