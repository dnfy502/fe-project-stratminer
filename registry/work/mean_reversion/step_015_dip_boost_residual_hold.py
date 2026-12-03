"""Step 15: dip-boost with residual hold -- high-win-rate reversion harvesting.

Verification calibration (delivery_accum_dip): base-cost Sharpe 0.235, win rate
only 0.40, payoff 1.67, average hold 16.7 days, trimmed Sharpe -0.46.  Two hard
lessons:

1. exiting when the *entry* signal decays (rather than when the *price* has
   reverted) produces a 40% win rate and a right-skewed PnL -- exactly the
   distribution the trim gate deletes;
2. base (India statutory + DP) costs cost roughly 0.4 Sharpe at 5x turnover, so
   turnover must be pushed down and trading must be coarse-grained.

Redesign the position rule so the exit is a *reversion*, not a signal decay:
every liquid name in an uptrend that is at or below its 20d mean carries a small
"residual" weight (the trade stays alive), and the weight is *boosted* in
proportion to how dislocated the name is.  Names are dropped only once they are
overbought (z >= +0.5), i.e. the position is closed after the reversion has
happened, which mechanically raises the win rate and caps the gains.  Exposure
is low (about a sixth of capital) when no names are dislocated and rises toward
fully invested when dips are widespread, so cash is held only when it should be.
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
    z_entry = _f(params, "z_entry", -0.5)
    z_full = _f(params, "z_full", -2.0)
    z_hold = _f(params, "z_hold", 0.5)
    resid = _f(params, "resid", 0.15)
    top_n = _i(params, "top_n", 15)
    z_win = _i(params, "z_win", 20)
    trend_win = _i(params, "trend_win", 200)
    base_w = _f(params, "base_w", 0.0)  # 0 -> 1/top_n
    min_adv = _f(params, "min_adv_inr", 1.0e8)
    max_spread = _f(params, "max_spread_bps", 45.0)
    max_vol = _f(params, "max_vol_20d", 0.05)
    use_trend = bool(int(_f(params, "use_trend", 1)))

    if not (z_full < z_entry < z_hold):
        raise ValueError("require z_full < z_entry < z_hold")
    if not (0.0 < resid <= 1.0):
        raise ValueError("resid must be in (0, 1]")

    bw = base_w if base_w > 0.0 else 1.0 / float(top_n)

    frame = panel
    float_cols = [n for n, dt in frame.schema.items() if dt.is_float()]
    if float_cols:
        frame = frame.with_columns([pl.col(c).fill_nan(None) for c in float_cols])
    frame = frame.sort(["isin", "trade_date"])

    close = pl.col("adj_close").cast(pl.Float64)
    frame = frame.with_columns(
        close.rolling_mean(window_size=z_win, min_samples=z_win).over("isin").alias("_m20"),
        close.rolling_std(window_size=z_win, min_samples=z_win).over("isin").alias("_s20"),
        close.rolling_mean(window_size=trend_win, min_samples=trend_win).over("isin").alias("_sma200"),
    )
    frame = frame.with_columns(
        ((close - pl.col("_m20")) / (pl.col("_s20") + _EPS)).alias("_z"),
        (
            pl.col("tradable_mask").fill_null(False)
            & pl.col("limit_lock_mask").fill_null(False).not_()
            & (pl.col("adv_20d_inr") >= min_adv)
            & (pl.col("spread_proxy_bps") <= max_spread)
            & (pl.col("vol_20d") <= max_vol)
        ).alias("_usable"),
    )

    conv = ((z_entry - pl.col("_z")) / (z_entry - z_full)).clip(lower_bound=0.0, upper_bound=1.0)
    weight_mult = resid + (1.0 - resid) * conv
    hold = pl.col("_usable") & (pl.col("_z") < z_hold) & pl.col("_z").is_not_null()
    if use_trend:
        hold = hold & (close > pl.col("_sma200"))

    signal = pl.when(hold).then(bw * weight_mult).otherwise(pl.lit(None, dtype=pl.Float64))

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        signal.cast(pl.Float64).alias("signal"),
    )
