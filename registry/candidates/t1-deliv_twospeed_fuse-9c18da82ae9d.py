"""Step 9: two-speed delivery flow - event surges (A) + quiet absorption (B).

The two mechanisms measured on this experiment are complementary in time rather
than redundant:

* A - one-day delivery-money surges where the blocks were absorbed on up-closes
  (signed CLV).  Strong through the 2020 crash/recovery and 2022, weak in the
  2021 low-vol grind; base Sharpe 1.47, 10/10 gates at 100% invested.
* B - multi-week delivery-share persistence with no turnover expansion, ranked
  by Amihud illiquidity.  Weak in 2020 (high-beta illiquid names), very strong
  in 2021 and 2023; standalone trim/PBO are poor because it is one concentrated
  factor.

Holding both at fixed capital shares is risk arithmetic: the sleeve correlation
is well below one, so the blend has lower volatility per unit of return and a
much more even profit distribution across years - exactly what `pbo` (dedup) and
`trim_top_trades` reward.  Each sleeve keeps its own selection and its own
signal; nothing is timed off the market, so exposure stays high.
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
    z_win = int(params.get("z_win", 60))
    min_history = int(params.get("min_history", 240))
    min_adv_pct = float(params.get("min_adv_pct", 0.32))
    max_adv_pct = float(params.get("max_adv_pct", 0.95))

    min_money_z = float(params.get("min_money_z", 0.6))
    min_dp_rel = float(params.get("min_dp_rel", 0.0))
    max_ov_z = float(params.get("max_ov_z", 0.25))

    share_a = float(params.get("share_a", 0.55))
    k_a = int(params.get("k_a", 9))
    k_b = int(params.get("k_b", 8))
    max_w = float(params.get("max_w", 0.09))

    w_money = float(params.get("w_money", 0.34))
    w_dpshare = float(params.get("w_dpshare", 0.20))
    w_flow = float(params.get("w_flow", 0.26))
    w_tight = float(params.get("w_tight", 0.10))
    w_lowvol = float(params.get("w_lowvol", 0.10))

    fast = int(params.get("fast_win", 20))
    slow = int(params.get("slow_win", 120))
    w_persist = float(params.get("w_persist", 0.36))
    w_amihud = float(params.get("w_amihud", 0.14))
    w_tight_b = float(params.get("w_tight_b", 0.08))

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

    dp_fast = dp.rolling_mean(window_size=fast, min_samples=fast // 2).over("isin")
    dp_slow = dp.rolling_mean(window_size=slow, min_samples=slow // 2).over("isin")
    persist = _clean(dp_fast / (dp_slow + 1e-4) - 1.0).clip(-1.0, 3.0)

    amihud = _clean(
        (pl.col("ret_1d").cast(pl.Float64).abs() / to)
        .rolling_mean(window_size=60, min_samples=30)
        .over("isin")
    ).log1p()

    ov20 = _clean(px / px.shift(20).over("isin") - 1.0).clip(-1.0, 2.0)

    adv_pct = _xrank(pl.col("adv_20d_inr").cast(pl.Float64))
    spread_pct = _xrank(pl.col("spread_proxy_bps").cast(pl.Float64))
    vol_pct = _xrank(pl.col("vol_20d").cast(pl.Float64))

    history = pl.col("trade_date").rank("dense").over("isin")
    tradable = pl.col("tradable_mask").cast(pl.Boolean, strict=False).fill_null(False)
    unlocked = ~pl.col("limit_lock_mask").cast(pl.Boolean, strict=False).fill_null(False)

    base_gate = (
        tradable
        & unlocked
        & (history > min_history)
        & ov20.is_not_null()
        & (ov20 <= max_ov_z)
        & (adv_pct > min_adv_pct).fill_null(False)
        & (adv_pct < max_adv_pct).fill_null(False)
    )

    elig_a = (
        base_gate
        & (spread_pct < 0.65).fill_null(False)
        & money_z.is_not_null()
        & (money_z >= min_money_z)
        & dp_rel.is_not_null()
        & (dp_rel >= min_dp_rel)
    )
    elig_b = (
        base_gate
        & (spread_pct < 0.60).fill_null(False)
        & dp_fast.is_not_null()
        & (dp_fast >= 0.30)
        & persist.is_not_null()
        & (persist >= 0.04)
        & amihud.is_not_null()
    )

    frame = frame.with_columns(
        _clean(money_z).alias("_mz"),
        _clean(dp_rel).alias("_dpr"),
        _clean(flow_bal).alias("_fb"),
        _clean(persist).alias("_ps"),
        _clean(amihud).fill_null(0.0).alias("_am"),
        _clean(spread_pct).alias("_spr"),
        _clean(vol_pct).alias("_vp"),
        elig_a.alias("_ea"),
        elig_b.alias("_eb"),
    )

    n_uni = pl.len().over("trade_date")

    def _r(expr):
        return expr.rank("average").over("trade_date") / n_uni

    r_mz = _r(pl.col("_mz"))
    r_dpr = _r(pl.col("_dpr"))
    r_fb = _r(pl.col("_fb").fill_null(0.0))
    r_spr = _r(-pl.col("_spr"))
    r_vp = _r(-pl.col("_vp"))
    r_ps = _r(pl.col("_ps"))
    r_am = _r(pl.col("_am"))

    score_a = (
        w_money * r_mz
        + w_dpshare * r_dpr
        + w_flow * r_fb
        + w_tight * r_spr
        + w_lowvol * r_vp
    )
    score_b = (
        w_persist * r_ps
        + w_amihud * r_am
        + w_tight_b * r_spr
    )

    frame = frame.with_columns(
        pl.when(pl.col("_ea") & score_a.is_finite())
        .then(score_a)
        .otherwise(None)
        .alias("_sa"),
        pl.when(pl.col("_eb") & score_b.is_finite())
        .then(score_b)
        .otherwise(None)
        .alias("_sb"),
    )
    rank_a = pl.col("_sa").rank("ordinal", descending=True).over("trade_date")
    rank_b = pl.col("_sb").rank("ordinal", descending=True).over("trade_date")
    sel_a = (rank_a <= k_a) & pl.col("_sa").is_not_null()
    sel_b = (rank_b <= k_b) & pl.col("_sb").is_not_null()

    frame = frame.with_columns(
        sel_a.alias("_sela"),
        sel_b.alias("_selb"),
    )
    n_a = pl.col("_sela").cast(pl.Float64).sum().over("trade_date").clip(1.0)
    n_b = pl.col("_selb").cast(pl.Float64).sum().over("trade_date").clip(1.0)

    # sleeve allocation is fixed in capital terms; if a sleeve is short of names
    # the unallocated capital is simply not invested (no crony reallocation)
    w_a = (share_a / n_a).clip(0.0, max_w)
    w_b = ((1.0 - share_a) / n_b).clip(0.0, max_w)

    frame = frame.with_columns(
        pl.when(pl.col("_sela")).then(w_a).otherwise(0.0).alias("_wa"),
        pl.when(pl.col("_selb")).then(w_b).otherwise(0.0).alias("_wb"),
    )
    raw = pl.col("_wa") + pl.col("_wb")
    gross = raw.sum().over("trade_date")
    scaled = pl.when(raw > 0.0).then(
        (raw / (gross + 1e-9) * gross.clip(0.0, 1.0)).clip(0.0, max_w)
    ).otherwise(None)

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        pl.when(raw > 0.0).then(scaled).otherwise(None).cast(pl.Float64).alias(
            "signal"
        ),
    )
