"""Step 1: cash-gated institutional delivery accumulation book.

Economic rationale
------------------
NSE publishes the share of traded quantity that is actually settled into demat
accounts (``deliv_per``).  High delivery on a day means the buyer kept the
stock instead of squaring off intraday; a *sustained* rise in delivery share
relative to a name's own history is the closest public proxy for institutional
accumulation.  Pure speculators leave a low delivery share behind, so a
delivery-share collapse on heavy volume is a distribution/churn signal.

The score combines four causal, cross-sectional ranks:

* ``dp_z20``  - 20-day mean of the 60-day z-score of delivery share: sustained
  accumulation, not a single print.
* ``absorb``  - mean of ``dp_z * max(0, -ret_1d)``: high delivery on down days
  (smart money absorbing supply) versus high delivery only on up days.
* ``quiet``   - low realised 20-day vol (the accumulation is orderly).
* ``tight``   - low Corwin-Schultz style spread proxy (cheap to trade at NSE
  delivery costs).

Distribution churn (volume-spike days with a *falling* delivery share) is
subtracted, so retail-driven melt-ups are not bought.

Portfolio level: ``weighting=direct`` lets gross exposure scale with
*market-wide delivery breadth*.  When few names show genuine delivery
expansion the book sits partly in cash, which is what breaks the passive
long-only correlation and prevents the PnL from concentrating in a handful of
runaway winners.  A short-horizon overextension haircut banks profits on
stretched names, further tightening the per-trade return distribution.

Causality: every window is trailing over ("isin"); breadth and ranks are
same-day cross-sectional over ("trade_date").  No future information.
"""

import math

import polars as pl

_EPS = 1e-9


def _first_present(columns, names):
    for name in names:
        if name in columns:
            return name
    return None


def _xrank(expr):
    """Cross-sectional percentile rank in (0, 1]; nulls stay null."""

    return expr.rank(method="average").over("trade_date") / expr.count().over(
        "trade_date"
    )


def _clean(expr):
    return pl.when(expr.is_finite()).then(expr).otherwise(None)


def _sigmoid(x):
    return 1.0 / (1.0 + math.exp(-x))


