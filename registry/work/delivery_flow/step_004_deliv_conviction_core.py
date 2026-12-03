"""Step 4: low-turnover delivery-conviction core (tight spread, silent accumulation).

Economic rationale
------------------
The Tier 2 base/stress cost regimes charge the exact Indian schedule
(23.78 bps statutory + DP) plus the Corwin-Schultz half-spread on *every* side.
Step 2's flow-surge book turned over 11x a year and lost 11 points of CAGR to
that friction; step 3 cut turnover but bought weakness in a trending tape.
The lesson is that this island must earn its alpha on a *low-turnover core*:
few decisions, cheap names, and a holding period long enough that one round
trip of cost is amortised.

The core is built on genuine cash-market accumulation rather than price:

* ``dp_z20`` - the 20-day mean of a name's 60-day delivery-share z-score.  This
  is the strength and persistence of institutional absorption of supply.
* ``silent`` - accumulation that has *not yet* been paid for in price: the
  60-day return is subdued while delivery share expands.  Institutions that
  are still building a position leave this footprint, and it is orthogonal to
  the momentum books of island 1.
* ``dv_trend`` - delivered value (qty x price) rising versus its own 60-day
  mean, normalised by turnover so it is not simply a large-cap size proxy.
* Cost quality: bottom-third spread percentile and upper-half ADV.  Cheap
  names are mandatory at 24 bps round trip, and the tightest-spread names also
  have the smallest real slippage in the stress regime.

Distribution is penalised: names whose delivery share is fading while volume
spikes are dropped, which converts the book into cash when accumulation
conviction dries up.

Causality: trailing windows over ("isin"); same-day cross-sectional ranks over
("trade_date").  No future information.
"""

import polars as pl

_EPS = 1e-9


def _first_present(columns, names):
    for name in names:
        if name in columns:
            return name
    return None


def _xrank(expr):
    return expr.rank(method="average").over("trade_date") / expr.count().over(
        "trade_date"
    )


def _clean(expr):
    return pl.when(expr.is_finite()).then(expr).otherwise(None)


def _zs(expr, window, min_samples):
    mean = expr.rolling_mean(window_size=window, min_samples=min_samples).over("isin")
    std = expr.rolling_std(window_size=window, min_samples=min_samples).over("isin")
    return _clean((expr - mean) / (std + 1e-6)).clip(-4.0, 4.0)


def generate_signals(panel, params):
    dp_col = _first_present(panel.columns, ("delivered_pct", "deliv_per"))
    dq_col = _first_present(panel.columns, ("delivered_qty", "deliv_qty"))
    spread_col = _first_present(panel.columns, ("cs_spread_bps", "spread_proxy_bps"))
    adv_col = _first_present(panel.columns, ("adv_20d_lacs", "adv_20d_inr"))
    tradable_col = _first_present(panel.columns, ("tradable", "tradable_mask"))
    lock_col = _first_present(panel.columns, ("is_limit_locked", "limit_lock_mask"))

    z_win = int(params.get("z_win", 60))
    acc_win = int(params.get("acc_win", 20))
    min_history = int(params.get("min_history", 250))

    min_adv_pct = float(params.get("min_adv_pct", 0.50))
    max_spread_pct = float(params.get("max_spread_pct", 0.34))
    max_vol_pct = float(params.get("max_vol_pct", 0.90))

    min_acc = float(params.get("min_acc", 0.35))
    max_r60 = float(params.get("max_r60", 9.0))

    w_acc = float(params.get("w_acc", 0.40))
    w_silent = float(params.get("w_silent", 0.20))
    w_dv = float(params.get("w_dv", 0.20))
    w_tight = float(params.get("w_tight", 0.20))

    harvest_r10_z = float(params.get("harvest_r10_z", 2.2))
    harvest_dist = float(params.get("harvest_dist", 0.12))

    frame = panel
    float_cols = [name for name, dt in frame.schema.items() if dt.is_float()]
    if float_cols:
        frame = frame.with_columns([pl.col(c).fill_nan(None) for c in float_cols])
    frame = frame.sort(["isin", "trade_date"])

    dp_raw = pl.col(dp_col).cast(pl.Float64)
    median_dp = frame.select(dp_raw.median()).item()
    scale = 100.0 if (median_dp is not None and median_dp > 1.5) else 1.0
    dp = (dp_raw / scale).clip(0.0, 1.0)
    dp = pl.when((pl.col("volume") > 0.0) & (pl.col(dq_col) > 0.0)).then(dp).otherwise(
        None
    )

    dp_z = _zs(dp, z_win, z_win // 2)
    dp_z20 = dp_z.rolling_mean(window_size=acc_win, min_samples=acc_win // 2).over(
        "isin"
    )

    dv = (pl.col(dq_col).cast(pl.Float64) * pl.col("adj_close").cast(pl.Float64)).clip(
        lower_bound=1.0
    )
    log_dv = dv.log()
    dv_ratio = log_dv - log_dv.rolling_mean(
        window_size=z_win, min_samples=z_win // 2
    ).over("isin")
    dv_trend = dv_ratio.rolling_mean(
        window_size=acc_win, min_samples=acc_win // 2
    ).over("isin")

    close = pl.col("adj_close").cast(pl.Float64)
    r60 = _clean(close / close.shift(60).over("isin") - 1.0)
    r10 = close / close.shift(10).over("isin") - 1.0
    r10_z = _zs(_clean(r10), z_win, z_win // 2)
    ma20 = close.rolling_mean(window_size=20, min_samples=20).over("isin")
    dist_fast = _clean(close / ma20 - 1.0)

    log_vol = (pl.col("volume").cast(pl.Float64) + 1.0).log()
    vol_z = _zs(log_vol, 60, 30)

    adv_pct = _xrank(pl.col(adv_col).cast(pl.Float64)) if adv_col else None
    spread_pct = _xrank(pl.col(spread_col).cast(pl.Float64)) if spread_col else None
    vol_pct = _xrank(pl.col("vol_20d").cast(pl.Float64))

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

    silent = -(r60.abs()) if max_r60 > 1.0 else -r60
    churn = _zs(_clean(dp_z), z_win, z_win // 2) * vol_z

    harvest = (r10_z > harvest_r10_z) & (dist_fast > harvest_dist)

    eligible = (
        tradable
        & unlocked
        & (history > min_history)
        & dp_z20.is_not_null()
        & (dp_z20 > min_acc)
        & dv_trend.is_not_null()
        & r60.is_not_null()
        & ~harvest.fill_null(False)
    )
    if adv_pct is not None:
        eligible = eligible & (adv_pct > min_adv_pct).fill_null(False)
    if spread_pct is not None:
        eligible = eligible & (spread_pct < max_spread_pct).fill_null(False)
    eligible = eligible & (vol_pct < max_vol_pct).fill_null(False)

    frame = frame.with_columns(
        _clean(dp_z20).alias("_acc"),
        _clean(silent).alias("_silent"),
        _clean(dv_trend).alias("_dv"),
        (_clean(spread_pct) if spread_pct is not None else pl.lit(None)).alias("_spr"),
        _clean(churn).alias("_churn"),
        eligible.alias("_elig"),
    )

    score = (
        w_acc * _xrank(pl.col("_acc"))
        + w_silent * _xrank(pl.col("_silent"))
        + w_dv * _xrank(pl.col("_dv"))
        + w_tight * _xrank(-pl.col("_spr"))
        - 0.10 * _xrank(pl.col("_churn"))
    )

    keep = pl.col("_elig") & score.is_finite() & (score > 0.0)

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        pl.when(keep).then(score).otherwise(None).cast(pl.Float64).alias("signal"),
    )
