"""Step 32: delayed delivery-surge entry (does the accumulation edge persist?).

Economic rationale
------------------
The fortnightly/monthly delivery-surge book passes every strategy-level gate,
but its entry is same-day: it buys the session the block prints.  Two questions
matter for both robustness and diversification:

1. Is the edge a one-day microstructure artefact, or does the institutional
   position keep being built for weeks afterwards?  If the drift persists, a
   *lagged* entry captures a slower, cheaper-to-trade version of the same idea
   and produces a different trade population (hence lower correlation with the
   same-day book).
2. A lagged entry is also the honest test of implementability: real allocation
   decisions are made at a weekly/monthly meeting, not on the tape.

The condition is therefore "a delivery-money block printed ``lag`` sessions ago,
the delivery share is still expanding today, and the price has not already run"
(``ov_z`` below the cap).  Everything else - tight-spread liquid names, monthly
rebalance, 60-day minimum hold - is unchanged so the cost arithmetic is identical
to the flagship book.

Causality: all shift/rolling operations are non-negative and trailing over
("isin"); cross-sectional ranks are same-day over ("trade_date").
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
    lag = int(params.get("lag", 10))
    min_history = int(params.get("min_history", 200))
    min_adv_pct = float(params.get("min_adv_pct", 0.45))
    max_adv_pct = float(params.get("max_adv_pct", 1.0))
    max_spread_pct = float(params.get("max_spread_pct", 0.40))

    min_money_z = float(params.get("min_money_z", 0.7))
    min_dp_rel = float(params.get("min_dp_rel", 0.0))
    max_ov_z = float(params.get("max_ov_z", 2.0))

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
    money_z_lag = money_z.shift(lag).over("isin")

    dp_mean = dp.rolling_mean(window_size=z_win, min_samples=z_win // 2).over("isin")
    dp_rel = _clean(dp / (dp_mean + 1e-4) - 1.0).clip(-1.0, 3.0)

    close = pl.col("adj_close").cast(pl.Float64)
    ov = close / close.shift(10).over("isin") - 1.0
    ov_z = _zs(_clean(ov), z_win, z_win // 2)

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

    eligible = (
        tradable
        & unlocked
        & (history > min_history)
        & money_z_lag.is_not_null()
        & (money_z_lag >= min_money_z)
        & dp_rel.is_not_null()
        & (dp_rel >= min_dp_rel)
        & ov_z.is_not_null()
        & (ov_z <= max_ov_z)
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
        _clean(money_z_lag).alias("_mz"),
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
