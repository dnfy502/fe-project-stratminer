"""Step 19: mid-cap delivery-share surges (percentile ranks fixed to be liquid-universe based).

Economic rationale
------------------
The delivery-surge book that works best uses *delivered money*
(``delivered_qty * price``) relative to its own 60-day norm.  That quantity is
mechanically large only in the most heavily traded names, so the strategy is
effectively a mega-cap flow book - good Sharpe (1.4 base) but highly correlated
with broad-cap baskets.  A genuinely different, less crowded slice of the tape
has to be measured with a *scale-free* statistic.

This candidate therefore uses delivery *share* expansion (``dp_rel``, today's
delivered percentage relative to its own 60-day mean) and the persistence of the
delivery-share z-score, both of which are independent of how many rupees trade.
The ADV and spread percentiles here are computed **only across tradable rows**,
so "the 25th-65th ADV percentile" is a true mid-cap band rather than a slice of
the mostly untradable tail of the panel - the bug that made earlier mid-cap
attempts emit no signals at all.

The economics: in mid-caps the marginal investor is a domestic institution
building a position through the cash market, and delivery share is the cleanest
public footprint.  Because these names are less covered, the drift that follows
a sustained delivery-share expansion should be more idiosyncratic - and hence
less correlated with the broad low-volatility baskets of the other islands -
even though absolute returns are lower.

Cost discipline: tight-spread half of the liquid universe, a 60-day minimum hold
and monthly rebalance keep turnover near 4x so the 23.78 bps statutory + DP +
spread round trip is amortised.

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


def _zs(expr, window=60, min_samples=30):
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
    min_history = int(params.get("min_history", 250))
    min_adv_pct = float(params.get("min_adv_pct", 0.25))
    max_adv_pct = float(params.get("max_adv_pct", 0.65))
    max_spread_pct = float(params.get("max_spread_pct", 0.50))

    min_dp_rel = float(params.get("min_dp_rel", 0.10))
    min_pshare = float(params.get("min_pshare", 0.15))
    max_ov_z = float(params.get("max_ov_z", 2.0))

    w_share = float(params.get("w_share", 0.45))
    w_persist = float(params.get("w_persist", 0.30))
    w_tight = float(params.get("w_tight", 0.25))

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

    dp_mean = dp.rolling_mean(window_size=z_win, min_samples=z_win // 2).over("isin")
    dp_rel = _clean(dp / (dp_mean + 1e-4) - 1.0).clip(-1.0, 3.0)
    dp_z = _zs(dp, z_win, z_win // 2)
    pshare = dp_z.rolling_mean(window_size=10, min_samples=5).over("isin")

    close = pl.col("adj_close").cast(pl.Float64)
    ov = close / close.shift(10).over("isin") - 1.0
    ov_z = _zs(_clean(ov), z_win, z_win // 2)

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

    # Percentile ranks restricted to tradable, liquid rows: null out everything
    # else so the band means what it says.
    adv_expr = (
        pl.when(tradable & (pl.col(adv_col).cast(pl.Float64) > 0.0))
        .then(pl.col(adv_col).cast(pl.Float64))
        .otherwise(None)
    )
    spread_expr = (
        pl.when(tradable & (pl.col(spread_col).cast(pl.Float64) >= 0.0))
        .then(pl.col(spread_col).cast(pl.Float64))
        .otherwise(None)
    )
    adv_pct = _xrank(adv_expr) if adv_col else None
    spread_pct = _xrank(spread_expr) if spread_col else None

    eligible = (
        tradable
        & unlocked
        & (history > min_history)
        & dp_rel.is_not_null()
        & (dp_rel >= min_dp_rel)
        & pshare.is_not_null()
        & (pshare >= min_pshare)
        & ov_z.is_not_null()
        & (ov_z <= max_ov_z)
    )
    if adv_pct is not None:
        eligible = (
            eligible
            & (adv_pct > min_adv_pct).fill_null(False)
            & (adv_pct < max_adv_pct).fill_null(False)
        )
    if spread_pct is not None:
        eligible = eligible & (spread_pct < max_spread_pct).fill_null(False)

    frame = frame.with_columns(
        _clean(dp_rel).alias("_dpr"),
        _clean(pshare).alias("_ps"),
        (_clean(spread_pct) if spread_pct is not None else pl.lit(None)).alias("_spr"),
        eligible.alias("_elig"),
    )

    score = (
        w_share * _xrank(pl.col("_dpr"))
        + w_persist * _xrank(pl.col("_ps"))
        + w_tight * _xrank(-pl.col("_spr"))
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
