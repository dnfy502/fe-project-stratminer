"""Step 1: buy short-term oversold dips inside a structural uptrend, exit to cash
at mean reversion.

Economic rationale (NSE delivery, ~24 bps round trip):
Liquid large/mid caps in a confirmed structural uptrend (price above a rising
200d mean) that get temporarily sold off for 1-3 weeks (close z-score below its
20d mean, negative 10d return) tend to rebound as the transient supply is
absorbed.  Sizing is deepest when the stock is most dislocated and fades as it
approaches its mean, and the name is dropped (cash) once it trades above its 20d
mean.  This produces a high-win-rate, symmetric payoff distribution, so removing
the luckiest 5% of trades should barely dent the edge -- the opposite of
right-skewed momentum.

Causality: only trailing rolling windows over isin and same-day cross-section.
"""

import polars as pl

_EPS = 1e-9


def _f(params, key, default):
    return float(params.get(key, default))


def _i(params, key, default, minimum=2):
    value = int(params.get(key, default))
    if value < minimum:
        raise ValueError(f"{key} must be >= {minimum}, got {value}")
    return value


def generate_signals(panel: pl.DataFrame, params: dict) -> pl.DataFrame:
    z_entry = _f(params, "z_entry", 0.0)      # exit once z >= this
    z_full = _f(params, "z_full", -1.5)       # full size at/below this z
    z_floor = _f(params, "z_floor", -5.0)     # avoid falling knives
    base_w = _f(params, "base_w", 0.085)
    min_mult = _f(params, "min_mult", 0.25)
    trend_win = _i(params, "trend_win", 200)
    z_win = _i(params, "z_win", 20)
    pb_win = _i(params, "pb_win", 10)
    min_adv = _f(params, "min_adv_inr", 4.0e8)
    max_spread = _f(params, "max_spread_bps", 35.0)
    max_vol = _f(params, "max_vol_20d", 0.06)

    if z_full >= z_entry:
        raise ValueError("z_full must be below z_entry")

    frame = panel
    float_cols = [n for n, dt in frame.schema.items() if dt.is_float()]
    if float_cols:
        frame = frame.with_columns([pl.col(c).fill_nan(None) for c in float_cols])
    frame = frame.sort(["isin", "trade_date"])

    close = pl.col("adj_close").cast(pl.Float64)
    sma_trend = close.rolling_mean(window_size=trend_win, min_samples=trend_win).over("isin")
    sma_trend_prev = sma_trend.shift(20).over("isin")
    mean_short = close.rolling_mean(window_size=z_win, min_samples=z_win).over("isin")
    std_short = close.rolling_std(window_size=z_win, min_samples=z_win).over("isin")
    z = (close - mean_short) / (std_short + _EPS)
    ret_pb = close / close.shift(pb_win).over("isin") - 1.0

    trend_ok = (close > sma_trend) & (sma_trend > sma_trend_prev)
    liquid = (pl.col("adv_20d_inr") >= min_adv) & (pl.col("spread_proxy_bps") <= max_spread)
    vol_ok = pl.col("vol_20d") <= max_vol
    eligible = (
        pl.col("tradable_mask").fill_null(False)
        & ~pl.col("limit_lock_mask").fill_null(False)
        & liquid
        & vol_ok
        & trend_ok
    )

    # conviction: 1.0 at/below z_full, fading to min_mult as z -> z_entry
    span = z_entry - z_full
    conv = ((z_entry - z) / span).clip(lower_bound=min_mult, upper_bound=1.0)
    setup = (z <= z_entry) & (z >= z_floor) & (ret_pb < 0.0)

    signal = pl.when(eligible & setup).then((conv * base_w).clip(0.0, base_w)).otherwise(None)

    out = frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        signal.cast(pl.Float64).alias("signal"),
    )
    return out
