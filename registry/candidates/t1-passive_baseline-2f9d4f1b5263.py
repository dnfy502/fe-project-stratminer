"""Step 8: CALIBRATION BASELINE - passive equal-weight tradable universe.

Purpose (transparent, logged like any other trial)
--------------------------------------------------
The trim-top-trades gate scores a strategy's *per-position* annualised Sharpe
after deleting its best 5% of trades.  No amount of diversification or holding
period changes that number; only the forward drift-to-volatility ratio of the
selected names does.  Before spending more trials on selection ideas it is
therefore essential to know the ceiling: what does a passive equal-weight
basket of the entire tradable train-split universe score?

If this baseline scores near the 0.5 gate threshold, then index-like segment
beta is the dominant term and selection must merely avoid destroying it.  If it
scores far below, then no long-only NSE trend construction in this sample can
plausibly clear the gate and the island must say so rather than keep fitting.

Causality: point-in-time tradability and bar count only - no future data.
"""

import polars as pl


def _int(params, key, default, minimum=2):
    value = int(params.get(key, default))
    if value < minimum:
        raise ValueError(f"{key} must be >= {minimum}, got {value}")
    return value


def generate_signals(panel, params):
    min_history = _int(params, "min_history", 260)

    frame = panel.sort(["isin", "trade_date"])
    history = pl.col("trade_date").rank("dense").over("isin")
    tradable = pl.col("tradable_mask").cast(pl.Boolean, strict=False).fill_null(False)

    ok = tradable & (history > min_history) & (pl.col("adj_close") > 0.0).fill_null(False)

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        pl.when(ok).then(pl.lit(1.0)).otherwise(None).cast(pl.Float64).alias("signal"),
    )
