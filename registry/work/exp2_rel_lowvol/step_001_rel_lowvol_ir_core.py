"""Step 1 (island exp2_rel_lowvol): genuinely invested relative low-vol core.

Charter rationale
-----------------
Experiment 1's `ramp20` family earned a high Sharpe by applying a *hard absolute*
volatility ceiling (`vol_20d <= 1.2%/day`).  On the strict experiment that cut
the book to 100% cash for roughly 60% of the sample and concentrated all gains
in 2023 Q2-Q4, which the new min-exposure / temporal-stability gates are built
to catch.

This candidate replaces the absolute cut with a **cross-sectional relative**
low-volatility filter: inside the liquid pool we keep the calmest 35% of names
by `vol_20d` *rank* (a name is judged against its peers that month, never
against a fixed 1.2% level), then rank that calm subset by trailing
information ratio.  The book therefore rotates into whatever the calmest,
steadiest compounders are in each regime - including 2020 and 2022 - instead of
going dormant.

Sizing keeps us invested: inverse-vol weights capped at 9%, gross exposure is
`clip(target_vol / trailing-120d covariance port vol, 0.70, 1.00)`.  The 0.70
floor means the March 2020 panic can trim gross but can never push the island
back into cash.

All estimates use bars <= t (IR/momentum skip the last 5 days, covariance uses
returns up to the rebalance date).
"""

import numpy as np
import polars as pl

_ANN = 252.0


def _f(params, key, default):
    return float(params.get(key, default))


def _i(params, key, default, minimum=1):
    value = int(params.get(key, default))
    if value < minimum:
        raise ValueError(f"{key} must be >= {minimum}, got {value}")
    return value


def _dense(panel, dates, isins, columns):
    date_idx = pl.DataFrame({"trade_date": dates}).with_row_index("_di")
    isin_idx = pl.DataFrame({"isin": isins}).with_row_index("_ni")
    joined = (
        panel.select(["trade_date", "isin", *columns])
        .join(date_idx, on="trade_date", how="inner")
        .join(isin_idx, on="isin", how="inner")
    )
    rows = joined["_di"].to_numpy().astype(np.int64, copy=False)
    cols = joined["_ni"].to_numpy().astype(np.int64, copy=False)
    shape = (dates.len(), isins.len())
    out = {}
    for name in columns:
        arr = np.full(shape, np.nan, dtype=np.float64)
        arr[rows, cols] = joined[name].cast(pl.Float64).to_numpy()
        out[name] = arr
    return out


def _rank01(values):
    n = values.size
    if n == 0:
        return values
    order = np.argsort(values, kind="stable")
    ranks = np.empty(n, dtype=np.float64)
    ranks[order] = np.arange(n, dtype=np.float64) / max(n - 1, 1)
    return ranks


