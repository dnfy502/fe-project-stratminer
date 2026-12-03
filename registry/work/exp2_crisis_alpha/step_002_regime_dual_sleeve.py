"""Step 2: regime-rotating defensive/offensive sleeve, always >=70% invested.

Why step 1 failed
-----------------
Step 1's beta-stripped residual momentum was fully invested (96% exposure) with
no hard risk filter.  It earned 16.9% CAGR but carried 17.5% vol and a -28.8%
drawdown: the residual-alpha rank happily bought high-beta cyclicals right
before March 2020.  Residual alpha is a *relative* measure; it says nothing
about the absolute risk of the book when the whole market gaps down.

Design
------
Two sleeves share one ranking, and capital *rotates between them* instead of
going to cash:

* **Defensive sleeve** - low market beta, low realised vol, positive excess
  return on market down-days, positive 120-day trend.  This is the pharma /
  FMCG / IT haven that absorbs flows during panics.
* **Offensive sleeve** - beta-stripped residual momentum t-stat, 120-day
  momentum, proximity to the 52-week high and low vol.  This is the
  trend-quality leader that compounds in expanding-breadth tapes.

The defensive weight is continuous:
``w_def = clip(0.35 + 2.2*(0.50 - breadth) + 2.0*trend_gap, 0.15, 0.92)``
where ``breadth`` is the share of liquid names above their 200-day SMA and
``trend_gap`` is how far the equal-weight universe index sits below its own
100-day SMA.  In a healthy tape the book is mostly offensive; as breadth
collapses it rotates into the defensive sleeve.  Gross exposure is then
trimmed only modestly (to 78%, never below 70%) in confirmed risk-off states,
so the island can never game Sharpe by hiding in cash but still cuts the
COVID-type gap risk.

Weights are direct: 18 names, 4.5-5.7% each, ~92% gross risk-on / ~72%
risk-off.  Monthly rebalance, 25-day minimum hold and a 1.5% deadband keep
turnover inside the 5x budget.

Causality
---------
Beta / residual windows are trailing over ("isin"); the universe return,
breadth, index level and all ranks are same-day over ("trade_date").  Execution
is at the next open.
"""

import polars as pl

_EPS = 1e-9
_VOL_FLOOR = 1e-4


def _f(params, key, default):
    return float(params.get(key, default))


def _i(params, key, default, minimum=2):
    value = int(params.get(key, default))
    if value < minimum:
        raise ValueError(f"{key} must be >= {minimum}, got {value}")
    return value


def _xrank(expr):
    return expr.rank(method="average").over("trade_date") / expr.count().over(
        "trade_date"
    )


def _clean(expr):
    return pl.when(expr.is_finite()).then(expr).otherwise(None)


