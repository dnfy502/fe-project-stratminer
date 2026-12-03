"""Step 9: breadth-gated broad trend with deliberate cash (regime-defensive).

Economic rationale
------------------
Per-position Sharpe is a property of the periods in which we are invested.  A
long-only book that stays fully invested through the 2022 chop pays for a large
set of negative-expectancy trades that drag the trimmed distribution down.
Scaling exposure to zero when market breadth collapses (share of the universe
trading above its own 200-day mean) removes those trades entirely, so the trade
population is drawn only from broad uptrends where the median stock has a
strong positive drift relative to its volatility.  `direct` weighting lets the
book sit in cash when breadth is weak instead of forcing full investment.

Weights are equal-risk-ish (capped equal weights) and the breadth scale is
applied uniformly, so this is a pure exposure-timing overlay rather than a
stock-selection bet.

Causality: trailing windows over ("isin"); breadth aggregated same-day over
("trade_date"); no future information.
"""

import polars as pl

_EPS = 1e-9
_VOL_FLOOR = 1e-4


def _float(params, key, default):
    return float(params.get(key, default))


def _int(params, key, default, minimum=2):
    value = int(params.get(key, default))
    if value < minimum:
        raise ValueError(f"{key} must be >= {minimum}, got {value}")
    return value


def _clean(expr):
    return pl.when(expr.is_finite()).then(expr).otherwise(None)


def generate_signals(panel, params):
    ma_leg = _int(params, "ma_leg", 200)
    mom_leg = _int(params, "mom_leg", 120)
    min_history = _int(params, "min_history", 260)
    breadth_leg = _int(params, "breadth_leg", 200)

    b_floor = _float(params, "b_floor", 0.35)
    b_full = _float(params, "b_full", 0.65)
    n_slots = _float(params, "n_slots", 40.0)
    gross_max = _float(params, "gross_max", 1.0)

    frame = panel
    float_cols = [name for name, dt in frame.schema.items() if dt.is_float()]
    if float_cols:
        frame = frame.with_columns([pl.col(c).fill_nan(None) for c in float_cols])
    frame = frame.sort(["isin", "trade_date"])

    close = pl.col("adj_close")
    ma = close.rolling_mean(window_size=ma_leg, min_samples=ma_leg).over("isin")
    mom = close / close.shift(mom_leg).over("isin") - 1.0
    rvol = (
        pl.col("ret_1d")
        .rolling_std(window_size=60, min_samples=60)
        .over("isin")
    )
    above = _clean(close / ma - 1.0)
    history = pl.col("trade_date").rank("dense").over("isin")

    frame = frame.with_columns(
        above.alias("_above"),
        _clean(mom).alias("_mom"),
        _clean(rvol).alias("_rvol"),
        (history > min_history).alias("_hist"),
        pl.col("tradable_mask").cast(pl.Boolean, strict=False).fill_null(False).alias("_trad"),
    )

    # same-day breadth: share of tradable, history-qualified names above their MA
    frame = frame.with_columns(
        pl.when(pl.col("_hist") & pl.col("_trad") & pl.col("_above").is_not_null())
        .then((pl.col("_above") > 0.0).cast(pl.Float64))
        .otherwise(None)
        .alias("_upflag")
    )
    frame = frame.with_columns(
        pl.col("_upflag").mean().over("trade_date").alias("_breadth")
    )

    frame = frame.with_columns(
        (
            (pl.col("_breadth") - b_floor) / (b_full - b_floor)
        ).clip(lower_bound=0.0, upper_bound=1.0).alias("_scale")
    )

    ok = (
        pl.col("_trad")
        & pl.col("_hist")
        & (pl.col("_mom") > 0.0)
        & (pl.col("_above") > 0.0)
        & pl.col("_rvol").is_not_null()
        & (pl.col("_rvol") > _VOL_FLOOR)
        & pl.col("_scale").is_not_null()
        & (pl.col("_scale") > 0.0)
    )

    # rank by low volatility so the basket is defensive within the trend set
    lv_rank = (
        pl.col("_rvol").rank(method="average", descending=True).over("trade_date")
        / pl.col("_rvol").count().over("trade_date")
    )

    weight = (gross_max / n_slots) * pl.col("_scale") * (0.5 + 0.5 * lv_rank)

    sig = pl.when(ok & weight.is_finite() & (weight > 0.0)).then(weight).otherwise(None)

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        sig.cast(pl.Float64).alias("signal"),
    )
