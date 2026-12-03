"""Step 4: delivery accumulation + inverse-vol sizing + dual-speed crash brake.

Step 2 (`deliv_softflow_m12`) already passes all ten gates but carries the
cohort's full crash beta (-32% COVID drawdown): an equal-weight, 97%-invested
basket of mid-cap delivery surges fell with the tape in March 2020.  Three
independent, causal de-risking layers are added here:

1. **Inverse-vol sizing** inside the selected book: weight_i ~ 1 / vol_20d_i
   (floored), so a 45%-vol name cannot dominate the book the way equal weight
   lets it.
2. **Book vol targeting**: the book's volatility is estimated from the *selected
   names' own trailing* vol_20d and a constant average-correlation assumption
   (rho=0.35).  Gross is scaled toward ``target_vol`` (0.20).  In a vol spike the
   estimate jumps immediately (trailing vol is known at the signal bar), so the
   book de-grosses into the crash instead of after it - while never going below
   ``vt_floor`` of gross, i.e. it stays invested.
3. **Fast market-drawdown brake**: an additional smooth gross haircut while the
   equal-weight market index sits 4-12% below its 60-day high.

All three act on *size*, not on selection, so the delivery-flow alpha and the
stable monthly/bi-weekly holding pattern are preserved (no eligibility churn).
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

    top_k = int(params.get("top_k", 16))
    target_vol = float(params.get("target_vol", 0.20))
    rho = float(params.get("avg_corr", 0.35))
    vt_floor = float(params.get("vt_floor", 0.50))
    dd_floor = float(params.get("dd_floor", 0.70))
    stress_lo = float(params.get("stress_lo", 0.04))
    stress_hi = float(params.get("stress_hi", 0.12))
    stress_smooth = int(params.get("stress_smooth", 5))
    max_w = float(params.get("max_w", 0.10))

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
    sel = (rank <= top_k) & pl.col("_score").is_not_null()

    inv = 1.0 / (pl.when(sel).then(pl.col("_vol")).otherwise(None).clip(1e-4) + 5e-4)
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

    # book vol estimate: sigma_bar * sqrt(1/k + (1 - 1/k) * rho)
    safe_n = n_sel.clip(1.0)
    book_vol = med_vol * math.sqrt(_ANN) * (
        (1.0 / safe_n) + (1.0 - 1.0 / safe_n) * rho
    ).sqrt()
    gross_vt = _clean(target_vol / (book_vol + 1e-6)).clip(vt_floor, 1.0).fill_null(
        vt_floor
    )
    stress = pl.col("_stress").fill_null(0.0)
    gross = (gross_vt * (1.0 - (1.0 - dd_floor) * stress)).clip(0.10, 1.0)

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