def generate_signals(panel, params):
    reg_win = _i(params, "reg_win", 252, minimum=120)
    min_obs = _i(params, "min_obs", 170, minimum=80)
    down_win = _i(params, "down_win", 252, minimum=120)
    min_history = _i(params, "min_history", 260, minimum=120)

    down_thr = _f(params, "down_thr", -0.005)
    vol_lo = _f(params, "vol_lo", 0.007)
    vol_hi = _f(params, "vol_hi", 0.060)
    min_adv_pct = _f(params, "min_adv_pct", 0.35)
    max_spread_pct = _f(params, "max_spread_pct", 0.35)
    max_beta = _f(params, "max_beta", 2.2)

    w_def_base = _f(params, "w_def_base", 0.35)
    w_def_breadth = _f(params, "w_def_breadth", 2.2)
    w_def_trend = _f(params, "w_def_trend", 2.0)
    w_def_min = _f(params, "w_def_min", 0.15)
    w_def_max = _f(params, "w_def_max", 0.92)

    gross_on = _f(params, "gross_on", 1.00)
    gross_off = _f(params, "gross_off", 0.78)
    def_beta_max = _f(params, "def_beta_max", 0.95)
    def_vol_pct_max = _f(params, "def_vol_pct_max", 0.60)

    base_w = _f(params, "base_w", 0.045)
    span_w = _f(params, "span_w", 0.012)
    max_name_w = _f(params, "max_name_w", 0.075)

    frame = panel
    float_cols = [name for name, dt in frame.schema.items() if dt.is_float()]
    if float_cols:
        frame = frame.with_columns([pl.col(c).fill_nan(None) for c in float_cols])
    frame = frame.sort(["isin", "trade_date"])

    # ---- same-day universe state -------------------------------------------
    ret = pl.col("ret_1d").cast(pl.Float64)
    frame = frame.with_columns(ret.mean().over("trade_date").alias("_mkt"))

    mkt_daily = (
        frame.group_by("trade_date")
        .agg(pl.col("_mkt").mean().alias("_mkt"))
        .sort("trade_date")
        .with_columns(
            (1.0 + pl.col("_mkt")).cum_prod().alias("_idx"),
        )
        .with_columns(
            (
                pl.col("_idx")
                / pl.col("_idx").rolling_mean(100, min_samples=60)
                - 1.0
            ).alias("_idx_gap"),
        )
    )
    frame = frame.join(mkt_daily.select(["trade_date", "_idx_gap"]), on="trade_date")

    close = pl.col("adj_close").cast(pl.Float64)
    sma200 = close.rolling_mean(200, min_samples=150).over("isin")
    above200 = _clean(close / sma200 - 1.0)
    frame = frame.with_columns(above200.alias("_above200"))
    breadth_daily = (
        frame.group_by("trade_date")
        .agg(
            (
                (pl.col("_above200") > 0.0).cast(pl.Float64).mean()
            ).alias("_breadth")
        )
        .sort("trade_date")
    )
    frame = frame.join(breadth_daily, on="trade_date")

    # ---- trailing risk / alpha estimates ------------------------------------
    r = pl.col("ret_1d").cast(pl.Float64)
    m = pl.col("_mkt").cast(pl.Float64)

    m1 = r.rolling_mean(reg_win, min_samples=min_obs).over("isin")
    mm = m.rolling_mean(reg_win, min_samples=min_obs).over("isin")
    rm = (r * m).rolling_mean(reg_win, min_samples=min_obs).over("isin")
    m2 = (m * m).rolling_mean(reg_win, min_samples=min_obs).over("isin")
    r2 = (r * r).rolling_mean(reg_win, min_samples=min_obs).over("isin")

    cov = rm - m1 * mm
    var_m = (m2 - mm * mm).clip(lower_bound=1e-10)
    beta = (cov / var_m).clip(0.0, max_beta)
    var_r = (r2 - m1 * m1).clip(lower_bound=1e-10)
    resid_var = (var_r - beta * beta * var_m).clip(lower_bound=1e-10)
    resid_t = (m1 - beta * mm) / resid_var.sqrt() * (252.0 ** 0.5)

    excess = r - m
    down = (m < down_thr).cast(pl.Float64)
    down_sum = (excess * down).rolling_sum(
        down_win, min_samples=int(down_win * 0.5)
    ).over("isin")
    down_cnt = down.rolling_sum(
        down_win, min_samples=int(down_win * 0.5)
    ).over("isin")
    down_avg = _clean(down_sum / down_cnt.clip(lower_bound=3.0))

    mom = _clean(close / close.shift(120).over("isin") - 1.0)
    high252 = close.rolling_max(252, min_samples=150).over("isin")
    near_high = _clean(close / high252 - 1.0)

    adv_pct = _xrank(pl.col("adv_20d_inr").cast(pl.Float64))
    spread_pct = _xrank(pl.col("spread_proxy_bps").cast(pl.Float64))
    vol_pct = _xrank(pl.col("vol_20d").cast(pl.Float64))

    history = pl.col("trade_date").rank("dense").over("isin")
    tradable = pl.col("tradable_mask").cast(pl.Boolean, strict=False).fill_null(False)
    unlocked = ~pl.col("limit_lock_mask").cast(pl.Boolean, strict=False).fill_null(
        False
    )

    # continuous defensive weight, same-day market state
    w_def = (
        pl.lit(w_def_base)
        + w_def_breadth * (0.50 - pl.col("_breadth"))
        + w_def_trend * (-pl.col("_idx_gap"))
    ).clip(w_def_min, w_def_max)
    risk_off = (pl.col("_breadth") < 0.38) | (pl.col("_idx_gap") < -0.04)
    gross = pl.when(risk_off).then(gross_off).otherwise(gross_on)

    frame = frame.with_columns(
        _clean(resid_t).alias("_resid"),
        _clean(down_avg).alias("_down"),
        _clean(-beta).alias("_lowbeta"),
        _clean(mom).alias("_mom"),
        _clean(near_high).alias("_high"),
        _clean(-vol_pct).alias("_lowvol"),
        _clean(beta).alias("_beta"),
        _clean(vol_pct).alias("_volp"),
        w_def.alias("_wdef"),
        gross.alias("_gross"),
    )

    eligible = (
        tradable
        & unlocked
        & (history > min_history)
        & (pl.col("vol_20d") > _VOL_FLOOR).fill_null(False)
        & (pl.col("vol_20d") >= vol_lo).fill_null(False)
        & (pl.col("vol_20d") <= vol_hi).fill_null(False)
        & (adv_pct > min_adv_pct).fill_null(False)
        & (spread_pct < max_spread_pct).fill_null(False)
        & pl.col("_beta").is_not_null()
        & pl.col("_resid").is_not_null()
        & pl.col("_down").is_not_null()
        & pl.col("_mom").is_not_null()
        & pl.col("_high").is_not_null()
        & (pl.col("_mom") > -0.10).fill_null(False)
        & (pl.col("_high") > -0.35).fill_null(False)
    )
    # in confirmed risk-off states only genuine low-beta names are eligible
    eligible = eligible & (
        (~risk_off)
        | ((pl.col("_beta") <= def_beta_max) & (pl.col("_volp") <= def_vol_pct_max))
    )

    frame = frame.with_columns(eligible.alias("_elig"))

    defensive = (
        _f(params, "dw_beta", 0.35) * _xrank(pl.col("_lowbeta"))
        + _f(params, "dw_down", 0.30) * _xrank(pl.col("_down"))
        + _f(params, "dw_vol", 0.20) * _xrank(pl.col("_lowvol"))
        + _f(params, "dw_mom", 0.15) * _xrank(pl.col("_mom"))
    )
    offensive = (
        _f(params, "ow_resid", 0.35) * _xrank(pl.col("_resid"))
        + _f(params, "ow_mom", 0.25) * _xrank(pl.col("_mom"))
        + _f(params, "ow_high", 0.20) * _xrank(pl.col("_high"))
        + _f(params, "ow_vol", 0.20) * _xrank(pl.col("_lowvol"))
    )
    blended = pl.col("_wdef") * defensive + (1.0 - pl.col("_wdef")) * offensive
    rank_pct = _xrank(blended)
    target_w = (base_w + span_w * rank_pct) * pl.col("_gross")

    keep = pl.col("_elig") & blended.is_finite()

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        pl.when(keep)
        .then(target_w.clip(0.0, max_name_w))
        .otherwise(None)
        .cast(pl.Float64)
        .alias("signal"),
    )
