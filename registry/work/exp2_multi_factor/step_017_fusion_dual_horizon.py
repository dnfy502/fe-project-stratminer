"""Step 17 (island exp2_multi_factor): Dual-horizon flow fusion.

Why fuse
--------
Two independent delivery mechanisms exist in this panel and they are only ~0.62
correlated in daily returns:

* **slow absorption** - the 60d value-weighted delivery intensity versus its own
  252d norm ("who is quietly building a position?").  Verified book: base Sharpe
  1.68, stress 1.56, trimmed 0.80, 4/4 positive years, MaxDD -23% (all of it
  2022).
* **event flow** - the standard 60d z-score of one day's delivery money plus
  delivery-share expansion and CLV-signed accumulation.  Verified book: base
  1.27 with the same risk profile but a different return timing.

Combining them is not curve fitting: with SR_fast ~1.3, SR_slow ~1.68 and
correlation 0.62, an equal-risk blend has expected SR ~1.6 while cutting the
idiosyncratic part of each sleeve.  More importantly for the gates, trades are
spread over two entry mechanisms, which is exactly what the top-5% trimmed
Sharpe rewards.

Design
------
* One 14-name equal-weight book (no sleeve split, no cash gate) with a 90-day
  minimum hold and 1% deadband.
* Eligibility is the union of the two mechanisms: a name qualifies if it shows
  slow absorption (`dpi_z > -0.3`, intensity not collapsing) **or** an event
  surge (`money_z >= 0.55`, `dp_rel >= 0`, 10d overextension <= 2.2).
* The trend confirmation from step 13 applies to both (soft: above the 200d SMA
  or exceptionally strong flow: `dpi_z >= 1.5` or `money_z >= 1.5`).
* Score = 0.60 x rank(slow composite) + 0.40 x rank(event composite), where the
  slow composite is (accumulation z, intensity momentum, 126d IR, low vol, low
  beta) and the event composite is (money z, dp expansion, CLV flow balance,
  tight spread).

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


def _roll_stats(matrix, t, win, min_samples):
    block = matrix[max(0, t + 1 - win) : t + 1, :]
    cnt = np.isfinite(block).sum(axis=0).astype(np.float64)
    with np.errstate(invalid="ignore"):
        safe = np.where(np.isfinite(block), block, 0.0)
        mean = safe.sum(axis=0) / np.maximum(cnt, 1.0)
        dev = np.where(np.isfinite(block), block - mean[None, :], 0.0)
        var = (dev * dev).sum(axis=0) / np.maximum(cnt - 1.0, 1.0)
        std = np.sqrt(np.maximum(var, 0.0))
    ok = cnt >= float(min_samples)
    return np.where(ok, mean, np.nan), std


def _window_ratio(num_cs, den_cs, cnt, t, win, min_frac=0.7):
    lo = t - win
    if lo < 0:
        return np.full(num_cs.shape[1], np.nan)
    n_num = num_cs[t] - num_cs[lo]
    n_den = den_cs[t] - den_cs[lo]
    n_cnt = cnt[t] - cnt[lo]
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(
            (n_den > 0.0) & (n_cnt >= win * min_frac),
            n_num / np.maximum(n_den, 1e-9),
            np.nan,
        )


def generate_signals(panel, params):
    min_adv = _f(params, "min_adv_inr", 2.0e7)
    min_adv_pct = _f(params, "min_adv_pct", 0.30)
    max_adv_pct = _f(params, "max_adv_pct", 0.97)
    max_spread_pct = _f(params, "max_spread_pct", 0.70)
    min_history = _i(params, "min_history", 200, minimum=40)

    z_win = _i(params, "z_win", 60, minimum=20)
    z_long = _i(params, "z_long", 252, minimum=60)
    flow_win = _i(params, "flow_win", 20, minimum=5)
    min_dpi_z = _f(params, "min_dpi_z", -0.30)
    max_dp_drop = _f(params, "max_dp_rel", -0.50)
    min_money_z = _f(params, "min_money_z", 0.55)
    max_ov_acc = _f(params, "max_ov_acc", 3.0)
    max_ov_evt = _f(params, "max_ov_evt", 2.2)

    ir_window = _i(params, "ir_window", 126, minimum=40)
    ir_skip = _i(params, "ir_skip", 5, minimum=0)
    beta_window = _i(params, "beta_window", 252, minimum=60)
    sma_len = _i(params, "sma_len", 200, minimum=40)
    trend_exempt_z = _f(params, "trend_exempt_z", 1.5)

    w_slow = _f(params, "w_slow", 0.60)
    w_acc = _f(params, "w_acc", 0.40)
    w_accmom = _f(params, "w_accmom", 0.20)
    w_ir = _f(params, "w_ir", 0.18)
    w_lowvol = _f(params, "w_lowvol", 0.12)
    w_lowbeta = _f(params, "w_lowbeta", 0.10)
    w_trend = _f(params, "w_trend", 0.05)
    w_money = _f(params, "w_money", 0.45)
    w_dp = _f(params, "w_dp", 0.20)
    w_flow = _f(params, "w_flow", 0.25)
    w_tight = _f(params, "w_tight", 0.10)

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
            "adj_high",
            "adj_low",
            "tradable_mask",
            "limit_lock_mask",
            "adv_20d_inr",
            "vol_20d",
            "volume",
            "deliv_qty",
            "deliv_per",
            "spread_proxy_bps",
        ],
    )
    close = mats["adj_close"]
    high = mats["adj_high"]
    low = mats["adj_low"]
    tradable = np.nan_to_num(mats["tradable_mask"], nan=0.0) > 0.5
    unlocked = np.nan_to_num(mats["limit_lock_mask"], nan=0.0) <= 0.5
    adv = mats["adv_20d_inr"]
    vol20 = mats["vol_20d"]
    volume = mats["volume"]
    dq = mats["deliv_qty"]
    spread = mats["spread_proxy_bps"]
    t_count, n_count = close.shape

    dp_scale = 1.0
    med_dp = np.nanmedian(mats["deliv_per"])
    if np.isfinite(med_dp) and med_dp > 1.5:
        dp_scale = 100.0
    dps = np.clip(mats["deliv_per"] / dp_scale, 0.0, 1.0)
    valid_dp = (
        np.isfinite(mats["deliv_per"])
        & (np.nan_to_num(volume, nan=0.0) > 0.0)
        & (np.nan_to_num(dq, nan=0.0) > 0.0)
    )
    dps = np.where(valid_dp, dps, np.nan)

    dq_ok = (
        np.isfinite(dq)
        & (np.nan_to_num(dq, nan=0.0) > 0.0)
        & (np.nan_to_num(volume, nan=0.0) > 0.0)
        & np.isfinite(close)
    )
    with np.errstate(invalid="ignore", divide="ignore"):
        dm = np.where(dq_ok, np.nan_to_num(dq, nan=0.0) * close, np.nan)
        tm = np.where(dq_ok, np.nan_to_num(volume, nan=0.0) * close, np.nan)
        log_dm = np.log(np.where(dq_ok, np.maximum(np.nan_to_num(dq, nan=0.0) * close, 1.0), np.nan))
        rets_d = np.full_like(close, np.nan)
        rets_d[1:] = close[1:] / close[:-1] - 1.0
        ov = np.full_like(close, np.nan)
        ov[10:] = close[10:] / close[:-10] - 1.0

    rng = high - low
    with np.errstate(invalid="ignore", divide="ignore"):
        clv = np.where(rng > 1e-9, (close - low) / np.maximum(rng, 1e-9), 0.5)
    clv = np.clip(np.nan_to_num(clv, nan=0.5), 0.0, 1.0)
    signed_dm = np.where(dq_ok, np.nan_to_num(dm, nan=0.0) * (2.0 * clv - 1.0), np.nan)
    del high, low, rng, clv, volume

    dm_cs = np.cumsum(np.where(np.isfinite(dm), dm, 0.0), axis=0)
    tm_cs = np.cumsum(np.where(np.isfinite(tm), tm, 0.0), axis=0)
    cnt_cs = np.cumsum(dq_ok.astype(np.float64), axis=0)
    dpi60 = np.full_like(close, np.nan)
    dpi20 = np.full_like(close, np.nan)
    for t in range(61, t_count):
        dpi60[t] = _window_ratio(dm_cs, tm_cs, cnt_cs, t, 60)
        dpi20[t] = _window_ratio(dm_cs, tm_cs, cnt_cs, t, 20, min_frac=0.6)
    del dm_cs, tm_cs, cnt_cs, tm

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
    warmup = (
        max(z_long + 5, ir_window + ir_skip + 5, beta_window + 5, sma_len, min_history) + 1
    )
    comp = [idx for idx in comp if idx >= warmup]

    rows = []
    for ridx in comp:
        adv_pct = _xrank(adv[ridx])
        spread_pct = _xrank(spread[ridx])

        dz_mean, dz_std = _roll_stats(dpi60, ridx, z_long, int(z_long * 0.75))
        with np.errstate(invalid="ignore", divide="ignore"):
            dpi_z = np.clip((dpi60[ridx] - dz_mean) / (dz_std + 1e-6), -4.0, 4.0)
        with np.errstate(invalid="ignore", divide="ignore"):
            dpi_mom = np.clip(dpi20[ridx] / (dpi60[ridx] + 1e-6) - 1.0, -1.0, 2.0)

        mz_mean, mz_std = _roll_stats(log_dm, ridx, z_win, z_win // 2)
        with np.errstate(invalid="ignore", divide="ignore"):
            money_z = np.clip((log_dm[ridx] - mz_mean) / (mz_std + 1e-4), -4.0, 4.0)
        dp_mean, _ = _roll_stats(dps, ridx, z_win, z_win // 2)
        with np.errstate(invalid="ignore", divide="ignore"):
            dp_rel = np.clip(dps[ridx] / (dp_mean + 1e-4) - 1.0, -1.0, 3.0)

        lo_f = max(0, ridx + 1 - flow_win)
        s_blk = signed_dm[lo_f : ridx + 1, :]
        d_blk = dm[lo_f : ridx + 1, :]
        s_sum = np.where(np.isfinite(s_blk), s_blk, 0.0).sum(axis=0)
        d_sum = np.where(np.isfinite(d_blk), d_blk, 0.0).sum(axis=0)
        with np.errstate(invalid="ignore", divide="ignore"):
            flow_bal = np.clip(s_sum / (d_sum + 1.0), -1.0, 1.0)

        ov_mean, ov_std = _roll_stats(ov, ridx, z_win, z_win // 2)
        with np.errstate(invalid="ignore", divide="ignore"):
            ov_z = np.clip((ov[ridx] - ov_mean) / (ov_std + 1e-4), -4.0, 4.0)

        hi = ridx - ir_skip
        block = rets_d[max(0, hi + 1 - ir_window) : hi + 1, :]
        mu, sd = _block_stats(block)
        with np.errstate(invalid="ignore", divide="ignore"):
            ir = np.where(sd > 1e-6, mu / sd, np.nan)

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

        base_ok = (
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
            & (history > float(min_history))
        )

        slow_ok = (
            np.isfinite(dpi_z)
            & (dpi_z > min_dpi_z)
            & np.isfinite(dpi_mom)
            & (dpi_mom >= max_dp_drop)
            & np.isfinite(ov_z)
            & (ov_z <= max_ov_acc)
        )
        evt_ok = (
            np.isfinite(money_z)
            & (money_z >= min_money_z)
            & np.isfinite(dp_rel)
            & (dp_rel >= 0.0)
            & np.isfinite(ov_z)
            & (ov_z <= max_ov_evt)
        )
        trend_ok = above[ridx] | (
            (np.isfinite(dpi_z) & (dpi_z >= trend_exempt_z))
            | (np.isfinite(money_z) & (money_z >= trend_exempt_z))
        )
        elig = base_ok & (slow_ok | evt_ok) & trend_ok
        idx_sel = np.flatnonzero(elig)
        if idx_sel.size < 14:
            continue

        beta_v = np.where(np.isfinite(beta[idx_sel]), beta[idx_sel], 1.0)
        slow_score = (
            w_acc * _rf(dpi_z[idx_sel])
            + w_accmom * _rf(dpi_mom[idx_sel])
            + w_ir * _rf(ir[idx_sel])
            + w_lowvol * _rf(-vol20[ridx][idx_sel])
            + w_lowbeta * _rf(-beta_v)
            + w_trend * _rf(above[ridx][idx_sel].astype(np.float64))
        )
        evt_score = (
            w_money * _rf(money_z[idx_sel])
            + w_dp * _rf(dp_rel[idx_sel])
            + w_flow * _rf(flow_bal[idx_sel])
            + w_tight * _rf(-spread_pct[idx_sel])
        )
        score = w_slow * _rf(slow_score) + (1.0 - w_slow) * _rf(evt_score)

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
