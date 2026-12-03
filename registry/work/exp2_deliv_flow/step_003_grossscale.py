"""Step 3: explicit target weights (direct) with regime gross-scaling.

The baseline's -34% COVID drawdown is a *gross exposure* problem: 97% invested
in high-beta delivery blocks through March 2020.  Instead of hard eligibility
flips (Step 1: 8.7x turnover) this candidate emits explicit target weights so
the book can scale its gross down smoothly when the market is in a deep
drawdown, and back up when it repairs - staying invested (>= 0.60 gross) but
carrying less crash beta.

Signal = target weight.  Top-k names by delivery score receive
``gross / k`` each, where ``gross`` falls from 1.0 to ``gross_floor`` as the
equal-weight market index moves from ``stress_lo`` below its 60-day high to
``stress_hi``.  Stress is smoothed over 10 sessions for stability.
"""

import polars as pl

_EPS = 1e-9


def _xrank(expr):
    return expr.rank(method="average").over("trade_date") / expr.count().over(
        "trade_date"
    )


def _clean(expr):
    return pl.when(expr.is_finite()).then(expr).otherwise(None)


def generate_signals(panel, params):
    z_win = int(params.get("z_win", 60))
    min_history = int(params.get("min_history", 240))
    min_adv_pct = float(params.get("min_adv_pct", 0.35))
    max_adv_pct = float(params.get("max_adv_pct", 0.95))
    max_spread_pct = float(params.get("max_spread_pct", 0.65))

    min_money_z = float(params.get("min_money_z", 0.6))
    min_dp_rel = float(params.get("min_dp_rel", 0.0))
    max_ov_z = float(params.get("max_ov_z", 2.0))

    w_money = float(params.get("w_money", 0.36))
    w_dpshare = float(params.get("w_dpshare", 0.22))
    w_flow = float(params.get("w_flow", 0.20))
    w_tight = float(params.get("w_tight", 0.10))
    w_lowvol = float(params.get("w_lowvol", 0.12))

    top_k = int(params.get("top_k", 14))
    gross_floor = float(params.get("gross_floor", 0.60))
    stress_lo = float(params.get("stress_lo", 0.04))
    stress_hi = float(params.get("stress_hi", 0.12))
    smooth = int(params.get("stress_smooth", 10))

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
    rng = (pl.col("adj_high") - pl.col("adj_low")).cast(pl.Float64)
    clv = pl.when(rng > _EPS).then(
        ((px - pl.col("adj_low").cast(pl.Float64)) / rng).clip(0.0, 1.0)
    ).otherwise(0.5)
    signed = dm * (2.0 * clv - 1.0)

    f_win = int(params.get("flow_win", 20))
    s_sum = signed.rolling_sum(window_size=f_win, min_samples=f_win // 2).over("isin")
    d_sum = dm.rolling_sum(window_size=f_win, min_samples=f_win // 2).over("isin")
    flow_bal = _clean(s_sum / (d_sum + 1.0)).clip(-1.0, 1.0)

    log_dm = dm.log()
    dm_mean = log_dm.rolling_mean(window_size=z_win, min_samples=z_win // 2).over("isin")
    dm_std = log_dm.rolling_std(window_size=z_win, min_samples=z_win // 2).over("isin")
    money_z = _clean((log_dm - dm_mean) / (dm_std + 1e-4)).clip(-4.0, 4.0)

    dp_mean = dp.rolling_mean(window_size=z_win, min_samples=z_win // 2).over("isin")
    dp_rel = _clean(dp / (dp_mean + 1e-4) - 1.0).clip(-1.0, 3.0)

    ov = px / px.shift(10).over("isin") - 1.0
    ov_m = ov.rolling_mean(window_size=z_win, min_samples=z_win // 2).over("isin")
    ov_s = ov.rolling_std(window_size=z_win, min_samples=z_win // 2).over("isin")
    ov_z = _clean((ov - ov_m) / (ov_s + 1e-4)).clip(-4.0, 4.0)

    adv_pct = _xrank(pl.col("adv_20d_inr").cast(pl.Float64))
    spread_pct = _xrank(pl.col("spread_proxy_bps").cast(pl.Float64))
    vol_pct = _xrank(pl.col("vol_20d").cast(pl.Float64))

    mkt = frame.group_by("trade_date").agg(
        pl.col("ret_1d").cast(pl.Float64).mean().alias("_mret"),
    ).sort("trade_date")
    mkt = mkt.with_columns(
        pl.col("_mret").fill_null(0.0).log1p().cum_sum().alias("_mcum")
    )
    mkt = mkt.with_columns(
        (
            pl.col("_mcum")
            - pl.col("_mcum").rolling_max(window_size=60, min_samples=30)
        ).alias("_mdd")
    )
    mkt = mkt.with_columns(
        ((pl.col("_mdd") + stress_lo) / (stress_hi - stress_lo)).clip(0.0, 1.0)
        .fill_null(0.0)
        .rolling_mean(window_size=smooth, min_samples=max(1, smooth // 2))
        .alias("_stress")
    ).select(pl.col("trade_date"), pl.col("_stress"))
    frame = frame.join(mkt, on="trade_date", how="left")

    stress = pl.col("_stress").fill_null(0.0)
    gross = (1.0 - (1.0 - gross_floor) * stress).clip(gross_floor, 1.0)

    history = pl.col("trade_date").rank("dense").over("isin")
    tradable = pl.col("tradable_mask").cast(pl.Boolean, strict=False).fill_null(False)
    unlocked = ~pl.col("limit_lock_mask").cast(pl.Boolean, strict=False).fill_null(False)

    eligible = (
        tradable
        & unlocked
        & (history > min_history)
        & money_z.is_not_null()
        & (money_z >= min_money_z)
        & dp_rel.is_not_null()
        & (dp_rel >= min_dp_rel)
        & ov_z.is_not_null()
        & (ov_z <= max_ov_z)
        & (adv_pct > min_adv_pct).fill_null(False)
        & (adv_pct < max_adv_pct).fill_null(False)
        & (spread_pct < max_spread_pct).fill_null(False)
    )

    frame = frame.with_columns(
        _clean(money_z).alias("_mz"),
        _clean(dp_rel).alias("_dpr"),
        _clean(flow_bal).alias("_fb"),
        _clean(spread_pct).alias("_spr"),
        _clean(vol_pct).alias("_vp"),
        eligible.alias("_elig"),
    )

    score = (
        w_money * _xrank(pl.col("_mz"))
        + w_dpshare * _xrank(pl.col("_dpr"))
        + w_flow * _xrank(pl.col("_fb").fill_null(0.0))
        + w_tight * _xrank(-pl.col("_spr"))
        + w_lowvol * _xrank(-pl.col("_vp"))
    )

    frame = frame.with_columns(
        pl.when(pl.col("_elig") & score.is_finite())
        .then(score)
        .otherwise(None)
        .alias("_score")
    )
    rank = pl.col("_score").rank("ordinal", descending=True).over("trade_date")

    weight = (gross / float(top_k)).clip(0.01, 0.90)

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        pl.when((rank <= top_k) & pl.col("_score").is_not_null())
        .then(weight)
        .otherwise(None)
        .cast(pl.Float64)
        .alias("signal"),
    )
