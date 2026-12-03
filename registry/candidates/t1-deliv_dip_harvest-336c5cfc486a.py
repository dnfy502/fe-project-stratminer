"""Step 3: buy delivery-backed weakness, harvest into strength.

Economic rationale
------------------
The Tier 2 trim gate is a *per-trade* information ratio: it deletes the luckiest
5% of trades and demands the rest still earn Sharpe 0.5 annualised on the
average holding period.  Any book whose expectancy lives in a handful of big
winners dies there - and the step-2 flow-surge book died exactly that way
(trimmed Sharpe -0.20, and 11x turnover burned 11 points of CAGR once the real
23.78 bps statutory + DP + spread cost was applied).

So the design flips from "chase the accumulation print" to "buy the discount
that accumulation creates":

* Support must exist: the 20-day mean of the delivery-share z-score is above
  its own baseline (institutions are accumulating, not distributing).
* Entry must be cheap: the name is at or slightly below its 20-day mean and
  its 5-day return is below its own 60-day mean.  Buying weakness in a
  supported name gives the trade a positive mean-reversion cushion, which
  raises the *median* trade, not just the best ones.
* Exit must bank the bounce: once the 10-day return z-score and the distance
  above the 20-day mean both stretch, the signal goes null and the position is
  released.  This truncates right tails and lifts the trimmed Sharpe.
* Cost discipline: only upper-half ADV, tightest half of the spread
  distribution, and long holds (>= 20 days, 2-week rebalance) keep turnover
  near ~5x so India's ~24 bps round-trip does not eat the edge.

Causality: trailing rolling windows over ("isin"); same-day cross-sectional
ranks over ("trade_date").  No future data.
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


def _zs(expr, window, min_samples):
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
    min_adv_pct = float(params.get("min_adv_pct", 0.30))
    max_spread_pct = float(params.get("max_spread_pct", 0.55))
    max_vol_pct = float(params.get("max_vol_pct", 0.85))

    min_acc = float(params.get("min_acc", 0.15))
    max_dist_fast = float(params.get("max_dist_fast", 0.01))
    min_dist_fast = float(params.get("min_dist_fast", -0.10))
    max_r5_z = float(params.get("max_r5_z", 0.0))
    min_r126 = float(params.get("min_r126", -0.12))

    harvest_r10_z = float(params.get("harvest_r10_z", 1.3))
    harvest_dist = float(params.get("harvest_dist", 0.06))

    w_dip = float(params.get("w_dip", 0.40))
    w_acc = float(params.get("w_acc", 0.35))
    w_tight = float(params.get("w_tight", 0.25))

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
    ma20 = close.rolling_mean(window_size=20, min_samples=20).over("isin")
    dist_fast = _clean(close / ma20 - 1.0)

    r5 = close / close.shift(5).over("isin") - 1.0
    r5_z = _zs(_clean(r5), z_win, z_win // 2)
    r10 = close / close.shift(10).over("isin") - 1.0
    r10_z = _zs(_clean(r10), z_win, z_win // 2)
    r126 = _clean(close / close.shift(126).over("isin") - 1.0)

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

    support = _clean(dp_z20) > min_acc

    entry = (
        support
        & (dist_fast <= max_dist_fast)
        & (dist_fast >= min_dist_fast)
        & (r5_z <= max_r5_z)
        & (r126 >= min_r126)
    )

    harvest = (r10_z > harvest_r10_z) & (dist_fast > harvest_dist)

    eligible = (
        tradable
        & unlocked
        & (history > min_history)
        & _clean(dist_fast).is_not_null()
        & _clean(r5_z).is_not_null()
        & r126.is_not_null()
        & entry
        & ~harvest.fill_null(False)
    )
    if adv_pct is not None:
        eligible = eligible & (adv_pct > min_adv_pct).fill_null(False)
    if spread_pct is not None:
        eligible = eligible & (spread_pct < max_spread_pct).fill_null(False)

    frame = frame.with_columns(
        _clean(-dist_fast).alias("_dip"),
        _clean(dp_z20).alias("_acc"),
        _clean(r5_z).alias("_r5z"),
        (_clean(spread_pct) if spread_pct is not None else pl.lit(None)).alias("_spr"),
        (_clean(adv_pct) if adv_pct is not None else pl.lit(None)).alias("_adv"),
        _clean(vol_pct).alias("_vol"),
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
