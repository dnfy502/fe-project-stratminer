"""Step 7: graded market-z exposure gate (invested when the average stock is at
or below its short-term mean, cash when the tape is stretched) + deep-dip
selection.

Diagnosis after steps 1-6: in 2020-2023 NSE the binding problem is not trade
selection but *cash drag* -- the sample is a powerful bull market, so any
strategy that is only invested on rare washouts (steps 1/5: 8-10% average
exposure) earns a decent per-unit-of-risk Sharpe (0.67) but nowhere near the
passive 1.25.  Steps 2/6 show the 1-3 week cross-sectional reversal tilt itself
is roughly alpha-neutral versus the basket.

So keep the mean-reversion *timing* but make it continuous instead of rare:
exposure fades smoothly from 1.0 when the cross-sectional mean z-score of the
liquid universe is -0.6 or below to 0.0 when it is +0.6 or above.  The book is
therefore invested during and after dips and steps aside only when the tape is
stretched -- the opposite of an always-invested trend book.  Names are chosen
by depth of short-term dislocation and sized by conviction, so exits happen into
strength and the payoff distribution stays symmetric.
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
    z_cap = _f(params, "z_cap", 0.60)      # exposure 0 at/above this market z
    z_full = _f(params, "z_full", -0.60)   # exposure 1 at/below this market z
    top_n = _i(params, "top_n", 12)
    z_win = _i(params, "z_win", 20)
    conv_scale = _f(params, "conv_scale", 1.5)
    conv_lo = _f(params, "conv_lo", 0.30)
    conv_hi = _f(params, "conv_hi", 1.6)
    min_adv = _f(params, "min_adv_inr", 1.0e8)
    max_spread = _f(params, "max_spread_bps", 55.0)
    max_vol = _f(params, "max_vol_20d", 0.055)
    e_max = _f(params, "e_max", 1.0)

    if not (z_full < z_cap):
        raise ValueError("z_full must be below z_cap")

    frame = panel
    float_cols = [n for n, dt in frame.schema.items() if dt.is_float()]
    if float_cols:
        frame = frame.with_columns([pl.col(c).fill_nan(None) for c in float_cols])
    frame = frame.sort(["isin", "trade_date"])

    close = pl.col("adj_close").cast(pl.Float64)
    frame = frame.with_columns(
        close.rolling_mean(window_size=z_win, min_samples=z_win).over("isin").alias("_m20"),
        close.rolling_std(window_size=z_win, min_samples=z_win).over("isin").alias("_s20"),
        close.rolling_mean(window_size=200, min_samples=200).over("isin").alias("_sma200"),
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
    frame = frame.with_columns(
        pl.when(pl.col("_usable") & pl.col("_z").is_not_null())
        .then(pl.col("_z").clip(-4.0, 4.0))
        .otherwise(pl.lit(None, dtype=pl.Float64))
        .mean()
        .over("trade_date")
        .alias("_mz")
    )
    frame = frame.with_columns(
        ((z_cap - pl.col("_mz")) / (z_cap - z_full))
        .clip(lower_bound=0.0, upper_bound=1.0)
        .mul(e_max)
        .alias("_exposure")
    )

    eligible = (
        pl.col("_usable")
        & (close > pl.col("_sma200"))
        & pl.col("_z").is_not_null()
        & pl.col("_exposure").is_not_null()
    )
    conv = ((-pl.col("_z")) / conv_scale).clip(lower_bound=conv_lo, upper_bound=conv_hi)
    signal = pl.when(eligible).then((pl.col("_exposure") / float(top_n)) * conv).otherwise(
        pl.lit(None, dtype=pl.Float64)
    )

    return frame.select(
        pl.col("trade_date"),
        pl.col("isin"),
        signal.cast(pl.Float64).alias("signal"),
    )
