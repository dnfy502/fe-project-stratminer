"""Step 5: delivery accumulation, inverse-vol sizing, monthly drawdown brake.

Step 4 showed the mechanics of *when* a size change can happen: with a 30-day
minimum hold, a bi-weekly rebalance cannot trim existing positions, so the vol
target never engaged and the crash drawdown did not move.  A monthly decision
can, and one decision at the end of February 2020 is all that is needed.

Design
------
* Selection and ranking: Step-2 delivery-flow score (money surge + delivery
  share expansion + CLV-signed absorption + spread quality + low-vol tilt).
* Sizing: direct target weights, weight_i proportional to 1/vol_20d_i (floored)
  so a 45%-vol name cannot dominate; optional equal-weight mode for ablation.
* Gross brake: gross = 1 - (1 - dd_floor) * stress, where stress is the
  smoothed depth of the equal-weight market index below its 60-day high.  It
  only acts on size, so with a monthly cadence it costs one or two rebalances
  per cycle, not continuous churn.
* Optional defensive selection tilt: score gets a stress-scaled low-vol bonus
  (``w_def_stress``), rotating the cohort toward lower-beta names while the
  tape is damaged, without ever emptying the book.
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

    w_money = float(params.get("w_money", 0.36))
    w_dpshare = float(params.get("w_dpshare", 0.20))
    w_flow = float(params.get("w_flow", 0.24))
    w_tight = float(params.get("w_tight", 0.08))
    w_lowvol = float(params.get("w_lowvol", 0.12))
    w_def_stress = float(params.get("w_def_stress", 0.0))

    top_k = int(params.get("top_k", 14))
    weight_mode = str(params.get("weight_mode", "inv"))
    target_vol = float(params.get("target_vol", 0.99))
    rho = float(params.get("avg_corr", 0.35))
    vt_floor = float(params.get("vt_floor", 0.45))
    dd_floor = float(params.get("dd_floor", 0.45))
    stress_lo = float(params.get("stress_lo", 0.04))
    stress_hi = float(params.get("stress_hi", 0.10))
    stress_smooth = int(params.get("stress_smooth", 5))
    max_w = float(params.get("max_w", 0.09))
    gross_min = float(params.get("gross_min", 0.10))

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
        ((pl.col("_mdd") + stress_lo) / (stress_hi - stress_lo))
        .clip(0.0, 1.0)
        .fill_null(0.0)
        .rolling_mean(
            window_size=stress_smooth, min_samples=max(1, stress_smooth // 2)
        )
        .alias("_stress")
    ).select(pl.col("trade_date"), pl.col("_stress"))
    frame = frame.join(mkt, on="trade_date", how="left")
    stress = pl.col("_stress").fill_null(0.0)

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
    )

    frame = frame.with_columns(
        _clean(money_z).alias("_mz"),
        _clean(dp_rel).alias("_dpr"),
        _clean(flow_bal).alias("_fb"),
        _clean(spread_pct).alias("_spr"),
        _clean(vol_pct).alias("_vp"),
        pl.col("vol_20d").cast(pl.Float64).alias("_vol"),
        stress.alias("_st"),
        eligible.alias("_elig"),
    )

    score = (
        w_money * _xrank(pl.col("_mz"))
        + w_dpshare * _xrank(pl.col("_dpr"))
        + w_flow * _xrank(pl.col("_fb").fill_null(0.0))
        + w_tight * _xrank(-pl.col("_spr"))
        + w_lowvol * _xrank(-pl.col("_vp"))
        + w_def_stress * pl.col("_st") * _xrank(-pl.col("_vp"))
    )

    frame = frame.with_columns(
        pl.when(pl.col("_elig") & score.is_finite())
        .then(score)
        .otherwise(None)
        .alias("_score")
    )
    rank = pl.col("_score").rank("ordinal", descending=True).over("trade_date")
    sel = (rank <= top_k) & pl.col("_score").is_not_null()

    inv = 1.0 / (
        pl.when(sel).then(pl.col("_vol")).otherwise(None).clip(1e-4) + 5e-4
    )
    frame = frame.with_columns(
        sel.alias("_sel"),
        pl.when(sel).then(inv).otherwise(None).alias("_inv"),
    )

    n_sel = pl.col("_sel").cast(pl.Float64).sum().over("trade_date")
    inv_sum = pl.col("_inv").sum().over("trade_date")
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

    if weight_mode == "equal":
        raw_w = gross / n_sel.clip(1.0)
    else:
        raw_w = pl.col("_inv") / (inv_sum + 1e-9) * gross
    capped = raw_w.clip(0.005, max_w)
    w_scaled = (capped / (capped.sum().over("trade_date") + 1e-9) * gross).clip(
        0.005, max_w
    )

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        pl.when(pl.col("_sel")).then(w_scaled).otherwise(None).cast(pl.Float64).alias(
            "signal"
        ),
    )
