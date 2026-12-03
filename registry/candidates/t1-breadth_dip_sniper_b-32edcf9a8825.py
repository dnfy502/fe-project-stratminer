"""Step 3: breadth-gated market dip sniper (opportunistic cash timing).

Diagnosis of steps 1-2: cross-sectional 1-3 week reversal inside NSE 2020-2023
uptrends had *negative* alpha versus simply holding the basket (Tier 1 Sharpe
0.40 / 0.69 vs passive 1.25) while burning 19x turnover.  In this sample the
1-3 week cross-section is dominated by continuation, not reversal.

Pivot to where mean reversion actually lives in this market: the *aggregate*
dislocation.  When broad-universe breadth (share of liquid names above their
50d mean) washes out, forward multi-week index returns are strongly positive;
when breadth is stretched, the market is extended and cash is the better
position.  We therefore size total exposure from breadth and deploy it into the
most dislocated liquid names, taking the money off the table as breadth heals.
Because exposure is a slow-moving function of breadth, turnover stays low and
the resulting returns are genuinely orthogonal to always-invested trend books.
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
    b_lo = _f(params, "breadth_lo", 0.30)     # fully invested at/below this
    b_hi = _f(params, "breadth_hi", 0.60)     # minimum exposure at/above this
    e_min = _f(params, "e_min", 0.15)
    e_max = _f(params, "e_max", 1.0)
    top_n = _i(params, "top_n", 15)
    z_win = _i(params, "z_win", 20)
    trend_win = _i(params, "trend_win", 200)
    conv_scale = _f(params, "conv_scale", 1.5)
    min_adv = _f(params, "min_adv_inr", 1.0e8)
    max_spread = _f(params, "max_spread_bps", 60.0)
    max_vol = _f(params, "max_vol_20d", 0.055)
    sma_win = _i(params, "breadth_sma", 50)

    if not (b_lo < b_hi):
        raise ValueError("breadth_lo must be < breadth_hi")

    frame = panel
    float_cols = [n for n, dt in frame.schema.items() if dt.is_float()]
    if float_cols:
        frame = frame.with_columns([pl.col(c).fill_nan(None) for c in float_cols])
    frame = frame.sort(["isin", "trade_date"])

    close = pl.col("adj_close").cast(pl.Float64)
    sma_mkt = close.rolling_mean(window_size=sma_win, min_samples=sma_win).over("isin")
    mean_short = close.rolling_mean(window_size=z_win, min_samples=z_win).over("isin")
    std_short = close.rolling_std(window_size=z_win, min_samples=z_win).over("isin")
    z = (close - mean_short) / (std_short + _EPS)
    sma_long = close.rolling_mean(window_size=trend_win, min_samples=trend_win).over("isin")

    liquid = (pl.col("adv_20d_inr") >= min_adv) & (pl.col("spread_proxy_bps") <= max_spread)
    usable = (
        pl.col("tradable_mask").fill_null(False)
        & ~pl.col("limit_lock_mask").fill_null(False)
        & liquid
        & pl.col("vol_20d").is_not_null()
    )
    above = (close > sma_mkt).cast(pl.Float64)
    flag = (
        pl.when(usable)
        .then(above)
        .otherwise(pl.lit(None, dtype=pl.Float64))
    )
    breadth = flag.mean().over("trade_date")

    frac = ((b_hi - breadth) / (b_hi - b_lo)).clip(lower_bound=0.0, upper_bound=1.0)
    exposure = e_min + (e_max - e_min) * frac

    eligible = usable & (pl.col("vol_20d") <= max_vol) & (close > sma_long)
    conv = ((-z) / conv_scale).clip(lower_bound=0.25, upper_bound=1.4)
    base = exposure / float(top_n)

    signal = pl.when(eligible & z.is_not_null()).then(base * conv).otherwise(None)

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        signal.cast(pl.Float64).alias("signal"),
    )
