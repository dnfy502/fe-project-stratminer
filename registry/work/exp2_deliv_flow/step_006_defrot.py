"""Step 6: defensive rotation inside the delivery-flow cohort (selection, not cash).

Diagnosis from steps 2-5
------------------------
The delivery-flow edge is real (Step 2: base Sharpe 1.47, 10/10 gates) but the
cohort carries ~1.2 beta into March 2020.  Gross-exposure brakes failed for a
structural reason: trailing-vol / drawdown triggers only confirm a crash *after*
the first leg, so the book de-risks into the trough and then misses the
rebound (Step 5: CAGR 22% vs 31%, drawdown unchanged).  Timing the market with
a monthly decision cannot work on a 4-week crash.

What does work without market timing is changing *which* delivery-flow names
are held.  When cross-sectional volatility is elevated (median vol_20d relative
to its own one-year median), the score rotates hard toward the low-volatility /
low-beta quartile of the surging names: institutional absorption in a calm,
tightly-traded name is a different, lower-beta exposure than absorption in a
high-beta momentum name.  The book stays fully invested (no cash hiding), the
rotation is a ranking change, so it costs at most one rebalance per regime.

A gross brake remains but is deliberately rare: it only engages when the
equal-weight market is >15% below its 60-day high (COVID-type dislocation), and
even then holds 60% gross.
"""

import math

import polars as pl

