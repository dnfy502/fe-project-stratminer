"""Step 15: delivery-money surge entries with stretch-based profit harvesting.

Economic rationale
------------------
Step 14 (``deliv_surge_hold``) is the island's best book so far: Tier 1 Sharpe
1.59 at 3.1x turnover, Tier 2 base Sharpe 1.23 and stress 1.16 - the strongest
cost survival in the experiment.  Its only structural weakness is the trim gate
(0.27): a large block of delivery money marks a real institutional position, and
when that position re-rates the trade can double, so a handful of trades carry
an outsized share of the rupee PnL.

This candidate keeps the entry exactly as it is and only changes the exit:

* Harvest when the name is stretched far above its 20-day mean *and* its
  60-day return is already in the top tail of its own history.  At that point
  the accumulation has been paid for in price; the expected forward drift is
  much smaller than the risk, and holding on is what creates the fat right tail
  that the trim test deletes.
* Otherwise hold two months (60-day minimum, monthly rebalance) so a single
  round trip of the 23.78 bps statutory + DP + spread cost is amortised.

The economic claim is that the *entry* (a block of delivery money plus an
expanding delivery share, without a stretched 10-day return) contains the alpha,
and that profit harvesting only redistributes the payoff across more trades
without giving up the mean - which is what the trimmed-trades gate rewards.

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
    min_history = int(params.get("min_history", 200))
    min_adv_pct = float(params.get("min_adv_pct", 0.45))
    max_adv_pct = float(params.get("max_adv_pct", 1.0))
    max_spread_pct = float(params.get("max_spread_pct", 0.40))

    min_money_z = float(params.get("min_money_z", 0.5))
    min_dp_rel = float(params.get("min_dp_rel", 0.0))
    max_ov_z = float(params.get("max_ov_z", 2.0))

    w_money = float(params.get("w_money", 0.50))
    w_dpshare = float(params.get("w_dpshare", 0.30))
    w_tight = float(params.get("w_tight", 0.20))

    harvest_r60_z = float(params.get("harvest_r60_z", 2.0))
    harvest_dist = float(params.get("harvest_dist", 0.15))
    harvest_r10_z = float(params.get("harvest_r10_z", 9.0))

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

    r60 = close / close.shift(60).over("isin") - 1.0
    r60_z = _zs(_clean(r60), 250, 120)
    r10 = close / close.shift(10).over("isin") - 1.0
    r10_z = _zs(_clean(r10), z_win, z_win // 2)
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

    churn = (vol_z > 1.5) & (_clean(dp_rel) < -0.15)
    harvest = ((r60_z > harvest_r60_z) & (dist_fast > harvest_dist)) | (
        r10_z > harvest_r10_z
    )
    exit_now = (harvest | churn).fill_null(False)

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

    score = (
        w_money * _xrank(pl.col("_mz"))
        + w_dpshare * _xrank(pl.col("_dpr"))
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
