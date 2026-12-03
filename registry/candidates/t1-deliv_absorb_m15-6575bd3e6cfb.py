"""Step 8: quiet absorption - delivery-share persistence in illiquid, tight names.

Genuinely different trigger from the surge book
-----------------------------------------------
`deliv_softflow` trades *one-day* delivery-money z-spikes.  Institutions that
are building a position slowly instead leave a different footprint: the
delivery share stays above its own one-year norm for weeks (persistence), the
delivery money drifts up relative to its own baseline (trend, not spike), and
the stock's *turnover does not expand* - the absorption happens quietly, so
there is no volume signature to chase.  Amihud illiquidity (|return| per rupee
traded) identifies the names where such quiet accumulation matters most, and a
tight spread gate keeps the execution cost of holding them acceptable.

This is a slow, low-turnover book (20d/120d ratios, 60d minimum hold), so its
trades only partially overlap with the event book; the two should combine into
a broader institutional-flow return stream rather than duplicating it.
"""

import math

import polars as pl

_EPS = 1e-9


def _xrank(expr):
    return expr.rank(method="average").over("trade_date") / expr.count().over(
        "trade_date"
    )


def _clean(expr):
    return pl.when(expr.is_finite()).then(expr).otherwise(None)


def generate_signals(panel, params):
    min_history = int(params.get("min_history", 240))
    min_adv_pct = float(params.get("min_adv_pct", 0.30))
    max_adv_pct = float(params.get("max_adv_pct", 0.95))
    max_spread_pct = float(params.get("max_spread_pct", 0.55))

    fast = int(params.get("fast_win", 20))
    slow = int(params.get("slow_win", 120))
    min_persist = float(params.get("min_persist", 0.04))
    min_money_ratio = float(params.get("min_money_ratio", 1.0))
    min_dp = float(params.get("min_dp", 0.30))
    max_ov_z = float(params.get("max_ov_z", 2.5))

    w_persist = float(params.get("w_persist", 0.34))
    w_money = float(params.get("w_money", 0.26))
    w_quiet = float(params.get("w_quiet", 0.18))
    w_amihud = float(params.get("w_amihud", 0.14))
    w_tight = float(params.get("w_tight", 0.08))

    frame = panel
    float_cols = [n for n, dt in frame.schema.items() if dt.is_float()]
    if float_cols:
        frame = frame.with_columns([pl.col(c).fill_nan(None) for c in float_cols])
    frame = frame.sort(["isin", "trade_date"])

    dp_raw = pl.col("deliv_per").cast(pl.Float64)
    med = frame.select(dp_raw.median()).item()
    scale = 100.0 if (med is not None and med > 1.5) else 1.0
    dp = (dp_raw / scale).clip(0.0, 1.0)
    dp = pl.when((pl.col("volume") > 0.0) & (pl.col("deliv_qty") > 0.0)).then(
        dp
    ).otherwise(None)

    px = pl.col("adj_close").cast(pl.Float64)
    dm = (pl.col("deliv_qty").cast(pl.Float64) * px).clip(lower_bound=1.0)
    to = pl.col("turnover_lacs").cast(pl.Float64).clip(lower_bound=1e-6)

    dp_fast = dp.rolling_mean(window_size=fast, min_samples=fast // 2).over("isin")
    dp_slow = dp.rolling_mean(window_size=slow, min_samples=slow // 2).over("isin")
    persist = _clean(dp_fast / (dp_slow + 1e-4) - 1.0).clip(-1.0, 3.0)

    dm_fast = dm.rolling_mean(window_size=fast, min_samples=fast // 2).over("isin")
    dm_slow = dm.rolling_mean(window_size=slow, min_samples=slow // 2).over("isin")
    money_ratio = _clean(dm_fast / (dm_slow + 1.0)).clip(0.1, 10.0)

    to_fast = to.rolling_mean(window_size=fast, min_samples=fast // 2).over("isin")
    to_slow = to.rolling_mean(window_size=slow, min_samples=slow // 2).over("isin")
    quiet = _clean(1.0 - to_fast / (to_slow + 1e-6)).clip(-1.0, 1.0)

    amihud = _clean(
        (pl.col("ret_1d").cast(pl.Float64).abs() / to)
        .rolling_mean(window_size=60, min_samples=30)
        .over("isin")
    ).log1p()

    ov = px / px.shift(20).over("isin") - 1.0
    ov_m = ov.rolling_mean(window_size=60, min_samples=30).over("isin")
    ov_s = ov.rolling_std(window_size=60, min_samples=30).over("isin")
    ov_z = _clean((ov - ov_m) / (ov_s + 1e-4)).clip(-4.0, 4.0)

    adv_pct = _xrank(pl.col("adv_20d_inr").cast(pl.Float64))
    spread_pct = _xrank(pl.col("spread_proxy_bps").cast(pl.Float64))
    vol_pct = _xrank(pl.col("vol_20d").cast(pl.Float64))

    history = pl.col("trade_date").rank("dense").over("isin")
    tradable = pl.col("tradable_mask").cast(pl.Boolean, strict=False).fill_null(False)
    unlocked = ~pl.col("limit_lock_mask").cast(pl.Boolean, strict=False).fill_null(False)

    eligible = (
        tradable
        & unlocked
        & (history > min_history)
        & dp_fast.is_not_null()
        & (dp_fast >= min_dp)
        & persist.is_not_null()
        & (persist >= min_persist)
        & money_ratio.is_not_null()
        & (money_ratio >= min_money_ratio)
        & amihud.is_not_null()
        & ov_z.is_not_null()
        & (ov_z <= max_ov_z)
        & (adv_pct > min_adv_pct).fill_null(False)
        & (adv_pct < max_adv_pct).fill_null(False)
        & (spread_pct < max_spread_pct).fill_null(False)
    )

    frame = frame.with_columns(
        _clean(persist).alias("_ps"),
        _clean(money_ratio).alias("_mr"),
        _clean(quiet).fill_null(0.0).alias("_q"),
        _clean(amihud).alias("_am"),
        _clean(spread_pct).alias("_spr"),
        _clean(vol_pct).alias("_vp"),
        eligible.alias("_elig"),
    )

    score = (
        w_persist * _xrank(pl.col("_ps"))
        + w_money * _xrank(pl.col("_mr"))
        + w_quiet * _xrank(pl.col("_q"))
        + w_amihud * _xrank(pl.col("_am"))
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
