"""Step 20 (island exp2_multi_factor): Price-only Quality Compounder core.

Purpose inside the experiment
-----------------------------
Every high-Sharpe stream in exp_02 (delivery event flow, delivery absorption,
momentum leaders) is ultimately a *flow / momentum* bet and they deduplicate
into two effective columns (N_eff = 2), which makes CSCV PBO unstable and
frequent (0.46-0.67 for my best book).  This candidate deliberately uses **no
delivery data at all** so it can act as an independent column:

* universe: liquid mid/large band (ADV percentile 0.40-0.95), tight spread
  (below the 45th percentile), above the 200d SMA, at least 240 bars of history;
* ranking, all same-day cross-sectional ranks:
  - 0.38 relative low vol (vol_20d, lower better);
  - 0.24 126d information ratio (skipped 5 bars);
  - 0.22 downside semi-deviation over 252d (lower better) - the crash-aware
    version of low vol;
  - 0.16 low market beta vs the equal-weight pool over 252d;
* 16 equal-weight names, monthly rebalance, framework 60d minimum hold, 1%
  deadband, no cash gate (exposure comes out around 80% because of the
  equal-weight/top-n sizing, which passes the 55% min-exposure gate).

Economically this is the "quality compounder" premium: calm, liquid, low-beta
names with persistent risk-adjusted drift and no downside tail.  It should
underperform the flow books in a retail-driven melt-up and outperform them in a
de-rating (2022), which is exactly the diversification the experiment's PBO and
temporal-stability gates reward.

Causality: every window ends at the rebalance bar; execution next open.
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
    out = np.full(values.size, np.nan)
    idx = np.flatnonzero(np.isfinite(values))
    if idx.size == 0:
        return out
    vals = values[idx]
    order = np.argsort(vals, kind="stable")
    ranks = np.empty(idx.size, dtype=np.float64)
    ranks[order] = np.arange(idx.size, dtype=np.float64) / max(idx.size - 1, 1)
    out[idx] = ranks
    return out


def _rf(values):
    r = _rank01(values)
    return np.where(np.isfinite(r), r, 0.0)


def _xrank(values):
    out = np.full(values.size, np.nan)
    idx = np.flatnonzero(np.isfinite(values))
    if idx.size == 0:
        return out
    vals = values[idx]
    order = np.argsort(vals, kind="stable")
    ordered = vals[order]
    ranks = np.empty(idx.size, dtype=np.float64)
    i = 0
    n = idx.size
    while i < n:
        j = i
        while j + 1 < n and ordered[j + 1] == ordered[i]:
            j += 1
        ranks[i : j + 1] = 0.5 * ((i + 1) + (j + 1))
        i = j + 1
    unsorted = np.empty(n, dtype=np.float64)
    unsorted[order] = ranks
    out[idx] = unsorted / float(n)
    return out


def _block_stats(block, min_frac=0.6):
    cnt = np.isfinite(block).sum(axis=0).astype(np.float64)
    with np.errstate(invalid="ignore"):
        safe = np.where(np.isfinite(block), block, 0.0)
        mean = safe.sum(axis=0) / np.maximum(cnt, 1.0)
        dev = np.where(np.isfinite(block), block - mean[None, :], 0.0)
        var = (dev * dev).sum(axis=0) / np.maximum(cnt - 1.0, 1.0)
        std = np.sqrt(np.maximum(var, 0.0))
    ok = cnt >= max(block.shape[0] * min_frac, 10.0)
    return np.where(ok, mean, np.nan), np.where(ok, std, np.nan)


def generate_signals(panel, params):
    min_adv = _f(params, "min_adv_inr", 2.0e7)
    min_adv_pct = _f(params, "min_adv_pct", 0.40)
    max_adv_pct = _f(params, "max_adv_pct", 0.95)
    max_spread_pct = _f(params, "max_spread_pct", 0.45)
    min_history = _i(params, "min_history", 240, minimum=40)
    sma_len = _i(params, "sma_len", 200, minimum=40)
    ir_window = _i(params, "ir_window", 126, minimum=40)
    ir_skip = _i(params, "ir_skip", 5, minimum=0)
    dvol_window = _i(params, "downside_window", 252, minimum=60)
    beta_window = _i(params, "beta_window", 252, minimum=60)

    w_lowvol = _f(params, "w_lowvol", 0.38)
    w_ir = _f(params, "w_ir", 0.24)
    w_down = _f(params, "w_downside", 0.22)
    w_beta = _f(params, "w_beta", 0.16)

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
        [
            "adj_close",
            "tradable_mask",
            "limit_lock_mask",
            "adv_20d_inr",
            "vol_20d",
            "spread_proxy_bps",
        ],
    )
    close = mats["adj_close"]
    tradable = np.nan_to_num(mats["tradable_mask"], nan=0.0) > 0.5
    unlocked = np.nan_to_num(mats["limit_lock_mask"], nan=0.0) <= 0.5
    adv = mats["adv_20d_inr"]
    vol20 = mats["vol_20d"]
    spread = mats["spread_proxy_bps"]
    t_count, n_count = close.shape

    with np.errstate(invalid="ignore", divide="ignore"):
        rets_d = np.full_like(close, np.nan)
        rets_d[1:] = close[1:] / close[:-1] - 1.0

    valid_close = np.isfinite(close)
    filled = np.where(valid_close, close, 0.0)
    csum = np.cumsum(filled, axis=0)
    ccnt = np.cumsum(valid_close.astype(np.float64), axis=0)
    sma = np.full_like(close, np.nan)
    for t in range(sma_len - 1, t_count):
        prev_s = csum[t - sma_len] if t >= sma_len else np.zeros(n_count)
        prev_c = ccnt[t - sma_len] if t >= sma_len else np.zeros(n_count)
        num = csum[t] - prev_s
        den = ccnt[t] - prev_c
        with np.errstate(invalid="ignore", divide="ignore"):
            sma[t] = np.where(den >= sma_len * 0.6, num / np.maximum(den, 1.0), np.nan)
    above = np.isfinite(sma) & np.isfinite(close) & (close > sma)
    del sma, filled, csum, ccnt

    comp = []
    last_key = None
    for idx, day in enumerate(date_list):
        key = (day.year, day.month)
        if key != last_key:
            comp.append(idx)
            last_key = key
    warmup = max(ir_window + ir_skip + 5, dvol_window + 5, beta_window + 5, sma_len, min_history) + 1
    comp = [idx for idx in comp if idx >= warmup]

    rows = []
    for ridx in comp:
        adv_pct = _xrank(adv[ridx])
        spread_pct = _xrank(spread[ridx])

        hi = ridx - ir_skip
        block = rets_d[max(0, hi + 1 - ir_window) : hi + 1, :]
        mu, sd = _block_stats(block)
        with np.errstate(invalid="ignore", divide="ignore"):
            ir = np.where(sd > 1e-6, mu / sd, np.nan)

        d_lo = max(0, ridx + 1 - dvol_window)
        d_blk = rets_d[d_lo : ridx + 1, :]
        neg = np.where(np.isfinite(d_blk) & (d_blk < 0.0), d_blk, 0.0)
        n_cnt = np.isfinite(d_blk).sum(axis=0).astype(np.float64)
        with np.errstate(invalid="ignore", divide="ignore"):
            dvol = np.sqrt((neg * neg).sum(axis=0) / np.maximum(n_cnt - 1.0, 1.0))
        dvol = np.where(n_cnt >= dvol_window * 0.6, dvol, np.nan)

        b_lo = max(0, ridx + 1 - beta_window)
        b_blk = rets_d[b_lo : ridx + 1, :]
        with np.errstate(invalid="ignore"):
            pool_r = np.nanmean(np.where(np.isfinite(b_blk), b_blk, np.nan), axis=1)
        pool_dev = pool_r - np.nanmean(pool_r)
        var_pool = np.nanmean(pool_dev * pool_dev)
        if np.isfinite(var_pool) and var_pool > 1e-12:
            dev = np.where(np.isfinite(b_blk), b_blk - np.nanmean(b_blk, axis=0), 0.0)
            beta = (dev * pool_dev[:, None]).sum(axis=0) / max(b_blk.shape[0] - 1, 1) / var_pool
        else:
            beta = np.ones(n_count)

        history = np.isfinite(close[: ridx + 1, :]).sum(axis=0)

        elig = (
            tradable[ridx]
            & unlocked[ridx]
            & np.isfinite(adv[ridx])
            & (adv[ridx] >= min_adv)
            & np.isfinite(close[ridx])
            & (close[ridx] > 0.0)
            & np.isfinite(vol20[ridx])
            & (vol20[ridx] > 0.0)
            & np.isfinite(adv_pct)
            & (adv_pct > min_adv_pct)
            & (adv_pct < max_adv_pct)
            & np.isfinite(spread_pct)
            & (spread_pct < max_spread_pct)
            & above[ridx]
            & (history > float(min_history))
        )
        idx_sel = np.flatnonzero(elig)
        if idx_sel.size < 16:
            continue

        beta_v = np.where(np.isfinite(beta[idx_sel]), beta[idx_sel], 1.0)
        score = (
            w_lowvol * _rf(-vol20[ridx][idx_sel])
            + w_ir * _rf(ir[idx_sel])
            + w_down * _rf(-dvol[idx_sel])
            + w_beta * _rf(-beta_v)
        )
        day = date_list[ridx]
        for p, s in zip(idx_sel, score):
            rows.append((day, isin_list[int(p)], float(s)))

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
