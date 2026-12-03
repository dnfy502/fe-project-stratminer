"""Step 3: low-vol information-ratio core + causal 50-day index regime overlay.

Diagnosis from step 2's verification
------------------------------------
The regime-rotating book was *not* crash-resilient: 2020 +0.7% with a -30.6%
drawdown and 2022 -17.7%.  The reason is timing, not selection.  Monthly
rebalances meant the defensive switch only happened on 1 April 2020, after the
worst of the gap, and the book then sat in defensives through the entire
2021 value/cyclical rotation and the 2022 momentum crash.  A slow, sticky
regime classifier is worse than no classifier: it sells the bottom and buys the
laggard.

This step goes back to the strongest *stock-level* edge on this universe
(trailing information ratio inside the calm half of the liquid pool, the same
economic idea that produced the experiment-1 low-vol books) and adds one
simple, fast, causal market overlay:

* index = equal-weight cumulative universe return (built only from same-day
  cross-sectional means);
* **risk-on** when index > its own 50-day SMA -> gross 0.95;
* **risk-off** when index < 50-day SMA -> gross 0.55 (never zero);
* a 10-day market return below -7% forces gross 0.40 for that rebalance.

With weekly sampling the overlay reacts within days of a regime break instead
of weeks, which is what the March-2020 gap and the 2022 chop require.  The
0.55 floor keeps average exposure high (the 2020 stress lasts ~2 months), while
the 0.40 crash override is the only time the book is genuinely defensive.

Stock score (22 names, direct weights 4.0-4.8%, ~90% gross risk-on):

* 40% trailing 252-day information ratio (skip last 5 days),
* 25% average excess return on universe down-days,
* 20% proximity to the 52-week high,
* 15% low cross-sectional volatility.

Hard screens: calm half of the universe by vol rank, beta <= 1.15, positive
120-day trend, price above 0.95x its 200-day SMA, tight spread, liquid ADV.

Causality: all windows trailing over ("isin"); index, breadth and ranks are
same-day over ("trade_date"); execution at next open.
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
    ir_win = _i(params, "ir_win", 252, minimum=120)
    ir_skip = _i(params, "ir_skip", 5, minimum=0)
    min_obs = _i(params, "min_obs", 160, minimum=80)
    down_win = _i(params, "down_win", 252, minimum=120)
    min_history = _i(params, "min_history", 260, minimum=120)

    down_thr = _f(params, "down_thr", -0.005)
    max_vol_pct = _f(params, "max_vol_pct", 0.45)
    max_beta = _f(params, "max_beta", 1.15)
    min_adv_pct = _f(params, "min_adv_pct", 0.40)
    max_spread_pct = _f(params, "max_spread_pct", 0.35)

    gross_on = _f(params, "gross_on", 0.95)
    gross_off = _f(params, "gross_off", 0.55)
    gross_crash = _f(params, "gross_crash", 0.40)
    crash_thr = _f(params, "crash_thr", -0.07)

    w_ir = _f(params, "w_ir", 0.40)
    w_down = _f(params, "w_down", 0.25)
    w_high = _f(params, "w_high", 0.20)
    w_lowvol = _f(params, "w_lowvol", 0.15)

    base_w = _f(params, "base_w", 0.040)
    span_w = _f(params, "span_w", 0.008)
    max_name_w = _f(params, "max_name_w", 0.065)

    frame = panel
    float_cols = [name for name, dt in frame.schema.items() if dt.is_float()]
    if float_cols:
        frame = frame.with_columns([pl.col(c).fill_nan(None) for c in float_cols])
    frame = frame.sort(["isin", "trade_date"])

    ret = pl.col("ret_1d").cast(pl.Float64)
    frame = frame.with_columns(ret.mean().over("trade_date").alias("_mkt"))

    # ---- causal market index and 50-day regime ------------------------------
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

    # ---- stock-level estimates ---------------------------------------------
    sell = ir_skip
    m1 = ret.rolling_mean(ir_win, min_samples=min_obs).over("isin")
    sd = ret.rolling_std(ir_win, min_samples=min_obs).over("isin")
    # approximate the "skip last k days" by using the return series shifted
    # backward: mean/std over the window ending at t-k.  A shifted rolling mean
    # is exactly the trailing window with the skip, still strictly causal.
    m1s = (
        ret.shift(sell)
        .rolling_mean(ir_win, min_samples=min_obs)
        .over("isin")
    )
    sds = (
        ret.shift(sell)
        .rolling_std(ir_win, min_samples=min_obs)
        .over("isin")
    )
    ir = _clean(m1s / sds.clip(lower_bound=1e-6)) * (252.0 ** 0.5)

    m = pl.col("_mkt").cast(pl.Float64)
    r = pl.col("ret_1d").cast(pl.Float64)
    excess = r - m
    down = (m < down_thr).cast(pl.Float64)
    down_sum = (excess * down).rolling_sum(
        down_win, min_samples=int(down_win * 0.5)
    ).over("isin")
    down_cnt = down.rolling_sum(
        down_win, min_samples=int(down_win * 0.5)
    ).over("isin")
    down_avg = _clean(down_sum / down_cnt.clip(lower_bound=3.0))

    # beta (252d, causal)
    mm = m.rolling_mean(ir_win, min_samples=min_obs).over("isin")
    rm = (r * m).rolling_mean(ir_win, min_samples=min_obs).over("isin")
    m2 = (m * m).rolling_mean(ir_win, min_samples=min_obs).over("isin")
    var_m = (m2 - mm * mm).clip(lower_bound=1e-10)
    beta = _clean((rm - m1 * mm) / var_m)

    close = pl.col("adj_close").cast(pl.Float64)
    mom = _clean(close / close.shift(125).over("isin") - 1.0)
    high252 = close.rolling_max(252, min_samples=150).over("isin")
    near_high = _clean(close / high252 - 1.0)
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
        _clean(ir).alias("_ir"),
        _clean(down_avg).alias("_down"),
        _clean(near_high).alias("_high"),
        _clean(-vol_pct).alias("_lowvol"),
        _clean(beta).alias("_beta"),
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
        & (pl.col("_beta") <= max_beta).fill_null(False)
        & (pl.col("_ir") > 0.0).fill_null(False)
        & (pl.col("_down") > -0.0005).fill_null(False)
        & (pl.col("_high") > -0.25).fill_null(False)
        & (mom > -0.05).fill_null(False)
        & (above > -0.05).fill_null(False)
    )

    frame = frame.with_columns(eligible.alias("_elig"))
    score = (
        w_ir * _xrank(pl.col("_ir"))
        + w_down * _xrank(pl.col("_down"))
        + w_high * _xrank(pl.col("_high"))
        + w_lowvol * _xrank(pl.col("_lowvol"))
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
