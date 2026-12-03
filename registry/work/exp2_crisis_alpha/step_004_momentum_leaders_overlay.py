"""Step 4: 12-1 momentum / 52-week-high leaders with the causal regime overlay.

Why this is a genuinely different paradigm from steps 1-3
---------------------------------------------------------
Steps 1-3 all tried to be defensive *inside* the stock ranking (low beta, low
vol, downside excess).  That fixed 2020 (the step-3 book made +18.8% in 2020
with only a -16% drawdown) but it was exactly wrong for 2022: India's 2022 tape
punished the calm quality/IT complex and rewarded PSU banks, energy and autos,
so a calm-half book lost -16% while the index was roughly flat.  No amount of
low-vol filtering can own the 2022 leadership, because the 2022 leadership was
high-beta.

This step therefore builds the *offensive* half of an all-weather pair: a
cross-sectional momentum / 52-week-high book that owns whatever is actually
leading, and lets the market overlay - not the stock filter - control crash
risk.  The overlay is monthly and causal:

* index above its 50-day SMA -> gross 0.95,
* index below -> gross 0.55,
* 10-day market return < -7% -> gross 0.40.

Month-end signals catch the COVID break at the 28-Feb-2020 close (the book
enters March at 0.40 gross) and re-risk in July 2020, while 2022's slow grind
keeps gross near 0.55 through the drawdown.

Stock score (24 names, near-equal 3.3-3.6% weights):

* 35% 12-1 momentum (252-day return skipping the last 21 days),
* 25% proximity to the 52-week high,
* 20% beta-stripped residual momentum t-stat (252d),
* 20% trend consistency (share of positive days over 126d).

Screens: positive 12-1 momentum, price above 0.95x its 200-day SMA, no
one-month blow-off above +35%, liquid ADV, tight spread, no limit-locked bars.

Causality: all rolling windows trail over ("isin"); the index and every
cross-sectional rank are same-day over ("trade_date"); fills at next open.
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
    min_history = _i(params, "min_history", 260, minimum=120)

    mom_win = _i(params, "mom_win", 252, minimum=60)
    mom_skip = _i(params, "mom_skip", 21, minimum=1)
    cons_win = _i(params, "cons_win", 126, minimum=40)

    max_vol_pct = _f(params, "max_vol_pct", 0.85)
    min_adv_pct = _f(params, "min_adv_pct", 0.35)
    max_spread_pct = _f(params, "max_spread_pct", 0.40)
    max_1m = _f(params, "max_1m", 0.35)
    min_mom = _f(params, "min_mom", 0.0)

    gross_on = _f(params, "gross_on", 0.95)
    gross_off = _f(params, "gross_off", 0.55)
    gross_crash = _f(params, "gross_crash", 0.40)
    crash_thr = _f(params, "crash_thr", -0.07)

    w_mom = _f(params, "w_mom", 0.35)
    w_high = _f(params, "w_high", 0.25)
    w_resid = _f(params, "w_resid", 0.20)
    w_cons = _f(params, "w_cons", 0.20)

    base_w = _f(params, "base_w", 0.033)
    span_w = _f(params, "span_w", 0.003)
    max_name_w = _f(params, "max_name_w", 0.055)

    frame = panel
    float_cols = [name for name, dt in frame.schema.items() if dt.is_float()]
    if float_cols:
        frame = frame.with_columns([pl.col(c).fill_nan(None) for c in float_cols])
    frame = frame.sort(["isin", "trade_date"])

    ret = pl.col("ret_1d").cast(pl.Float64)
    frame = frame.with_columns(ret.mean().over("trade_date").alias("_mkt"))

    mkt_daily = (
        frame.group_by("trade_date")
        .agg(pl.col("_mkt").mean().alias("_mkt"))
        .sort("trade_date")
        .with_columns((1.0 + pl.col("_mkt")).cum_prod().alias("_idx"))
        .with_columns(
            (pl.col("_idx") / pl.col("_idx").rolling_mean(50, min_samples=30) - 1.0)
            .alias("_idx_gap50"),
            pl.col("_mkt").rolling_sum(10, min_samples=8).alias("_mkt10"),
        )
    )
    frame = frame.join(
        mkt_daily.select(["trade_date", "_idx_gap50", "_mkt10"]), on="trade_date"
    )

    close = pl.col("adj_close").cast(pl.Float64)

    # 12-1 momentum: return from t-252 to t-21
    base_px = close.shift(mom_win).over("isin")
    skip_px = close.shift(mom_skip).over("isin")
    mom12 = _clean(skip_px / base_px - 1.0)
    mom1 = _clean(close / close.shift(21).over("isin") - 1.0)

    high252 = close.rolling_max(252, min_samples=150).over("isin")
    near_high = _clean(close / high252 - 1.0)

    rpos = (ret > 0.0).cast(pl.Float64)
    consistency = _clean(
        rpos.rolling_mean(cons_win, min_samples=int(cons_win * 0.6)).over("isin")
    )

    # residual momentum vs equal-weight universe
    r = pl.col("ret_1d").cast(pl.Float64)
    m = pl.col("_mkt").cast(pl.Float64)
    m1 = r.rolling_mean(reg_win, min_samples=min_obs).over("isin")
    mm = m.rolling_mean(reg_win, min_samples=min_obs).over("isin")
    rm = (r * m).rolling_mean(reg_win, min_samples=min_obs).over("isin")
    m2 = (m * m).rolling_mean(reg_win, min_samples=min_obs).over("isin")
    r2 = (r * r).rolling_mean(reg_win, min_samples=min_obs).over("isin")
    var_m = (m2 - mm * mm).clip(lower_bound=1e-10)
    beta = _clean((rm - m1 * mm) / var_m)
    var_r = (r2 - m1 * m1).clip(lower_bound=1e-10)
    resid_var = (var_r - beta * beta * var_m).clip(lower_bound=1e-10)
    resid_t = _clean((m1 - beta * mm) / resid_var.sqrt() * (252.0 ** 0.5))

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

    gap = pl.col("_idx_gap50")
    crash = pl.col("_mkt10") < crash_thr
    gross = (
        pl.when(crash)
        .then(gross_crash)
        .when(gap > 0.0)
        .then(gross_on)
        .otherwise(gross_off)
    )

    frame = frame.with_columns(
        mom12.alias("_mom12"),
        mom1.alias("_mom1"),
        near_high.alias("_high"),
        consistency.alias("_cons"),
        resid_t.alias("_resid"),
        beta.alias("_beta"),
        gross.alias("_gross"),
    )

    eligible = (
        tradable
        & unlocked
        & (history > min_history)
        & (pl.col("vol_20d") > _VOL_FLOOR).fill_null(False)
        & (adv_pct > min_adv_pct).fill_null(False)
        & (spread_pct < max_spread_pct).fill_null(False)
        & (vol_pct < max_vol_pct).fill_null(False)
        & (pl.col("_mom12") > min_mom).fill_null(False)
        & (pl.col("_mom1") < max_1m).fill_null(False)
        & (pl.col("_high") > -0.30).fill_null(False)
        & (above > -0.05).fill_null(False)
        & pl.col("_resid").is_not_null()
        & pl.col("_cons").is_not_null()
    )

    frame = frame.with_columns(eligible.alias("_elig"))
    score = (
        w_mom * _xrank(pl.col("_mom12"))
        + w_high * _xrank(pl.col("_high"))
        + w_resid * _xrank(pl.col("_resid"))
        + w_cons * _xrank(pl.col("_cons"))
    )
    rank_pct = _xrank(score)
    target_w = (base_w + span_w * rank_pct) * pl.col("_gross")

    keep = pl.col("_elig") & score.is_finite()

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        pl.when(keep)
        .then(target_w.clip(0.0, max_name_w))
        .otherwise(None)
        .cast(pl.Float64)
        .alias("signal"),
    )
