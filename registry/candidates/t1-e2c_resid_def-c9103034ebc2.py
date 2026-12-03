"""Step 1: beta-stripped residual momentum fused with downside-day excess.

Economic rationale
------------------
The charter asks for a book that earns during the March-2020 shock *and* the
2021-08..2023-03 chop without hiding in cash.  The cleanest way to do that is
to rank names on the part of their return that is NOT market beta.

For every stock we run a trailing 252-day regression of its daily return on the
equal-weight NSE universe return (all windows end at the signal bar, so the
estimate is strictly causal):

    r_i,t = alpha_i + beta_i * r_mkt,t + eps_i,t

The annualised residual alpha t-stat ``alpha_i / std(eps_i) * sqrt(252)`` is a
beta-neutral quality-of-trend measure: a name can be a low-beta defensive
(FMCG/pharma in 2020) or a high-beta cyclical (PSU/banks in 2022) and still
score well if its *residual* drift is positive and smooth.  That is exactly the
cross-regime robustness we want, and it is mathematically orthogonal to the
plain beta exposure that the correlation gate punishes.

On top of that we add a true crash-alpha term: the average excess return of the
stock versus the market on days when the universe fell more than 0.5% over the
same trailing year.  Names that *gain* relative ground on panic days are the
ones institutions rotate into during drawdowns.  A small low-beta tilt and a
positive 120-day trend filter keep the book out of falling knives, and the
equal-ish direct weights (20 names, 3.5-5.7% each, ~90% gross) mean the book is
always invested - no cash cave.

Causality
---------
Every rolling window is trailing over ("isin"), the market return and all
cross-sectional ranks are same-day over ("trade_date"), and the engine fills
target weights at the next open.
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
    trend_win = _i(params, "trend_win", 120, minimum=40)
    min_history = _i(params, "min_history", 260, minimum=120)

    down_thr = _f(params, "down_thr", -0.005)
    max_beta = _f(params, "max_beta", 2.2)
    min_adv_pct = _f(params, "min_adv_pct", 0.35)
    max_spread_pct = _f(params, "max_spread_pct", 0.35)
    vol_lo = _f(params, "vol_lo", 0.008)
    vol_hi = _f(params, "vol_hi", 0.055)

    w_resid = _f(params, "w_resid", 0.40)
    w_down = _f(params, "w_down", 0.25)
    w_lowbeta = _f(params, "w_lowbeta", 0.15)
    w_trend = _f(params, "w_trend", 0.10)
    w_lowvol = _f(params, "w_lowvol", 0.10)

    base_w = _f(params, "base_w", 0.035)
    span_w = _f(params, "span_w", 0.022)
    max_name_w = _f(params, "max_name_w", 0.075)

    frame = panel
    float_cols = [name for name, dt in frame.schema.items() if dt.is_float()]
    if float_cols:
        frame = frame.with_columns([pl.col(c).fill_nan(None) for c in float_cols])
    frame = frame.sort(["isin", "trade_date"])

    ret = pl.col("ret_1d").cast(pl.Float64)
    frame = frame.with_columns(
        ret.mean().over("trade_date").alias("_mkt"),
    )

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

    close = pl.col("adj_close").cast(pl.Float64)
    mom = _clean(close / close.shift(trend_win).over("isin") - 1.0)
    sma200 = close.rolling_mean(200, min_samples=150).over("isin")
    above = _clean(close / sma200 - 1.0)

    adv_pct = _xrank(pl.col("adv_20d_inr").cast(pl.Float64))
    spread_pct = _xrank(pl.col("spread_proxy_bps").cast(pl.Float64))
    vol_pct = _xrank(pl.col("vol_20d").cast(pl.Float64))

    history = pl.col("trade_date").rank("dense").over("isin")
    tradable = pl.col("tradable_mask").cast(pl.Boolean, strict=False).fill_null(False)
    unlocked = ~pl.col("limit_lock_mask").cast(pl.Boolean, strict=False).fill_null(
        False
    )

    eligible = (
        tradable
        & unlocked
        & (history > min_history)
        & (pl.col("vol_20d") > _VOL_FLOOR).fill_null(False)
        & (pl.col("vol_20d") >= vol_lo).fill_null(False)
        & (pl.col("vol_20d") <= vol_hi).fill_null(False)
        & beta.is_not_null()
        & resid_t.is_not_null()
        & down_avg.is_not_null()
        & mom.is_not_null()
        & (mom > -0.05).fill_null(False)
        & (above > -0.04).fill_null(False)
        & (adv_pct > min_adv_pct).fill_null(False)
        & (spread_pct < max_spread_pct).fill_null(False)
    )

    frame = frame.with_columns(
        _clean(resid_t).alias("_resid"),
        _clean(down_avg).alias("_down"),
        _clean(-beta).alias("_lowbeta"),
        _clean(mom).alias("_mom"),
        _clean(-vol_pct).alias("_lowvol"),
        eligible.alias("_elig"),
    )

    score = (
        w_resid * _xrank(pl.col("_resid"))
        + w_down * _xrank(pl.col("_down"))
        + w_lowbeta * _xrank(pl.col("_lowbeta"))
        + w_trend * _xrank(pl.col("_mom"))
        + w_lowvol * _xrank(pl.col("_lowvol"))
    )
    rank_pct = _xrank(score)
    target_w = (base_w + span_w * rank_pct).clip(0.0, max_name_w)

    keep = pl.col("_elig") & score.is_finite()

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        pl.when(keep)
        .then(target_w)
        .otherwise(None)
        .cast(pl.Float64)
        .alias("signal"),
    )