def generate_signals(panel, params):
    dp_col = _first_present(panel.columns, ("delivered_pct", "deliv_per"))
    dq_col = _first_present(panel.columns, ("delivered_qty", "deliv_qty"))
    spread_col = _first_present(panel.columns, ("cs_spread_bps", "spread_proxy_bps"))
    adv_col = _first_present(panel.columns, ("adv_20d_lacs", "adv_20d_inr"))
    tradable_col = _first_present(panel.columns, ("tradable", "tradable_mask"))
    lock_col = _first_present(panel.columns, ("is_limit_locked", "limit_lock_mask"))

    z_win = int(params.get("z_win", 60))
    acc_win = int(params.get("acc_win", 20))
    min_history = int(params.get("min_history", 220))
    min_adv_pct = float(params.get("min_adv_pct", 0.2))
    max_spread_pct = float(params.get("max_spread_pct", 0.9))
    min_dp_z = float(params.get("min_dp_z", -0.5))

    w_acc = float(params.get("w_acc", 0.45))
    w_absorb = float(params.get("w_absorb", 0.25))
    w_quiet = float(params.get("w_quiet", 0.15))
    w_tight = float(params.get("w_tight", 0.15))
    w_churn = float(params.get("w_churn", 0.20))

    base_w = float(params.get("base_w", 0.030))
    span_w = float(params.get("span_w", 0.070))
    gate_floor = float(params.get("gate_floor", 0.35))
    gate_span = float(params.get("gate_span", 0.65))

    frame = panel
    float_cols = [name for name, dt in frame.schema.items() if dt.is_float()]
    if float_cols:
        frame = frame.with_columns([pl.col(c).fill_nan(None) for c in float_cols])
    frame = frame.sort(["isin", "trade_date"])

    # Delivery share as a fraction (NSE publishes percent; be unit-agnostic).
    dp_raw = pl.col(dp_col).cast(pl.Float64)
    median_dp = frame.select(dp_raw.median()).item()
    scale = 100.0 if (median_dp is not None and median_dp > 1.5) else 1.0
    dp = (dp_raw / scale).clip(0.0, 1.0)
    dp = pl.when(pl.col("volume") > 0.0).then(dp).otherwise(None)

    dq = pl.col(dq_col).cast(pl.Float64)
    dp = pl.when(dq.is_not_null() & (dq > 0.0)).then(dp).otherwise(dp)

    ret = pl.col("ret_1d").cast(pl.Float64).fill_null(0.0)

    dp_mean = dp.rolling_mean(window_size=z_win, min_samples=z_win // 2).over("isin")
    dp_std = dp.rolling_std(window_size=z_win, min_samples=z_win // 2).over("isin")
    dp_z = _clean((dp - dp_mean) / (dp_std + 1e-4)).clip(-4.0, 4.0)

    dp_z20 = dp_z.rolling_mean(window_size=acc_win, min_samples=acc_win // 2).over(
        "isin"
    )
    absorb = (dp_z * pl.max_horizontal(-ret, pl.lit(0.0))).rolling_mean(
        window_size=acc_win, min_samples=acc_win // 2
    ).over("isin")

    vol_pct = _xrank(pl.col("vol_20d").cast(pl.Float64))
    spread_pct = _xrank(pl.col(spread_col).cast(pl.Float64)) if spread_col else None
    adv_pct = _xrank(pl.col(adv_col).cast(pl.Float64)) if adv_col else None

    log_vol = (pl.col("volume").cast(pl.Float64) + 1.0).log()
    log_vol_mean = log_vol.rolling_mean(window_size=60, min_samples=30).over("isin")
    log_vol_std = log_vol.rolling_std(window_size=60, min_samples=30).over("isin")
    vol_z = _clean((log_vol - log_vol_mean) / (log_vol_std + 1e-6)).clip(-4.0, 4.0)
    churn = (vol_z * (0.5 - dp)).rolling_mean(
        window_size=5, min_samples=3
    ).over("isin")

    overshoot = (pl.col("adj_close") / pl.col("adj_close").shift(10).over("isin") - 1.0)
    ov_mean = overshoot.rolling_mean(window_size=z_win, min_samples=z_win // 2).over(
        "isin"
    )
    ov_std = overshoot.rolling_std(window_size=z_win, min_samples=z_win // 2).over(
        "isin"
    )
    ov_z = _clean((overshoot - ov_mean) / (ov_std + 1e-4)).clip(-4.0, 4.0)
    haircut = 1.0 / (1.0 + (2.0 * (ov_z - 1.2)).clip(-20.0, 20.0).exp())

    history = pl.col("trade_date").rank("dense").over("isin")
    tradable = (
        pl.col(tradable_col).cast(pl.Boolean, strict=False).fill_null(False)
        if tradable_col
        else pl.lit(True)
    )
    unlocked = (
        ~pl.col(lock_col).cast(pl.Boolean, strict=False).fill_null(False)
        if lock_col
        else pl.lit(True)
    )

    dp_z20_c = _clean(dp_z20)
    absorb_c = _clean(absorb)
    churn_c = _clean(churn)

    raw_eligible = (
        tradable
        & unlocked
        & (history > min_history)
        & dp_z20_c.is_not_null()
        & (dp_z20_c > min_dp_z)
        & (pl.col("vol_20d").cast(pl.Float64) > 1e-4).fill_null(False)
    )
    if adv_pct is not None:
        raw_eligible = raw_eligible & (adv_pct > min_adv_pct).fill_null(False)
    if spread_pct is not None:
        raw_eligible = raw_eligible & (spread_pct < max_spread_pct).fill_null(False)

    frame = frame.with_columns(
        dp_z20_c.alias("_acc"),
        _clean(absorb_c).alias("_absorb"),
        _clean(churn_c).alias("_churn"),
        _clean(vol_pct).alias("_volp"),
        (_clean(spread_pct) if spread_pct is not None else pl.lit(None)).alias(
            "_sprp"
        ),
        raw_eligible.alias("_elig"),
    )

    breadth = (
        pl.when(pl.col("_elig") & (pl.col("_acc") > 0.25))
        .then(1.0)
        .otherwise(0.0)
        .mean()
        .over("trade_date")
    )
    frame = frame.with_columns(breadth.alias("_breadth"))

    score = (
        w_acc * _xrank(pl.col("_acc"))
        + w_absorb * _xrank(pl.col("_absorb"))
        + w_quiet * _xrank(-pl.col("_volp"))
        + w_tight * _xrank(-pl.col("_sprp"))
        - w_churn * _xrank(pl.col("_churn"))
    )
    frame = frame.with_columns(_clean(score).alias("_score"))

    gate = (
        gate_floor
        + gate_span
        * ((pl.col("_breadth") - 0.30) / 0.30).clip(0.0, 1.0)
    ).clip(0.0, 1.0)

    rank_pct = _xrank(pl.col("_score"))
    target_w = gate * haircut * (base_w + span_w * rank_pct)

    keep = pl.col("_elig") & pl.col("_score").is_not_null() & (pl.col("_score") > 0.0)

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        pl.when(keep)
        .then(target_w.clip(0.0, 0.12))
        .otherwise(None)
        .cast(pl.Float64)
        .alias("signal"),
    )