_EPS = 1e-9
_ANN = 252.0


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

    w_money = float(params.get("w_money", 0.34))
    w_dpshare = float(params.get("w_dpshare", 0.20))
    w_flow = float(params.get("w_flow", 0.24))
    w_tight = float(params.get("w_tight", 0.08))
    w_lowvol = float(params.get("w_lowvol", 0.14))
    def_tilt = float(params.get("def_tilt", 0.55))

    top_k = int(params.get("top_k", 14))
    weight_mode = str(params.get("weight_mode", "equal"))
    max_w = float(params.get("max_w", 0.10))
    inv_vol_pow = float(params.get("inv_vol_pow", 1.0))
    rho = float(params.get("avg_corr", 0.35))
    target_vol = float(params.get("target_vol", 0.99))
    vt_floor = float(params.get("vt_floor", 0.50))

    dd_floor = float(params.get("dd_floor", 0.60))
    stress_lo = float(params.get("stress_lo", 0.06))
    stress_hi = float(params.get("stress_hi", 0.15))
    stress_smooth = int(params.get("stress_smooth", 5))
    gross_min = float(params.get("gross_min", 0.20))

    max_vol_pct = float(params.get("max_vol_pct", 1.0))
    ma_win = int(params.get("ma_win", 50))
    trend_gross = float(params.get("trend_gross", 1.0))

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

    # --- market state: drawdown + relative volatility ----------------------
    mkt = frame.group_by("trade_date").agg(
        pl.col("ret_1d").cast(pl.Float64).mean().alias("_mret"),
        pl.col("vol_20d").cast(pl.Float64).median().alias("_mvol"),
    ).sort("trade_date")
    mkt = mkt.with_columns(
        pl.col("_mret").fill_null(0.0).log1p().cum_sum().alias("_mcum")
    )
    mkt = mkt.with_columns(
        (
            pl.col("_mcum")
            - pl.col("_mcum").rolling_max(window_size=60, min_samples=30)
        ).alias("_mdd"),
        pl.col("_mvol").rolling_median(window_size=250, min_samples=60).alias("_mvol_med"),
    )
    mkt = mkt.with_columns(
        (pl.col("_mcum") > pl.col("_mcum").rolling_mean(window_size=ma_win, min_samples=ma_win // 2))
        .cast(pl.Float64)
        .rolling_mean(window_size=3, min_samples=1)
        .alias("_trend"),
    )
    mkt = mkt.with_columns(
        ((pl.col("_mdd") + stress_lo) / (stress_hi - stress_lo))
        .clip(0.0, 1.0)
        .fill_null(0.0)
        .rolling_mean(
            window_size=stress_smooth, min_samples=max(1, stress_smooth // 2)
        )
        .alias("_stress"),
        _clean(pl.col("_mvol") / (pl.col("_mvol_med") + 1e-9))
        .clip(0.5, 3.0)
        .alias("_volratio"),
    ).select(
        pl.col("trade_date"),
        pl.col("_stress"),
        pl.col("_volratio"),
        pl.col("_trend"),
    )
    frame = frame.join(mkt, on="trade_date", how="left")

    stress = pl.col("_stress").fill_null(0.0)
    vol_ratio = pl.col("_volratio").fill_null(1.0)
    trend = pl.col("_trend").fill_null(1.0)
    # 0 at normal vol (<=1.1x 1y median), 1 at >=1.8x
    tilt = ((vol_ratio - 1.1) / 0.7).clip(0.0, 1.0)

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
        & (pl.col("vol_20d") > 0.0).fill_null(False)
        & (vol_pct <= max_vol_pct).fill_null(False)
    )

    frame = frame.with_columns(
        _clean(money_z).alias("_mz"),
        _clean(dp_rel).alias("_dpr"),
        _clean(flow_bal).alias("_fb"),
        _clean(spread_pct).alias("_spr"),
        _clean(vol_pct).alias("_vp"),
        pl.col("vol_20d").cast(pl.Float64).alias("_vol"),
        stress.alias("_st"),
        tilt.alias("_tilt"),
        eligible.alias("_elig"),
    )

    lv = _xrank(-pl.col("_vp"))
    score = (
        w_money * _xrank(pl.col("_mz"))
        + w_dpshare * _xrank(pl.col("_dpr"))
        + w_flow * _xrank(pl.col("_fb").fill_null(0.0))
        + w_tight * _xrank(-pl.col("_spr"))
        + w_lowvol * lv
        + def_tilt * pl.col("_tilt") * lv
    )

    frame = frame.with_columns(
        pl.when(pl.col("_elig") & score.is_finite())
        .then(score)
        .otherwise(None)
        .alias("_score")
    )
    rank = pl.col("_score").rank("ordinal", descending=True).over("trade_date")
    sel = (rank <= top_k) & pl.col("_score").is_not_null()

    frame = frame.with_columns(sel.alias("_sel"))
    n_sel = pl.col("_sel").cast(pl.Float64).sum().over("trade_date")
    med_vol = (
        pl.when(pl.col("_sel")).then(pl.col("_vol")).otherwise(None).median().over(
            "trade_date"
        )
    )
    safe_n = n_sel.clip(1.0)
    book_vol = med_vol * math.sqrt(_ANN) * (
        (1.0 / safe_n) + (1.0 - 1.0 / safe_n) * rho
    ).sqrt()
    gross_vt = _clean(target_vol / (book_vol + 1e-6)).clip(vt_floor, 1.0).fill_null(
        1.0
    )
    gross = (gross_vt * (1.0 - (1.0 - dd_floor) * stress)).clip(gross_min, 1.0)
    gross = (gross * (trend_gross + (1.0 - trend_gross) * trend)).clip(gross_min, 1.0)

    if weight_mode == "equal":
        raw_w = pl.when(pl.col("_sel")).then(gross / safe_n).otherwise(None)
    else:
        inv = pl.when(pl.col("_sel")).then(
            (1.0 / (pl.col("_vol").clip(1e-4) + 5e-4)) ** inv_vol_pow
        ).otherwise(None)
        frame = frame.with_columns(inv.alias("_inv"))
        inv_sum = pl.col("_inv").sum().over("trade_date")
        raw_w = pl.col("_inv") / (inv_sum + 1e-9) * gross
    capped = raw_w.clip(0.004, max_w)
    w_scaled = (capped / (capped.sum().over("trade_date") + 1e-9) * gross).clip(
        0.004, max_w
    )

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        pl.when(pl.col("_sel")).then(w_scaled).otherwise(None).cast(pl.Float64).alias(
            "signal"
        ),
    )
