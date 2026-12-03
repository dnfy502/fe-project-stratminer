"""Step 7: low-beta delivery accumulation (structural defence, no timing).

Evidence so far
---------------
* Signed-CLV flow tilt (Step 2): base 1.47, 10/10 gates, but -32% COVID DD
  because the cohort is high-beta.
* Gross brakes / vol targeting (Steps 3-5): DD barely moved; trailing vol only
  confirms a crash after the first leg.
* Price-trend brake (Step 6): DD improved to -23% but 2022 turned negative,
  turnover went to 5.2x and trimmed Sharpe collapsed to 0.31 - timing costs
  breadth, which is exactly what the trim gate punishes.

Therefore the defence must be *structural*: change how much beta each unit of
delivery flow carries, permanently.  A stock-level beta to the equal-weight
market is estimated causally (120-day covariance / variance of the same-day
cross-sectional market return).  Names above ``beta_cap`` are excluded, and the
score prefers low-beta absorption.  No date-based switching, no cash timing:
the book stays invested and broad, so the trim gate keeps working.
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

    beta_win = int(params.get("beta_win", 120))
    beta_cap = float(params.get("beta_cap", 1.10))
    semivol_win = int(params.get("semivol_win", 60))

    w_money = float(params.get("w_money", 0.32))
    w_dpshare = float(params.get("w_dpshare", 0.18))
    w_flow = float(params.get("w_flow", 0.24))
    w_tight = float(params.get("w_tight", 0.08))
    w_lowvol = float(params.get("w_lowvol", 0.10))
    w_lowbeta = float(params.get("w_lowbeta", 0.22))
    w_semivol = float(params.get("w_semivol", 0.06))

    top_k = int(params.get("top_k", 14))
    weight_mode = str(params.get("weight_mode", "equal"))
    max_w = float(params.get("max_w", 0.09))
    inv_vol_pow = float(params.get("inv_vol_pow", 1.0))
    rho = float(params.get("avg_corr", 0.35))
    target_vol = float(params.get("target_vol", 0.99))
    vt_floor = float(params.get("vt_floor", 0.55))

    trend_gross = float(params.get("trend_gross", 1.0))
    ma_win = int(params.get("ma_win", 100))
    dd_floor = float(params.get("dd_floor", 1.0))
    stress_lo = float(params.get("stress_lo", 0.10))
    stress_hi = float(params.get("stress_hi", 0.20))
    gross_min = float(params.get("gross_min", 0.25))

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

    ret = pl.col("ret_1d").cast(pl.Float64)
    ov = px / px.shift(10).over("isin") - 1.0
    ov_m = ov.rolling_mean(window_size=z_win, min_samples=z_win // 2).over("isin")
    ov_s = ov.rolling_std(window_size=z_win, min_samples=z_win // 2).over("isin")
    ov_z = _clean((ov - ov_m) / (ov_s + 1e-4)).clip(-4.0, 4.0)

    adv_pct = _xrank(pl.col("adv_20d_inr").cast(pl.Float64))
    spread_pct = _xrank(pl.col("spread_proxy_bps").cast(pl.Float64))
    vol_pct = _xrank(pl.col("vol_20d").cast(pl.Float64))

    # --- causal stock beta to the equal-weight market ----------------------
    mkt = frame.group_by("trade_date").agg(
        ret.mean().alias("_mret"),
        pl.col("vol_20d").cast(pl.Float64).median().alias("_mvol"),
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
        (pl.col("_mcum") > pl.col("_mcum").rolling_mean(window_size=ma_win, min_samples=ma_win // 2))
        .cast(pl.Float64)
        .rolling_mean(window_size=3, min_samples=1)
        .alias("_trend"),
        ((pl.col("_mdd") + stress_lo) / (stress_hi - stress_lo))
        .clip(0.0, 1.0)
        .fill_null(0.0)
        .alias("_stress"),
    ).select(
        pl.col("trade_date"),
        pl.col("_mret"),
        pl.col("_trend"),
        pl.col("_stress"),
    )
    frame = frame.join(mkt, on="trade_date", how="left")

    mret = pl.col("_mret").fill_null(0.0)
    r_c = ret.fill_null(0.0)
    m_c = mret
    bm = int(beta_win)
    q1 = (r_c * m_c).rolling_mean(window_size=bm, min_samples=bm // 2).over("isin")
    q2 = (m_c * m_c).rolling_mean(window_size=bm, min_samples=bm // 2).over("isin")
    beta = _clean(q1 / q2.clip(1e-9)).clip(-0.5, 2.5)
    semivol = pl.col("vol_20d").cast(pl.Float64) * math.sqrt(_ANN) * 0.80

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
        & beta.is_not_null()
        & (beta <= beta_cap)
    )

    frame = frame.with_columns(
        _clean(money_z).alias("_mz"),
        _clean(dp_rel).alias("_dpr"),
        _clean(flow_bal).alias("_fb"),
        _clean(spread_pct).alias("_spr"),
        _clean(vol_pct).alias("_vp"),
        beta.fill_null(1.0).alias("_beta"),
        semivol.fill_null(0.30).alias("_sv"),
        pl.col("vol_20d").cast(pl.Float64).alias("_vol"),
        pl.col("_trend").fill_null(1.0).alias("_tr"),
        pl.col("_stress").fill_null(0.0).alias("_st"),
        eligible.alias("_elig"),
    )

    score = (
        w_money * _xrank(pl.col("_mz"))
        + w_dpshare * _xrank(pl.col("_dpr"))
        + w_flow * _xrank(pl.col("_fb").fill_null(0.0))
        + w_tight * _xrank(-pl.col("_spr"))
        + w_lowvol * _xrank(-pl.col("_vp"))
        + w_lowbeta * _xrank(-pl.col("_beta"))
        + w_semivol * _xrank(-pl.col("_sv"))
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
    safe_n = n_sel.clip(1.0)
    med_vol = (
        pl.when(pl.col("_sel")).then(pl.col("_vol")).otherwise(None).median().over(
            "trade_date"
        )
    )
    book_vol = med_vol * math.sqrt(_ANN) * (
        (1.0 / safe_n) + (1.0 - 1.0 / safe_n) * rho
    ).sqrt()
    gross_vt = _clean(target_vol / (book_vol + 1e-6)).clip(vt_floor, 1.0).fill_null(
        1.0
    )
    gross = (gross_vt * (1.0 - (1.0 - dd_floor) * pl.col("_st"))).clip(gross_min, 1.0)
    gross = (gross * (trend_gross + (1.0 - trend_gross) * pl.col("_tr"))).clip(
        gross_min, 1.0
    )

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
