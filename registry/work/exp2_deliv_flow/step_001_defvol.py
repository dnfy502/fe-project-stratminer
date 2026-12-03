"""Step 1: signed delivery accumulation + defensive low-vol tilt (flow, not price).

Hypothesis
----------
The baseline `deliv_m_c10_exp2` buys raw delivery-money surges and therefore
buys *panic block liquidation* in March 2020 (delivery share spikes on the way
down), which is where its -34% COVID drawdown and its thin trimmed Sharpe come
from.  Institutional accumulation can be separated from liquidation with the
close-location value (CLV): delivered stock taken in on a day that closes in
the upper half of its range is absorption; the same delivery money on a day
that closes on the lows is distribution into weakness.

Mechanism
---------
* ``flow_bal``: 20-day sum of CLV-signed delivery money / 20-day total delivery
  money -> in [-1, 1].  Positive means the delivered stock was accumulated on
  up-closes, negative means blocks were dumped into down-closes.
* ``persist``: fraction of the last 20 sessions where delivery share stayed
  above its own 120-day median -> multi-day absorption, not a one-day print.
* ``money_z``: 60-day z-score of log delivery money -> the surge itself.
* ``tight``: cross-sectional spread rank -> execution quality gate/score.
* Regime defence: a market series is built from same-day cross-sectional
  aggregates (equal-weight market return and median vol_20d).  When the market
  sits >3% below its 60-day high, the eligible set is progressively restricted
  to the lower-volatility part of the delivery cohort, so the book keeps
  rotating instead of hiding in cash, but its crash beta falls.

All windows are trailing per ISIN; cross-sectional ranks are same-day only.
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
    min_history = int(params.get("min_history", 260))
    min_adv_pct = float(params.get("min_adv_pct", 0.35))
    max_adv_pct = float(params.get("max_adv_pct", 0.97))
    max_spread_pct = float(params.get("max_spread_pct", 0.75))

    min_money_z = float(params.get("min_money_z", 0.6))
    min_dp_rel = float(params.get("min_dp_rel", -0.05))
    min_flow = float(params.get("min_flow", 0.0))
    min_persist = float(params.get("min_persist", 0.45))
    max_ov_z = float(params.get("max_ov_z", 2.0))

    w_money = float(params.get("w_money", 0.34))
    w_flow = float(params.get("w_flow", 0.26))
    w_persist = float(params.get("w_persist", 0.22))
    w_tight = float(params.get("w_tight", 0.10))
    w_lowvol = float(params.get("w_lowvol", 0.08))

    vol_cap_base = float(params.get("vol_cap_base", 0.85))
    vol_cap_stress = float(params.get("vol_cap_stress", 0.45))
    stress_lo = float(params.get("stress_lo", 0.03))
    stress_hi = float(params.get("stress_hi", 0.10))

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

    dp_mean = dp.rolling_mean(window_size=120, min_samples=60).over("isin")
    dp_rel = _clean(dp / (dp_mean + 1e-4) - 1.0).clip(-1.0, 3.0)
    p_win = int(params.get("persist_win", 20))
    dp_hi = (dp > dp_mean).cast(pl.Float64)
    persist = dp_hi.rolling_mean(window_size=p_win, min_samples=p_win // 2).over("isin")

    ov = px / px.shift(10).over("isin") - 1.0
    ov_m = ov.rolling_mean(window_size=z_win, min_samples=z_win // 2).over("isin")
    ov_s = ov.rolling_std(window_size=z_win, min_samples=z_win // 2).over("isin")
    ov_z = _clean((ov - ov_m) / (ov_s + 1e-4)).clip(-4.0, 4.0)

    adv_pct = _xrank(pl.col("adv_20d_inr").cast(pl.Float64))
    spread_pct = _xrank(pl.col("spread_proxy_bps").cast(pl.Float64))
    vol_pct = _xrank(pl.col("vol_20d").cast(pl.Float64))

    # --- market regime from same-day cross-sectional aggregates -------------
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
        ).alias("_mdd")
    )
    mkt = mkt.select(
        pl.col("trade_date"),
        (
            ((pl.col("_mdd") + stress_lo) / (stress_hi - stress_lo))
            .clip(0.0, 1.0)
            .fill_null(0.0)
        ).alias("_stress"),
    )
    frame = frame.join(mkt, on="trade_date", how="left")

    stress = pl.col("_stress").fill_null(0.0)
    vol_cap = vol_cap_base - (vol_cap_base - vol_cap_stress) * stress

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
        & flow_bal.is_not_null()
        & (flow_bal >= min_flow)
        & persist.is_not_null()
        & (persist >= min_persist)
        & ov_z.is_not_null()
        & (ov_z <= max_ov_z)
        & (adv_pct > min_adv_pct).fill_null(False)
        & (adv_pct < max_adv_pct).fill_null(False)
        & (spread_pct < max_spread_pct).fill_null(False)
        & (vol_pct <= vol_cap).fill_null(False)
    )

    frame = frame.with_columns(
        _clean(money_z).alias("_mz"),
        _clean(flow_bal).alias("_fb"),
        _clean(persist).alias("_ps"),
        _clean(spread_pct).alias("_spr"),
        _clean(vol_pct).alias("_vp"),
        eligible.alias("_elig"),
    )

    score = (
        w_money * _xrank(pl.col("_mz"))
        + w_flow * _xrank(pl.col("_fb"))
        + w_persist * _xrank(pl.col("_ps"))
        + w_tight * _xrank(-pl.col("_spr"))
        + w_lowvol * _xrank(-pl.col("_vp"))
    )

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        pl.when(pl.col("_elig") & score.is_finite())
        .then(score)
        .otherwise(None)
        .cast(pl.Float64)
        .alias("signal"),
    )