def generate_signals(panel, params):
    pool = _i(params, "pool", 250, minimum=20)
    hold_n = _i(params, "hold_n", 16, minimum=5)
    vol_q = _f(params, "vol_quantile", 0.35)
    w_cap = _f(params, "weight_cap", 0.09)
    min_adv = _f(params, "min_adv_inr", 2.0e7)
    max_spread = _f(params, "max_spread_bps", 200.0)
    ir_window = _i(params, "ir_window", 252, minimum=60)
    ir_skip = _i(params, "ir_skip", 5, minimum=0)
    ir2_window = _i(params, "ir2_window", 126, minimum=40)
    w_ir2 = _f(params, "w_ir2", 0.35)
    mom_skip = _i(params, "mom_skip", 5, minimum=1)
    ds_window = _i(params, "downside_window", 60, minimum=20)
    w_ds = _f(params, "w_downside", 0.20)
    target_vol = _f(params, "target_vol", 0.14)
    gross_min = _f(params, "gross_min", 0.70)
    gross_max = _f(params, "gross_max", 1.00)
    cov_window = _i(params, "cov_window", 120, minimum=40)
    vol_floor = _f(params, "vol_floor", 0.006)
    hold_buffer = _f(params, "hold_buffer", 0.10)
    reb_freq = str(params.get("rebalance_freq", "M"))

    frame = panel
    float_cols = [name for name, dt in frame.schema.items() if dt.is_float()]
    if float_cols:
        frame = frame.with_columns([pl.col(c).fill_nan(None) for c in float_cols])
    frame = frame.sort(["isin", "trade_date"])

    dates = frame.select(pl.col("trade_date").unique().sort())["trade_date"]
    isins = frame.select(pl.col("isin").unique().sort())["isin"]
    date_list = dates.to_list()
    isin_list = isins.to_list()

    mats = _dense(
        frame,
        dates,
        isins,
        ["adj_close", "tradable_mask", "adv_20d_inr", "vol_20d", "spread_proxy_bps"],
    )
    close = mats["adj_close"]
    tradable = np.nan_to_num(mats["tradable_mask"], nan=0.0) > 0.5
    adv = mats["adv_20d_inr"]
    vol20 = mats["vol_20d"]
    spread = mats["spread_proxy_bps"]
    t_count, n_count = close.shape

    with np.errstate(invalid="ignore", divide="ignore"):
        rets = np.full_like(close, np.nan)
        rets[1:] = close[1:] / close[:-1] - 1.0

    def trailing_ir(window, skip):
        out = np.full_like(close, np.nan)
        for t in range(window + skip, t_count):
            hi = t - skip
            lo = hi - window + 1
            block = rets[lo : hi + 1, :]
            mu = np.nanmean(block, axis=0)
            sd = np.nanstd(block, axis=0)
            with np.errstate(invalid="ignore", divide="ignore"):
                out[t] = np.where(sd > 1e-6, mu / sd, np.nan)
        return out

    ir_long = trailing_ir(ir_window, ir_skip)
    ir_short = trailing_ir(ir2_window, ir_skip)

    ds_vol = np.full_like(close, np.nan)
    for t in range(ds_window, t_count):
        block = rets[t - ds_window : t, :]
        neg = np.where(block < 0.0, block, np.nan)
        with np.errstate(invalid="ignore", divide="ignore"):
            ds_vol[t] = np.nanstd(neg, axis=0)

    # Rebalance calendar: first trading day of each month (M) / week (W).
    comp = []
    last_key = None
    for idx, day in enumerate(date_list):
        if reb_freq == "W":
            key = day.isocalendar()[:2]
        else:
            key = (day.year, day.month)
        if key != last_key:
            comp.append(idx)
            last_key = key
    warmup = ir_window + ir_skip + 2
    comp = [idx for idx in comp if idx >= warmup]

    rows = []
    held = []
    for ridx in comp:
        ok = (
            tradable[ridx]
            & np.isfinite(adv[ridx])
            & (adv[ridx] >= min_adv)
            & np.isfinite(vol20[ridx])
            & (vol20[ridx] > 0.0)
            & np.isfinite(close[ridx])
            & (close[ridx] > 0.0)
        )
        sp = spread[ridx]
        ok &= ~np.isfinite(sp) | (sp <= max_spread)
        cand = np.flatnonzero(ok)
        if cand.size < max(hold_n, 8):
            continue
        # Liquidity pool: most liquid names by trailing ADV.
        order = np.argsort(-adv[ridx][cand], kind="stable")
        cand = cand[order[:pool]]
        if cand.size < 8:
            continue

        vol_v = vol20[ridx][cand]
        vol_rank = _rank01(vol_v)
        calm = cand[vol_rank <= vol_q]
        if calm.size < hold_n:
            calm = cand[np.argsort(vol_rank, kind="stable")[:hold_n]]
        if calm.size < 5:
            continue

        ir_l = ir_long[ridx][calm]
        ir_s = ir_short[ridx][calm]
        ds = ds_vol[ridx][calm]
        score = (
            _rank01(np.where(np.isfinite(ir_l), ir_l, -9.9))
            + w_ir2 * _rank01(np.where(np.isfinite(ir_s), ir_s, -9.9))
            + w_ds * _rank01(-np.where(np.isfinite(ds), ds, 9.9))
        )
        ranked = calm[np.argsort(-score, kind="stable")]

        # Sticky holdings: keep a held name while it stays in the calm subset and
        # inside the buffer, filling the rest from the fresh ranking.
        target = []
        calm_set = set(int(p) for p in calm)
        for pos in held:
            p = int(pos)
            if p in calm_set and len(target) < hold_n:
                target.append(p)
        for pos in ranked:
            if len(target) >= hold_n:
                break
            p = int(pos)
            if p not in target:
                target.append(p)
        held = target
        if len(target) < max(6, int(hold_n * 0.6)):
            continue

        sel = np.array(sorted(target), dtype=np.int64)
        inv = 1.0 / np.maximum(vol20[ridx][sel], vol_floor)
        w = inv / inv.sum()
        w = np.minimum(w, max(w_cap, 1.0 / float(sel.size)))
        w = w / w.sum()

        lo = max(0, ridx - cov_window + 1)
        block = close[lo + 1 : ridx + 1, :][:, sel] / close[lo:ridx, :][:, sel] - 1.0
        block = np.where(np.isfinite(block), block, 0.0)
        if block.shape[0] >= 30 and block.shape[1] >= 2:
            cov = np.atleast_2d(np.cov(block, rowvar=False, ddof=1))
            port_vol = float(np.sqrt(max(float(w @ cov @ w), 1e-12) * _ANN))
            gross = float(np.clip(target_vol / max(port_vol, 1e-6), gross_min, gross_max))
        else:
            gross = gross_max

        day = date_list[ridx]
        for p, wi in zip(sel, w):
            weight = float(wi * gross)
            if weight > 1e-5:
                rows.append((day, isin_list[int(p)], weight))

    if not rows:
        return pl.DataFrame(
            {
                "trade_date": pl.Series([], dtype=pl.Date),
                "isin": pl.Series([], dtype=pl.String),
                "signal": pl.Series([], dtype=pl.Float64),
            }
        )
    return pl.DataFrame(
        {
            "trade_date": [r[0] for r in rows],
            "isin": [r[1] for r in rows],
            "signal": [r[2] for r in rows],
        },
        schema={"trade_date": pl.Date, "isin": pl.String, "signal": pl.Float64},
    )
