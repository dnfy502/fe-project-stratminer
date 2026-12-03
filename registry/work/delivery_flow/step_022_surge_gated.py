"""Step 22: delivery-surge book with distribution exits and breadth-scaled cash.

Economic rationale
------------------
The delivery-surge family is the first structure in this experiment to clear the
trim gate (0.63-0.73 across a plateau of the surprise threshold, base cost
Sharpe 1.34-1.44).  Two refinements are economically motivated rather than
curve-fitted:

1. **Distribution exit.**  A block of delivery money is only informative while
   the accumulation continues.  When volume spikes and the delivery *share*
   collapses (``dp_rel`` deeply negative), the same tape is telling us that the
   position is being distributed to retail.  Exiting there removes trades that
   would otherwise decay slowly, which tightens the per-trade distribution that
   the trim gate scores.

2. **Breadth-scaled cash.**  When only a handful of names print genuine
   delivery-money surges, the flow signal is idiosyncratic noise rather than a
   market-wide accumulation regime.  Scaling gross exposure with the breadth of
   surge activity holds partial cash exactly then, which reduces the book's beta
   to broad baskets - and correlation with the always-invested low-volatility
   books of island 1 - without giving up the entry alpha.

Weighting is ``direct``: the signal carries the target weight, so the book can
sit partially in cash.  Turnover stays near 3-4x a year (monthly rebalance,
60-day minimum hold) because the 23.78 bps statutory + DP + spread round trip is
the binding constraint.

Causality: trailing windows over ("isin"); same-day cross-sectional aggregates
over ("trade_date").  No future information.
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
    min_history = int(params.get("min_history", 200))
    min_adv_pct = float(params.get("min_adv_pct", 0.45))
    max_adv_pct = float(params.get("max_adv_pct", 1.0))
    max_spread_pct = float(params.get("max_spread_pct", 0.40))

    min_money_z = float(params.get("min_money_z", 0.7))
    min_dp_rel = float(params.get("min_dp_rel", 0.0))
    max_ov_z = float(params.get("max_ov_z", 2.0))

    churn_vol_z = float(params.get("churn_vol_z", 1.5))
    churn_dp_rel = float(params.get("churn_dp_rel", -0.15))
    collapse_dp_rel = float(params.get("collapse_dp_rel", -0.40))
    breakdown_dist = float(params.get("breakdown_dist", -0.99))

    w_money = float(params.get("w_money", 0.50))
    w_dpshare = float(params.get("w_dpshare", 0.30))
    w_tight = float(params.get("w_tight", 0.20))

    direct_mode = int(params.get("direct_mode", 1))
    base_w = float(params.get("base_w", 0.055))
    span_w = float(params.get("span_w", 0.055))
    max_name_w = float(params.get("max_name_w", 0.12))
    gate_floor = float(params.get("gate_floor", 0.35))
    breadth_lo = float(params.get("breadth_lo", 0.02))
    breadth_hi = float(params.get("breadth_hi", 0.10))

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

    dv = (pl.col(dq_col).cast(pl.Float64) * pl.col("adj_close").cast(pl.Float64)).clip(
        lower_bound=1.0
    )
    log_dv = dv.log()
    dv_mean = log_dv.rolling_mean(window_size=z_win, min_samples=z_win // 2).over(
        "isin"
    )
    dv_std = log_dv.rolling_std(window_size=z_win, min_samples=z_win // 2).over("isin")
    money_z = _clean((log_dv - dv_mean) / (dv_std + 1e-4)).clip(-4.0, 4.0)

    dp_mean = dp.rolling_mean(window_size=z_win, min_samples=z_win // 2).over("isin")
    dp_rel = _clean(dp / (dp_mean + 1e-4) - 1.0).clip(-1.0, 3.0)
    dp_disp = dp.rolling_mean(window_size=10, min_samples=5).over("isin")

    close = pl.col("adj_close").cast(pl.Float64)
    ov = close / close.shift(10).over("isin") - 1.0
    ov_z = _zs(_clean(ov), z_win, z_win // 2)
    ma20 = close.rolling_mean(window_size=20, min_samples=20).over("isin")
    dist_fast = _clean(close / ma20 - 1.0)

    log_vol = (pl.col("volume").cast(pl.Float64) + 1.0).log()
    vol_z = _zs(log_vol, 60, 30)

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

    churn = (vol_z > churn_vol_z) & (_clean(dp_rel) < churn_dp_rel)
    collapse = _clean(dp_rel) < collapse_dp_rel
    breakdown = (dist_fast < breakdown_dist) & (_clean(dp_rel) < 0.0)
    exit_now = (churn | collapse | breakdown).fill_null(False)

    eligible = (
        tradable
        & unlocked
        & (history > min_history)
        & money_z.is_not_null()
        & (money_z >= min_money_z)
        & dp_rel.is_not_null()
        & (dp_rel >= min_dp_rel)
        & dp_disp.is_not_null()
        & ov_z.is_not_null()
        & (ov_z <= max_ov_z)
        & ~exit_now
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
        _clean(money_z).alias("_mz"),
        _clean(dp_rel).alias("_dpr"),
        (_clean(spread_pct) if spread_pct is not None else pl.lit(None)).alias("_spr"),
        eligible.alias("_elig"),
    )

    breadth = (
        pl.when(pl.col("_elig"))
        .then(1.0)
        .otherwise(0.0)
        .mean()
        .over("trade_date")
    )
    frame = frame.with_columns(breadth.alias("_breadth"))

    score = (
        w_money * _xrank(pl.col("_mz"))
        + w_dpshare * _xrank(pl.col("_dpr"))
        + w_tight * _xrank(-pl.col("_spr"))
    )

    if direct_mode:
        gate = (
            gate_floor
            + (1.0 - gate_floor)
            * ((pl.col("_breadth") - breadth_lo) / max(breadth_hi - breadth_lo, 1e-6)).clip(
                0.0, 1.0
            )
        ).clip(0.0, 1.0)
        rank_pct = _xrank(score)
        signal = gate * (base_w + span_w * rank_pct)
        signal = signal.clip(0.0, max_name_w)
    else:
        signal = score

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        pl.when(pl.col("_elig") & score.is_finite())
        .then(signal)
        .otherwise(None)
        .cast(pl.Float64)
        .alias("signal"),
    )
