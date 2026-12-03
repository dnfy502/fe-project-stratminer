"""Step 10: delivery-conviction core with market-wide delivery-breadth cash gate.

Economic rationale
------------------
The step-4 core is my best risk-adjusted book (Tier 1 Sharpe 1.35, Tier 2 base
1.16, trimmed 0.31) but it is still ~0.89 correlated with the always-invested
low-volatility baskets of island 1, and it gave back most of its drawdown in
the two broad de-risking episodes of the sample.  Both problems have the same
cause: a long-only book is 100% exposed exactly when the whole tape is falling.

NSE delivery data gives a *market-level* risk gauge that island 1 does not use:
the breadth of genuine institutional accumulation across the universe.  When
the median name's delivery-share z-score is positive and the median 20-day
return is positive, institutions are accumulating into strength and the book
can be fully invested.  When accumulation breadth collapses or the median name
is falling, the delivery tape is telling us that supply is being distributed,
and the book should hold cash instead of beta.

The gate is continuous and applied to the target weights ("direct" weighting),
so exposure breathes between roughly 20% and 100% and the book is partly in cash
through most of the sample.  That is what breaks the correlation with
always-invested baskets, and it should also lift the per-trade information
ratio by avoiding entries into falling markets.

Selection stays delivery-driven: sustained delivery-share expansion, delivered
value rising versus its own norm, silent accumulation (price has not paid for it
yet), tight spreads and upper-half ADV.  Turnover stays low (monthly rebalance,
40-day minimum hold) because 24 bps statutory + DP + spread per round trip is
the binding constraint on this island.

Causality: trailing windows over ("isin"); all cross-sectional aggregates are
same-day over ("trade_date").  No future information.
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

    min_adv_pct = float(params.get("min_adv_pct", 0.50))
    max_spread_pct = float(params.get("max_spread_pct", 0.34))
    max_vol_pct = float(params.get("max_vol_pct", 0.90))
    min_acc = float(params.get("min_acc", 0.35))

    w_acc = float(params.get("w_acc", 0.40))
    w_silent = float(params.get("w_silent", 0.20))
    w_dv = float(params.get("w_dv", 0.20))
    w_tight = float(params.get("w_tight", 0.20))

    harvest_r10_z = float(params.get("harvest_r10_z", 2.2))
    harvest_dist = float(params.get("harvest_dist", 0.12))

    base_w = float(params.get("base_w", 0.030))
    span_w = float(params.get("span_w", 0.045))
    max_name_w = float(params.get("max_name_w", 0.10))

    breadth_lo = float(params.get("breadth_lo", 0.30))
    breadth_hi = float(params.get("breadth_hi", 0.55))
    trend_lo = float(params.get("trend_lo", -0.04))
    trend_hi = float(params.get("trend_hi", 0.00))
    gate_floor = float(params.get("gate_floor", 0.15))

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

    dv = (pl.col(dq_col).cast(pl.Float64) * pl.col("adj_close").cast(pl.Float64)).clip(
        lower_bound=1.0
    )
    log_dv = dv.log()
    dv_ratio = log_dv - log_dv.rolling_mean(
        window_size=z_win, min_samples=z_win // 2
    ).over("isin")
    dv_trend = dv_ratio.rolling_mean(
        window_size=acc_win, min_samples=acc_win // 2
    ).over("isin")

    close = pl.col("adj_close").cast(pl.Float64)
    r20 = _clean(close / close.shift(20).over("isin") - 1.0)
    r60 = _clean(close / close.shift(60).over("isin") - 1.0)
    r10 = close / close.shift(10).over("isin") - 1.0
    r10_z = _zs(_clean(r10), z_win, z_win // 2)
    ma20 = close.rolling_mean(window_size=20, min_samples=20).over("isin")
    dist_fast = _clean(close / ma20 - 1.0)

    log_vol = (pl.col("volume").cast(pl.Float64) + 1.0).log()
    vol_z = _zs(log_vol, 60, 30)

    adv_pct = _xrank(pl.col(adv_col).cast(pl.Float64)) if adv_col else None
    spread_pct = _xrank(pl.col(spread_col).cast(pl.Float64)) if spread_col else None
    vol_pct = _xrank(pl.col("vol_20d").cast(pl.Float64))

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

    silent = -r60.abs()
    churn = dp_z * vol_z
    harvest = (r10_z > harvest_r10_z) & (dist_fast > harvest_dist)

    eligible = (
        tradable
        & unlocked
        & (history > min_history)
        & dp_z20.is_not_null()
        & (dp_z20 > min_acc)
        & dv_trend.is_not_null()
        & r60.is_not_null()
        & ~harvest.fill_null(False)
    )
    if adv_pct is not None:
        eligible = eligible & (adv_pct > min_adv_pct).fill_null(False)
    if spread_pct is not None:
        eligible = eligible & (spread_pct < max_spread_pct).fill_null(False)
    eligible = eligible & (vol_pct < max_vol_pct).fill_null(False)

    frame = frame.with_columns(
        _clean(dp_z20).alias("_acc"),
        _clean(silent).alias("_silent"),
        _clean(dv_trend).alias("_dv"),
        (_clean(spread_pct) if spread_pct is not None else pl.lit(None)).alias("_spr"),
        _clean(churn).alias("_churn"),
        _clean(vol_pct).alias("_volp"),
        _clean(r20).alias("_r20"),
        eligible.alias("_elig"),
    )

    # market-wide delivery breadth: share of liquid names with positive
    # delivery accumulation, and the median 20-day return of the same set.
    liquid = pl.col("history") if False else (pl.col("_volp").is_not_null())
    frame = frame.with_columns(
        (
            pl.when(liquid & (pl.col("_acc") > 0.25))
            .then(1.0)
            .otherwise(0.0)
            .mean()
            .over("trade_date")
        ).alias("_breadth"),
        pl.col("_r20").median().over("trade_date").alias("_mret20"),
    )

    breadth_gate = (
        (pl.col("_breadth") - breadth_lo) / max(breadth_hi - breadth_lo, 1e-6)
    ).clip(0.0, 1.0)
    trend_gate = (
        (pl.col("_mret20") - trend_lo) / max(trend_hi - trend_lo, 1e-6)
    ).clip(0.0, 1.0)
    gate = (gate_floor + (1.0 - gate_floor) * breadth_gate * trend_gate).clip(
        0.0, 1.0
    )

    score = (
        w_acc * _xrank(pl.col("_acc"))
        + w_silent * _xrank(pl.col("_silent"))
        + w_dv * _xrank(pl.col("_dv"))
        + w_tight * _xrank(-pl.col("_spr"))
        - 0.10 * _xrank(pl.col("_churn"))
    )

    rank_pct = _xrank(score)
    target_w = gate * (base_w + span_w * rank_pct)

    keep = pl.col("_elig") & score.is_finite() & (score > 0.0)

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        pl.when(keep)
        .then(target_w.clip(0.0, max_name_w))
        .otherwise(None)
        .cast(pl.Float64)
        .alias("signal"),
    )
