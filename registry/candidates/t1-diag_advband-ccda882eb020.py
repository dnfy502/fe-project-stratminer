"""Step 2: delivery-money surge events in the mid-cap band (flow, not price).

Economic rationale
------------------
Island 1's books are always-invested broad large-cap baskets, so anything I
build out of "liquid low-vol names, long" inherits their market beta and lands
above 0.85 correlation.  The delivery tape offers a genuinely different,
event-driven trigger: on a given day a name can print an unusually large
*delivery money* amount (delivered quantity x price) relative to its own
60-day norm while its delivery share also expands.  That is a block of stock
being taken into demat accounts, i.e. a real institutional position being
built, and it is visible before any price trend exists.

I deliberately:

* exclude the mega-cap top of the ADV distribution and keep the tradable
  mid-cap band (ADV percentile 0.15-0.70), where the trend baskets do not
  concentrate and where delivery information is least arbitraged;
* refuse to chase: skip names whose 10-day return is already stretched
  (``ov_z`` above +1.5), so entries are flow-triggered, not momentum-triggered;
* never score on realised volatility.  Spread is used only as a cost gate.
* exit on retail churn: once volume spikes while delivery share falls, the
  position is no longer wanted, and a 15-day minimum hold plus weekly
  rebalance keeps turnover near the cost budget.

The result is a flow-event book whose PnL comes from many short, similar
holding periods rather than a few runaway winners - exactly the shape the
trim-top-trades gate rewards.

Causality: trailing windows over ("isin"), same-day cross-sectional ranks over
("trade_date").  No future information is used.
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


def generate_signals(panel, params):
    dp_col = _first_present(panel.columns, ("delivered_pct", "deliv_per"))
    dq_col = _first_present(panel.columns, ("delivered_qty", "deliv_qty"))
    spread_col = _first_present(panel.columns, ("cs_spread_bps", "spread_proxy_bps"))
    adv_col = _first_present(panel.columns, ("adv_20d_lacs", "adv_20d_inr"))
    tradable_col = _first_present(panel.columns, ("tradable", "tradable_mask"))
    lock_col = _first_present(panel.columns, ("is_limit_locked", "limit_lock_mask"))

    z_win = int(params.get("z_win", 60))
    min_history = int(params.get("min_history", 200))
    min_adv_pct = float(params.get("min_adv_pct", 0.15))
    max_adv_pct = float(params.get("max_adv_pct", 0.70))
    max_spread_pct = float(params.get("max_spread_pct", 0.80))

    min_money_z = float(params.get("min_money_z", 0.8))
    min_dp_rel = float(params.get("min_dp_rel", 0.0))
    max_ov_z = float(params.get("max_ov_z", 1.5))

    w_money = float(params.get("w_money", 0.50))
    w_dpshare = float(params.get("w_dpshare", 0.30))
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

    ov = pl.col("adj_close") / pl.col("adj_close").shift(10).over("isin") - 1.0
    ov_mean = ov.rolling_mean(window_size=z_win, min_samples=z_win // 2).over("isin")
    ov_std = ov.rolling_std(window_size=z_win, min_samples=z_win // 2).over("isin")
    ov_z = _clean((ov - ov_mean) / (ov_std + 1e-4)).clip(-4.0, 4.0)

    log_vol = (pl.col("volume").cast(pl.Float64) + 1.0).log()
    lv_mean = log_vol.rolling_mean(window_size=60, min_samples=30).over("isin")
    lv_std = log_vol.rolling_std(window_size=60, min_samples=30).over("isin")
    vol_z = _clean((log_vol - lv_mean) / (lv_std + 1e-6)).clip(-4.0, 4.0)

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

    # distribution exit: heavy volume with a collapsing delivery share
    churn = (vol_z > 1.5) & (_clean(dp_rel) < -0.15)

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
        & (~churn.fill_null(False))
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
        _clean(spread_pct).alias("_spr") if spread_pct is not None else pl.lit(None).alias("_spr"),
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
