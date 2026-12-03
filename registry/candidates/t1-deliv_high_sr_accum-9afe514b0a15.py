"""Step 13: high-consistency delivery accumulators (own-Sharpe persistence).

Economic rationale
------------------
The trimmed-trades gate deletes the top 5% of trades by rupee PnL and then asks
whether the *remaining* per-trade returns still have a positive information
ratio.  For a long-only equity book that ratio is essentially the average
single-name Sharpe of the positions taken, so the selection should favour names
whose own risk-adjusted drift is high and persistent - not names whose payoff
comes from one re-rating event.

Two ingredients, both causal:

* ``own_sharpe`` - trailing 250-day mean daily return divided by trailing
  250-day standard deviation, annualised.  It is the low-volatility / quality
  persistence anomaly measured directly in the currency the gate scores.
* delivery accumulation - the 20-day mean of a name's 60-day delivery-share
  z-score.  Institutional absorption of supply is what keeps a high-Sharpe name
  from mean-reverting: it means the marginal seller is being absorbed.

Delivered-value trend confirms the absorption is being *paid for* in cash rather
than being a bookkeeping artefact, and the Corwin-Schultz spread percentile keeps
the 24 bps round trip small.  Positions are held long (monthly rebalance, 40-day
minimum) so one round trip of cost is amortised over months of drift.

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
    sr_win = int(params.get("sr_win", 250))
    min_history = int(params.get("min_history", 260))

    min_adv_pct = float(params.get("min_adv_pct", 0.45))
    max_spread_pct = float(params.get("max_spread_pct", 0.40))
    max_vol_pct = float(params.get("max_vol_pct", 0.85))
    min_acc = float(params.get("min_acc", 0.25))
    min_own_sr = float(params.get("min_own_sr", 0.0))

    w_sr = float(params.get("w_sr", 0.45))
    w_acc = float(params.get("w_acc", 0.30))
    w_dv = float(params.get("w_dv", 0.10))
    w_tight = float(params.get("w_tight", 0.15))

    harvest_r10_z = float(params.get("harvest_r10_z", 2.5))
    harvest_dist = float(params.get("harvest_dist", 0.15))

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

    ret = pl.col("ret_1d").cast(pl.Float64).fill_null(0.0)
    sr_mean = ret.rolling_mean(window_size=sr_win, min_samples=sr_win // 2).over("isin")
    sr_std = ret.rolling_std(window_size=sr_win, min_samples=sr_win // 2).over("isin")
    own_sr = _clean(sr_mean / (sr_std + 1e-6) * 15.87).clip(-3.0, 4.0)

    close = pl.col("adj_close").cast(pl.Float64)
    r60 = _clean(close / close.shift(60).over("isin") - 1.0)
    r10 = close / close.shift(10).over("isin") - 1.0
    r10_z = _zs(_clean(r10), z_win, z_win // 2)
    ma20 = close.rolling_mean(window_size=20, min_samples=20).over("isin")
    dist_fast = _clean(close / ma20 - 1.0)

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

    harvest = (r10_z > harvest_r10_z) & (dist_fast > harvest_dist)

    eligible = (
        tradable
        & unlocked
        & (history > min_history)
        & own_sr.is_not_null()
        & (own_sr > min_own_sr)
        & dp_z20.is_not_null()
        & (dp_z20 > min_acc)
        & ~harvest.fill_null(False)
    )
    if adv_pct is not None:
        eligible = eligible & (adv_pct > min_adv_pct).fill_null(False)
    if spread_pct is not None:
        eligible = eligible & (spread_pct < max_spread_pct).fill_null(False)
    eligible = eligible & (vol_pct < max_vol_pct).fill_null(False)

    frame = frame.with_columns(
        _clean(own_sr).alias("_sr"),
        _clean(dp_z20).alias("_acc"),
        _clean(dv_trend).alias("_dv"),
        (_clean(spread_pct) if spread_pct is not None else pl.lit(None)).alias("_spr"),
        eligible.alias("_elig"),
    )

    score = (
        w_sr * _xrank(pl.col("_sr"))
        + w_acc * _xrank(pl.col("_acc"))
        + w_dv * _xrank(pl.col("_dv"))
        + w_tight * _xrank(-pl.col("_spr"))
    )

    keep = pl.col("_elig") & score.is_finite() & (score > 0.0)

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        pl.when(keep).then(score).otherwise(None).cast(pl.Float64).alias("signal"),
    )
